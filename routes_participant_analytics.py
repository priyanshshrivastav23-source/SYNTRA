"""FastAPI routes for Participant Microphone/Camera Activity & Device Analytics."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from db import ensure_indexes, get_db
from meet_sync_service import sync_meet_participants_for_meeting
from participant_activity_service import record_activity_event
from participant_analytics_service import build_meeting_participant_analytics
from participant_device_service import (
    classify_user_agent_device,
    sync_participant_device_sessions,
)
from rbac import get_current_user, utc_now_iso
from routes_transcription import _authorize_meeting_access

router = APIRouter()


class RecordActivityEventRequest(BaseModel):
    event_type: Literal[
        "mic_on",
        "mic_off",
        "camera_on",
        "camera_off",
        "participant_joined",
        "participant_left",
    ]
    timestamp: str | None = Field(default=None, max_length=64)
    participant_session_id: str | None = Field(default=None, max_length=120)
    source: str = Field(default="syntra_browser_observer", max_length=64)
    user_agent: str | None = Field(default=None, max_length=512)


@router.post("/meetings/{meeting_id}/analytics/events", status_code=201)
def post_participant_activity_event(
    meeting_id: str,
    body: RecordActivityEventRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Record a verified local participant activity event (mic/camera/join/leave) and browser device."""
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]
    _authorize_meeting_access(db, user, meeting_id)

    pid = user["user_id"]
    pname = user.get("name") or user["google_email"]
    ua = body.user_agent or request.headers.get("user-agent")
    dev_cat, dev_conf = classify_user_agent_device(ua)
    sess_id = body.participant_session_id or f"{pid}_browser"

    event_doc = record_activity_event(
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        participant_id=pid,
        participant_name=pname,
        participant_session_id=sess_id,
        event_type=body.event_type,
        timestamp=body.timestamp or utc_now_iso(),
        source=body.source,
        confidence="verified",
    )

    if dev_conf == "verified":
        sync_participant_device_sessions(
            db,
            meeting_id=meeting_id,
            organization_id=org_id,
            participants=[
                {
                    "participant_id": pid,
                    "name": pname,
                    "user_type": "signedin",
                    "matched_user_id": pid,
                    "sessions": [
                        {
                            "session_id": sess_id,
                            "join_time": body.timestamp if body.event_type == "participant_joined" else None,
                            "leave_time": body.timestamp if body.event_type == "participant_left" else None,
                        }
                    ],
                }
            ],
            client_device_by_user_id={
                pid: {
                    "device_category": dev_cat,
                    "device_source": "syntra_browser_session",
                }
            },
        )

    return {
        "status": "recorded",
        "event": event_doc,
        "device_category": dev_cat,
    }


@router.post("/meetings/{meeting_id}/analytics/sync-participants")
def sync_meeting_participants_endpoint(
    meeting_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Explicitly (re-)fetch Google Meet conference record, participants, and sessions."""
    db = get_db()
    org_id = user["organization_id"]
    session_doc = _authorize_meeting_access(db, user, meeting_id)

    sync_res = sync_meet_participants_for_meeting(
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        user=user,
        meeting_link=(session_doc or {}).get("meeting_link"),
        conference_record_id=(session_doc or {}).get("conference_record_id"),
        reference_started_at=(session_doc or {}).get("started_at"),
        max_attempts=3,
    )
    updated_session = db.transcription_sessions.find_one(
        {"meeting_id": meeting_id, "organization_id": org_id},
        {"_id": 0},
        sort=[("started_at", -1)],
    )
    analytics = build_meeting_participant_analytics(
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        participants=sync_res.get("participants") or None,
        meeting_start=(updated_session or {}).get("started_at"),
        meeting_end=(updated_session or {}).get("ended_at"),
    )
    analytics["participant_sync_status"] = sync_res.get("participant_sync_status")
    analytics["participant_sync_error"] = sync_res.get("participant_sync_error")
    analytics["conference_record_id"] = sync_res.get("conference_record_id")
    analytics["meeting_code"] = sync_res.get("meeting_code")
    return analytics


@router.get("/meetings/{meeting_id}/analytics/participants")
def get_meeting_participant_analytics(
    meeting_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Return persisted participant activity, device sessions, and transcript-estimated speaking analytics."""
    db = get_db()
    org_id = user["organization_id"]
    session_doc = _authorize_meeting_access(db, user, meeting_id)

    # Auto-sync once if a Meet link/conference exists and Google Meet participants haven't been synced yet
    if session_doc and session_doc.get("participant_sync_status") in (None, "NOT_YET_AVAILABLE"):
        if session_doc.get("meeting_link") or session_doc.get("conference_record_id"):
            sync_meet_participants_for_meeting(
                db,
                meeting_id=meeting_id,
                organization_id=org_id,
                user=user,
                meeting_link=session_doc.get("meeting_link"),
                conference_record_id=session_doc.get("conference_record_id"),
                reference_started_at=session_doc.get("started_at"),
                max_attempts=1,
            )
            session_doc = db.transcription_sessions.find_one(
                {"meeting_id": meeting_id, "organization_id": org_id},
                {"_id": 0},
                sort=[("started_at", -1)],
            )

    stored_participants = list(
        db.meeting_participants.find(
            {"organization_id": org_id, "meeting_id": meeting_id},
            {"_id": 0},
        )
    )
    normalized_participants = [
        {
            "participant_id": p["participant_id"],
            "name": p.get("display_name"),
            "user_type": p.get("user_type"),
            "identity_type": p.get("identity_type"),
            "matched_user_id": p.get("matched_user_id"),
            "first_join_time": p.get("earliest_join_time"),
            "last_leave_time": p.get("latest_leave_time"),
            "total_attendance_duration": {
                "duration_seconds": p.get("total_attendance_seconds"),
                "duration_formatted": None,
            },
            "sessions": p.get("sessions") or [],
        }
        for p in stored_participants
    ]

    analytics = build_meeting_participant_analytics(
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        participants=normalized_participants or None,
        meeting_start=(session_doc or {}).get("started_at"),
        meeting_end=(session_doc or {}).get("ended_at"),
    )
    analytics["participant_sync_status"] = (
        (session_doc or {}).get("participant_sync_status")
        or ("SUCCESS" if stored_participants else "LOCAL_ONLY")
    )
    analytics["participant_sync_error"] = (session_doc or {}).get("participant_sync_error")
    analytics["conference_record_id"] = (session_doc or {}).get("conference_record_id")
    analytics["meeting_code"] = (session_doc or {}).get("meeting_code")
    return analytics


@router.post("/webhooks/recall")
async def recall_participant_webhook(request: Request):
    """Optional Recall.ai webhook receiver for remote participant join/leave/mute/camera events.

    Requires RECALL_WEBHOOK_SECRET in `.env` to accept signed events; idempotent via event_id.
    """
    import os

    configured_secret = (os.getenv("RECALL_WEBHOOK_SECRET") or "").strip()
    if not configured_secret:
        raise HTTPException(
            status_code=501,
            detail="Recall.ai integration is not configured (RECALL_WEBHOOK_SECRET is unset).",
        )
    provided_secret = (request.headers.get("x-syntra-recall-secret") or "").strip()
    if provided_secret != configured_secret:
        raise HTTPException(status_code=403, detail="Invalid Recall webhook secret.")

    payload = await request.json()
    event_name = str(payload.get("event") or "")
    data = payload.get("data") or {}
    meeting_id = str(data.get("meeting_id") or "")
    org_id = str(data.get("organization_id") or "")
    pid = str(data.get("participant_id") or "")
    ts = data.get("timestamp")
    event_map = {
        "participant_events.join": "participant_joined",
        "participant_events.leave": "participant_left",
        "participant_events.unmute": "mic_on",
        "participant_events.mute": "mic_off",
        "participant_events.camera_on": "camera_on",
        "participant_events.camera_off": "camera_off",
    }
    mapped_type = event_map.get(event_name)
    if not mapped_type or not meeting_id or not org_id or not pid:
        return {"status": "ignored"}

    db = get_db()
    ensure_indexes(db)
    ev = record_activity_event(
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        participant_id=pid,
        participant_name=data.get("participant_name") or pid,
        event_type=mapped_type,
        timestamp=ts,
        source="recall_ai_bot",
        confidence="verified",
    )
    return {"status": "accepted", "event_id": ev["event_id"]}
