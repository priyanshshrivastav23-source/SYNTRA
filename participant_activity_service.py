"""Participant Activity Event Repository & Lifecycle Tracking.

Stores deduplicated, UTC-timestamped participant events:
- participant_joined, participant_left (from Google Meet API participantSessions)
- mic_on, mic_off, camera_on, camera_off (only from verified observations;
  never fabricated or guessed for unobservable remote participants)
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal

from pymongo.database import Database

from rbac import utc_now_iso

ActivityEventType = Literal[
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

SUPPORTED_EVENT_TYPES: set[str] = {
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
}

MEET_CODE_RE = re.compile(r"([a-z]{3}-[a-z]{4}-[a-z]{3})", re.IGNORECASE)


def resolve_canonical_meeting_id(
    db: Database,
    *,
    organization_id: str,
    meeting_key: str,
) -> str:
    """Resolve a Meet code (`abc-defg-hij`), conferenceRecord ID, or Calendar ID to canonical meeting_id."""
    raw = (meeting_key or "").strip()
    if not raw:
        return raw

    sessions_col = getattr(db, "transcription_sessions", None)
    if sessions_col is not None:
        direct = sessions_col.find_one(
            {"organization_id": organization_id, "meeting_id": raw},
            {"_id": 0, "meeting_id": 1},
            sort=[("started_at", -1)],
        )
        if direct and direct.get("meeting_id"):
            return str(direct["meeting_id"])

        by_conf = sessions_col.find_one(
            {"organization_id": organization_id, "conference_record_id": raw},
            {"_id": 0, "meeting_id": 1},
            sort=[("started_at", -1)],
        )
        if by_conf and by_conf.get("meeting_id"):
            return str(by_conf["meeting_id"])

        code_match = MEET_CODE_RE.search(raw)
        if code_match:
            code = code_match.group(1).lower()
            by_code = sessions_col.find_one(
                {"organization_id": organization_id, "meeting_code": code},
                {"_id": 0, "meeting_id": 1},
                sort=[("started_at", -1)],
            )
            if by_code and by_code.get("meeting_id"):
                return str(by_code["meeting_id"])
            for s in sessions_col.find({"organization_id": organization_id}, {"_id": 0, "meeting_id": 1, "meeting_link": 1, "started_at": 1}).sort("started_at", -1):
                if code in str(s.get("meeting_link") or "").lower():
                    return str(s["meeting_id"])

    return raw


def build_deterministic_event_id(
    *,
    meeting_id: str,
    participant_id: str,
    participant_session_id: str | None,
    event_type: str,
    timestamp: str,
) -> str:
    raw = f"{meeting_id}|{participant_id}|{participant_session_id or ''}|{event_type}|{timestamp}"
    return f"evt_{hashlib.sha256(raw.encode('utf-8')).hexdigest()[:20]}"


def record_activity_event(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    participant_id: str,
    event_type: str,
    timestamp: str | None = None,
    source: str = "syntra_browser_observer",
    confidence: str = "verified",
    participant_session_id: str | None = None,
    participant_name: str | None = None,
    provider_participant_id: str | None = None,
    previous_state: str | None = None,
    new_state: str | None = None,
    capture_status: str = "active",
    raw_event_ref: str | None = None,
    event_value: str | None = None,
) -> dict[str, Any]:
    if event_type not in SUPPORTED_EVENT_TYPES:
        raise ValueError(f"Unsupported activity event_type: {event_type}")
    ts = (timestamp or "").strip() or utc_now_iso()
    inferred_new_state = new_state or event_value or event_type
    event_id = build_deterministic_event_id(
        meeting_id=meeting_id,
        participant_id=participant_id,
        participant_session_id=participant_session_id,
        event_type=event_type,
        timestamp=ts,
    )
    doc = {
        "event_id": event_id,
        "meeting_id": meeting_id,
        "organization_id": organization_id,
        "participant_id": participant_id,
        "provider_participant_id": provider_participant_id or participant_id,
        "participant_name": participant_name or participant_id,
        "participant_session_id": participant_session_id,
        "event_type": event_type,
        "previous_state": previous_state,
        "new_state": inferred_new_state,
        "event_value": inferred_new_state,
        "timestamp": ts,
        "source": source,
        "confidence": confidence,
        "capture_status": capture_status,
        "raw_event_ref": raw_event_ref,
        "observed_at": utc_now_iso(),
    }
    db.participant_activity_events.update_one(
        {
            "organization_id": organization_id,
            "meeting_id": meeting_id,
            "event_id": event_id,
        },
        {"$setOnInsert": doc},
        upsert=True,
    )
    return doc


def sync_meet_join_leave_events(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    participants: list[dict[str, Any]],
) -> int:
    """Persist verified join/leave events from Google Meet participantSessions."""
    inserted = 0
    for p in participants:
        pid = p.get("participant_id") or p.get("resource_name") or ""
        if not pid:
            continue
        pname = p.get("name") or "Unnamed participant"
        for idx, sess in enumerate(p.get("sessions") or []):
            sess_id = sess.get("session_id") or f"{pid}_sess_{idx + 1}"
            if sess.get("join_time"):
                record_activity_event(
                    db,
                    meeting_id=meeting_id,
                    organization_id=organization_id,
                    participant_id=pid,
                    participant_name=pname,
                    participant_session_id=sess_id,
                    event_type="participant_joined",
                    timestamp=sess["join_time"],
                    source="google_meet_participant_sessions",
                    confidence="verified",
                )
                inserted += 1
            if sess.get("leave_time"):
                record_activity_event(
                    db,
                    meeting_id=meeting_id,
                    organization_id=organization_id,
                    participant_id=pid,
                    participant_name=pname,
                    participant_session_id=sess_id,
                    event_type="participant_left",
                    timestamp=sess["leave_time"],
                    source="google_meet_participant_sessions",
                    confidence="verified",
                )
                inserted += 1
    return inserted


def list_participant_activity_events(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    participant_id: str | None = None,
) -> list[dict[str, Any]]:
    query: dict[str, Any] = {
        "organization_id": organization_id,
        "meeting_id": meeting_id,
    }
    if participant_id:
        query["participant_id"] = participant_id
    return list(
        db.participant_activity_events.find(query, {"_id": 0}).sort("timestamp", 1)
    )
