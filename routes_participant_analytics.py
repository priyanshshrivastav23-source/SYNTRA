"""FastAPI routes for Participant Microphone/Camera Activity & Device Analytics."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from db import ensure_indexes, get_db
from meet_sync_service import sync_meet_participants_for_meeting
from meeting_bot_service import (
    MeetingBotError,
    MeetingBotNotConfiguredError,
    build_meeting_bot_provider,
)
from participant_activity_service import (
    record_activity_event,
    resolve_canonical_meeting_id,
)
from participant_analytics_service import build_meeting_participant_analytics
from participant_device_service import (
    classify_participant_device,
    record_video_aspect_ratio_observation,
    sync_participant_device_sessions,
)
from rbac import authorize_meeting_access, get_current_user, require_roles, utc_now_iso
from recall_integration_service import (
    ingest_recall_webhook_payload,
    sync_recall_bot_artifacts,
    verify_recall_webhook_signature,
)
from workspace_events_service import (
    create_or_renew_space_subscription,
    pull_pubsub_meet_events,
    reconcile_pending_meetings,
)

router = APIRouter()


class RecordActivityEventRequest(BaseModel):
    event_type: Literal[
        "mic_on",
        "mic_off",
        "camera_on",
        "camera_off",
        "screen_share_on",
        "screen_share_off",
        "speech_on",
        "speech_off",
        "participant_joined",
        "participant_left",
        "heartbeat",
        "capture_lost",
    ]
    timestamp: str | None = Field(default=None, max_length=64)
    participant_session_id: str | None = Field(default=None, max_length=120)
    participant_name: str | None = Field(default=None, max_length=160)
    provider_participant_id: str | None = Field(default=None, max_length=160)
    previous_state: str | None = Field(default=None, max_length=64)
    new_state: str | None = Field(default=None, max_length=64)
    capture_status: str = Field(default="active", max_length=32)
    source: str = Field(default="syntra_browser_observer", max_length=64)
    user_agent: str | None = Field(default=None, max_length=512)
    client_hints: dict[str, Any] | None = None
    video_track_settings: dict[str, Any] | None = None


@router.post("/meetings/{meeting_id}/analytics/events", status_code=201)
def post_participant_activity_event(
    meeting_id: str,
    body: RecordActivityEventRequest,
    request: Request,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Record a verified local or extension participant activity event and confidence-scored device."""
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]
    canonical_meeting_id = resolve_canonical_meeting_id(db, organization_id=org_id, meeting_key=meeting_id)
    authorize_meeting_access(db, user, canonical_meeting_id)

    is_remote_speech = body.event_type in ("speech_on", "speech_off") and bool(body.participant_name)
    pid = (body.provider_participant_id or body.participant_name) if is_remote_speech else user["user_id"]
    pname = body.participant_name if is_remote_speech else (user.get("name") or user["google_email"])
    ua = body.user_agent or request.headers.get("user-agent")
    dev_cls = classify_participant_device(
        user_type="signedin",
        user_agent=ua,
        client_hints=body.client_hints,
        video_track_settings=body.video_track_settings,
        client_detection_source=body.source,
    )
    dev_cat = dev_cls["device_category"]
    dev_conf = dev_cls["detection_status"]
    sess_id = body.participant_session_id or f"{pid}_browser"

    event_doc = record_activity_event(
        db,
        meeting_id=canonical_meeting_id,
        organization_id=org_id,
        participant_id=pid,
        provider_participant_id=body.provider_participant_id or pid,
        participant_name=pname,
        participant_session_id=sess_id,
        event_type=body.event_type,
        previous_state=body.previous_state,
        new_state=body.new_state,
        capture_status=body.capture_status,
        timestamp=body.timestamp or utc_now_iso(),
        source=body.source,
        confidence="observed" if body.source == "chrome_extension_dom" else "verified",
    )

    if not is_remote_speech and dev_conf == "verified":
        sync_participant_device_sessions(
            db,
            meeting_id=canonical_meeting_id,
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
                    "device_source": dev_cls["device_source"],
                }
            },
        )

    return {
        "status": "recorded",
        "meeting_id": canonical_meeting_id,
        "event": event_doc,
        "device_category": dev_cat,
        "device_confidence": dev_cls["confidence_level"],
    }


class VideoTileObservationRequest(BaseModel):
    participant_name: str | None = Field(default=None, max_length=160)
    participant_id: str | None = Field(default=None, max_length=160)
    tile_width: float = Field(gt=0)
    tile_height: float = Field(gt=0)
    video_content_width: float = Field(gt=0)
    video_content_height: float = Field(gt=0)
    source_video_width: float | None = Field(default=None, ge=0)
    source_video_height: float | None = Field(default=None, ge=0)
    observed_at: str | None = Field(default=None, max_length=64)


@router.post("/meetings/{meeting_id}/analytics/video-device-observation", status_code=201)
def post_video_device_observation(
    meeting_id: str,
    body: VideoTileObservationRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Record sampled Google Meet participant video tile aspect-ratio observation (experimental)."""
    db = get_db()
    ensure_indexes(db)
    org_id = user["organization_id"]
    canonical_mid = resolve_canonical_meeting_id(db, organization_id=org_id, meeting_key=meeting_id)
    authorize_meeting_access(db, user, canonical_mid)

    obs = record_video_aspect_ratio_observation(
        db,
        meeting_id=canonical_mid,
        organization_id=org_id,
        participant_name=body.participant_name,
        participant_id=body.participant_id,
        tile_width=body.tile_width,
        tile_height=body.tile_height,
        video_content_width=body.video_content_width,
        video_content_height=body.video_content_height,
        source_video_width=body.source_video_width,
        source_video_height=body.source_video_height,
        observed_at=body.observed_at,
    )
    return {"status": "recorded", "observation": obs}


@router.post("/meetings/{meeting_id}/analytics/sync-participants")
def sync_meeting_participants_endpoint(
    meeting_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    """Explicitly (re-)fetch Google Meet conference record, participants, and sessions."""
    db = get_db()
    org_id = user["organization_id"]
    session_doc = authorize_meeting_access(db, user, meeting_id)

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
    session_doc = authorize_meeting_access(db, user, meeting_id)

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
    """Recall.ai webhook receiver (Svix / Standard Webhooks HMAC-SHA256 verified).

    Ingests real-time `transcript.data` (participant-based diarization),
    `participant_events.*` (join, leave, mute/unmute, webcam, screenshare, speech),
    and `bot.done` / `recording.done` (triggers finalized artifact download).
    """
    import json
    import os

    configured_secret = (os.getenv("RECALL_WEBHOOK_SECRET") or "").strip()
    if not configured_secret:
        raise HTTPException(
            status_code=501,
            detail="Recall.ai integration is not configured (RECALL_WEBHOOK_SECRET is unset).",
        )

    raw_body = await request.body()
    if not verify_recall_webhook_signature(raw_body, request.headers, configured_secret):
        raise HTTPException(status_code=403, detail="Invalid Recall webhook signature.")

    payload = json.loads(raw_body.decode("utf-8") or "{}")
    db = get_db()
    ensure_indexes(db)
    return ingest_recall_webhook_payload(db, payload)


@router.post("/webhooks/meeting-baas")
async def meeting_baas_webhook(request: Request):
    """Meeting BaaS v2.9.5 webhook receiver for Google Meet participant & media events.

    Supports `bot.participant_joined`, `bot.participant_left`, `bot.participant_updated`
    (mic/camera/screen_share), and `bot.speech_on` / `bot.speech_off`.
    Requires `MEETING_BAAS_WEBHOOK_SECRET` in `.env`.
    """
    import os

    configured_secret = (os.getenv("MEETING_BAAS_WEBHOOK_SECRET") or "").strip()
    if not configured_secret:
        raise HTTPException(
            status_code=501,
            detail="Meeting BaaS integration is not configured (MEETING_BAAS_WEBHOOK_SECRET is unset).",
        )
    provided_secret = (request.headers.get("x-meeting-baas-secret") or "").strip()
    if provided_secret != configured_secret:
        raise HTTPException(status_code=403, detail="Invalid Meeting BaaS webhook secret.")

    payload = await request.json()
    event_name = str(payload.get("event") or "")
    data = payload.get("data") or {}
    meeting_id = str(data.get("meeting_id") or data.get("meeting_url") or "")
    org_id = str(data.get("organization_id") or "")
    participant = data.get("participant") or data
    pid = str(participant.get("id") or data.get("participant_id") or "")
    pname = str(participant.get("name") or data.get("participant_name") or pid)
    ts = data.get("timestamp") or payload.get("timestamp")

    if not meeting_id or not org_id or not pid:
        return {"status": "ignored"}

    db = get_db()
    ensure_indexes(db)
    canonical_mid = resolve_canonical_meeting_id(db, organization_id=org_id, meeting_key=meeting_id)

    recorded_ids: list[str] = []
    simple_map = {
        "bot.participant_joined": "participant_joined",
        "bot.participant_left": "participant_left",
        "bot.speech_on": "speech_on",
        "bot.speech_off": "speech_off",
    }
    if event_name in simple_map:
        ev = record_activity_event(
            db,
            meeting_id=canonical_mid,
            organization_id=org_id,
            participant_id=pid,
            provider_participant_id=pid,
            participant_name=pname,
            event_type=simple_map[event_name],
            timestamp=ts,
            source="meeting_baas_bot",
            confidence="verified",
            raw_event_ref=event_name,
        )
        recorded_ids.append(ev["event_id"])
    elif event_name == "bot.participant_updated":
        # v2.9.5 emits mic/camera/screen_share booleans only when present
        if "mic_enabled" in participant or "is_muted" in participant:
            mic_on = participant.get("mic_enabled") if "mic_enabled" in participant else (not participant.get("is_muted"))
            ev = record_activity_event(
                db,
                meeting_id=canonical_mid,
                organization_id=org_id,
                participant_id=pid,
                provider_participant_id=pid,
                participant_name=pname,
                event_type="mic_on" if mic_on else "mic_off",
                timestamp=ts,
                source="meeting_baas_bot",
                confidence="verified",
                raw_event_ref=event_name,
            )
            recorded_ids.append(ev["event_id"])
        if "camera_enabled" in participant or "video_enabled" in participant:
            cam_on = participant.get("camera_enabled") if "camera_enabled" in participant else participant.get("video_enabled")
            ev = record_activity_event(
                db,
                meeting_id=canonical_mid,
                organization_id=org_id,
                participant_id=pid,
                provider_participant_id=pid,
                participant_name=pname,
                event_type="camera_on" if cam_on else "camera_off",
                timestamp=ts,
                source="meeting_baas_bot",
                confidence="verified",
                raw_event_ref=event_name,
            )
            recorded_ids.append(ev["event_id"])

    return {"status": "accepted" if recorded_ids else "ignored", "event_ids": recorded_ids, "meeting_id": canonical_mid}


@router.post("/admin/ingest/reconcile")
def admin_reconcile_ingest(user: dict[str, Any] = Depends(require_roles("admin"))):
    """Run scheduled/manual reconciliation for meetings missing Google Meet sync."""
    db = get_db()
    return reconcile_pending_meetings(db, organization_id=user["organization_id"])


@router.get("/admin/ingest/jobs")
def admin_list_ingest_jobs(user: dict[str, Any] = Depends(require_roles("admin"))):
    db = get_db()
    jobs = list(
        db.ingest_jobs.find({"organization_id": user["organization_id"]}, {"_id": 0}).sort("updated_at", -1)
    )[:50]
    return {"total_jobs": len(jobs), "jobs": jobs}


@router.get("/admin/health")
def admin_system_health(user: dict[str, Any] = Depends(require_roles("admin"))):
    """Return failed ingest jobs and failed AI summary jobs for the Admin's organization."""
    db = get_db()
    org_id = user["organization_id"]
    failed_ingest_jobs = list(
        db.ingest_jobs.find(
            {"organization_id": org_id, "status": "failed"},
            {"_id": 0},
        ).sort("updated_at", -1)
    )[:25]
    failed_summaries = list(
        db.meeting_summaries.find(
            {"organization_id": org_id, "processing_status": "failed"},
            {"_id": 0, "meeting_id": 1, "error": 1, "generated_at": 1, "model": 1},
        ).sort("generated_at", -1)
    )[:25]
    return {
        "organization_id": org_id,
        "status": "degraded" if (failed_ingest_jobs or failed_summaries) else "healthy",
        "failed_ingest_count": len(failed_ingest_jobs),
        "failed_summary_count": len(failed_summaries),
        "failed_ingest_jobs": failed_ingest_jobs,
        "failed_summaries": failed_summaries,
    }


@router.delete("/admin/meetings/{meeting_id}/data")
def admin_delete_meeting_data(
    meeting_id: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    """Retention & deletion endpoint: purge persisted meeting transcripts, summaries, and analytics in org."""
    db = get_db()
    org_id = user["organization_id"]
    mid = meeting_id.strip()
    if not mid:
        raise HTTPException(status_code=400, detail="meeting_id is required.")

    collections = [
        "transcription_sessions",
        "transcript_segments",
        "meeting_speakers",
        "meeting_summaries",
        "action_items",
        "meeting_participants",
        "participant_activity_events",
        "participant_activity_summary",
        "participant_device_sessions",
        "meet_native_transcript_entries",
        "ingest_jobs",
    ]
    deleted_counts: dict[str, int] = {}
    for col_name in collections:
        col = getattr(db, col_name, None)
        if col is not None and hasattr(col, "delete_many"):
            res = col.delete_many({"organization_id": org_id, "meeting_id": mid})
            deleted_counts[col_name] = int(getattr(res, "deleted_count", 0))
    return {"meeting_id": mid, "organization_id": org_id, "deleted_counts": deleted_counts}


@router.post("/admin/workspace-events/subscribe")
def admin_subscribe_space_events(
    space_name: str,
    pubsub_topic: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    return create_or_renew_space_subscription(
        db,
        user_email=user["google_email"],
        space_name=space_name,
        pubsub_topic=pubsub_topic,
    )


@router.post("/admin/ingest/pubsub-pull")
def admin_pull_pubsub_events(
    subscription_path: str,
    user: dict[str, Any] = Depends(require_roles("admin")),
):
    db = get_db()
    return pull_pubsub_meet_events(
        db,
        subscription_path=subscription_path,
        user_email=user["google_email"],
    )


class BotJoinRequest(BaseModel):
    meeting_url: str = Field(min_length=10, max_length=512)
    bot_name: str = Field(default="Syntra Notetaker", min_length=1, max_length=80)
    consent_granted: bool = False


@router.post("/meetings/{meeting_id}/bot/join")
def join_meeting_with_bot(
    meeting_id: str,
    body: BotJoinRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    if not body.consent_granted:
        raise HTTPException(status_code=400, detail="Explicit participant consent is required to dispatch a meeting bot.")
    db = get_db()
    authorize_meeting_access(db, user, meeting_id)
    try:
        provider = build_meeting_bot_provider()
        return provider.join_meeting(
            meeting_url=body.meeting_url,
            bot_name=body.bot_name,
            metadata={"meeting_id": meeting_id, "organization_id": user["organization_id"]},
        )
    except MeetingBotNotConfiguredError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except MeetingBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/meetings/{meeting_id}/bot/{bot_id}/sync-artifacts")
def sync_meeting_bot_artifacts(
    meeting_id: str,
    bot_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    authorize_meeting_access(db, user, meeting_id)
    try:
        return sync_recall_bot_artifacts(
            db,
            meeting_id=meeting_id,
            organization_id=user["organization_id"],
            bot_id=bot_id,
        )
    except MeetingBotNotConfiguredError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.get("/meetings/{meeting_id}/bot/{bot_id}/status")
def get_meeting_bot_status(
    meeting_id: str,
    bot_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    authorize_meeting_access(db, user, meeting_id)
    try:
        provider = build_meeting_bot_provider()
        return provider.get_bot_status(bot_id=bot_id)
    except MeetingBotNotConfiguredError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except MeetingBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@router.post("/meetings/{meeting_id}/bot/{bot_id}/stop")
def stop_meeting_bot(
    meeting_id: str,
    bot_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    authorize_meeting_access(db, user, meeting_id)
    try:
        provider = build_meeting_bot_provider()
        return provider.stop_bot(bot_id=bot_id)
    except MeetingBotNotConfiguredError as exc:
        raise HTTPException(status_code=501, detail=str(exc)) from exc
    except MeetingBotError as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc
