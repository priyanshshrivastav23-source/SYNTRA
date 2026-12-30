"""Participant Device Detection & Multi-Session Tracking Service.

Classifies participant device categories strictly from verified evidence:
- Google Meet `phoneUser` -> "Telephone Dial-in" (verified)
- Google Meet `anonymousUser` -> "Unknown" (unavailable)
- Google Meet `signedinUser` -> "Unknown" unless a verified Syntra client
  browser session (matching `google_sub` / `user_id`) supplies explicit User-Agent evidence.

Never guesses device types from email addresses, names, or signed-in status alone.
Preserves separate device/reconnection sessions per participant.
"""

from __future__ import annotations

from typing import Any

from pymongo.database import Database

from rbac import utc_now_iso

VALID_DEVICE_CATEGORIES = (
    "Mobile Phone",
    "Laptop/Desktop",
    "Tablet",
    "Meeting Room Device",
    "Telephone Dial-in",
    "Unknown",
)


def classify_user_agent_device(user_agent: str | None) -> tuple[str, str]:
    """Classify a browser User-Agent string into a verified device category."""
    ua = (user_agent or "").strip().lower()
    if not ua:
        return "Unknown", "unavailable"
    if any(tok in ua for tok in ("ipad", "tablet", "playbook", "silk")) or (
        "android" in ua and "mobile" not in ua
    ):
        return "Tablet", "verified"
    if any(tok in ua for tok in ("iphone", "ipod", "windows phone", "blackberry")) or (
        "android" in ua and "mobile" in ua
    ):
        return "Mobile Phone", "verified"
    if any(tok in ua for tok in ("windows nt", "macintosh", "x11", "linux", "cros")):
        return "Laptop/Desktop", "verified"
    return "Unknown", "unavailable"


def classify_meet_participant_device(
    *,
    user_type: str,
    client_device_category: str | None = None,
    client_detection_source: str | None = None,
) -> dict[str, str]:
    """Return device classification metadata using verified Google Meet or client evidence."""
    if user_type == "phone":
        return {
            "device_category": "Telephone Dial-in",
            "device_source": "google_meet_phone_user",
            "detection_confidence": "verified",
            "detection_status": "verified",
        }

    if user_type == "anonymous":
        return {
            "device_category": "Unknown",
            "device_source": "google_meet_anonymous_user",
            "detection_confidence": "unavailable",
            "detection_status": "unavailable",
        }

    if (
        user_type == "signedin"
        and client_device_category
        and client_device_category in VALID_DEVICE_CATEGORIES
        and client_device_category != "Unknown"
    ):
        return {
            "device_category": client_device_category,
            "device_source": client_detection_source or "syntra_browser_session",
            "detection_confidence": "verified",
            "detection_status": "verified",
        }

    # Google Meet `signedinUser` does NOT expose hardware/OS; never guess Laptop/Desktop.
    return {
        "device_category": "Unknown",
        "device_source": "google_meet_signedin_user",
        "detection_confidence": "unavailable",
        "detection_status": "unavailable",
    }


def sync_participant_device_sessions(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    participants: list[dict[str, Any]],
    client_device_by_user_id: dict[str, dict[str, str]] | None = None,
) -> list[dict[str, Any]]:
    """Persist per-session device records without merging separate device sessions."""
    client_map = client_device_by_user_id or {}
    now = utc_now_iso()
    persisted: list[dict[str, Any]] = []

    for p in participants:
        pid = p.get("participant_id") or p.get("resource_name") or ""
        if not pid:
            continue
        user_type = p.get("user_type") or "unknown"
        matched_uid = p.get("matched_user_id")
        client_info = client_map.get(matched_uid, {}) if matched_uid else {}

        sessions = p.get("sessions") or []
        if not sessions:
            sess_id = f"{pid}_primary"
            cls_info = classify_meet_participant_device(
                user_type=user_type,
                client_device_category=client_info.get("device_category"),
                client_detection_source=client_info.get("device_source"),
            )
            doc = {
                "meeting_id": meeting_id,
                "organization_id": organization_id,
                "participant_id": pid,
                "participant_name": p.get("name") or "Unnamed participant",
                "user_type": user_type,
                "participant_session_id": sess_id,
                "join_time": p.get("first_join_time"),
                "leave_time": p.get("last_leave_time"),
                **cls_info,
                "updated_at": now,
            }
            db.participant_device_sessions.update_one(
                {
                    "organization_id": organization_id,
                    "meeting_id": meeting_id,
                    "participant_id": pid,
                    "participant_session_id": sess_id,
                },
                {"$set": doc},
                upsert=True,
            )
            persisted.append(doc)
            continue

        for idx, sess in enumerate(sessions):
            sess_id = sess.get("session_id") or f"{pid}_sess_{idx + 1}"
            existing = db.participant_device_sessions.find_one(
                {
                    "organization_id": organization_id,
                    "meeting_id": meeting_id,
                    "participant_id": pid,
                    "participant_session_id": sess_id,
                },
                {"_id": 0},
            )
            if existing and existing.get("detection_status") == "verified" and not client_info:
                cls_info = {
                    "device_category": existing["device_category"],
                    "device_source": existing["device_source"],
                    "detection_confidence": existing["detection_confidence"],
                    "detection_status": existing["detection_status"],
                }
            else:
                cls_info = classify_meet_participant_device(
                    user_type=user_type,
                    client_device_category=client_info.get("device_category"),
                    client_detection_source=client_info.get("device_source"),
                )
            doc = {
                "meeting_id": meeting_id,
                "organization_id": organization_id,
                "participant_id": pid,
                "participant_name": p.get("name") or "Unnamed participant",
                "user_type": user_type,
                "participant_session_id": sess_id,
                "join_time": sess.get("join_time"),
                "leave_time": sess.get("leave_time"),
                **cls_info,
                "updated_at": now,
            }
            db.participant_device_sessions.update_one(
                {
                    "organization_id": organization_id,
                    "meeting_id": meeting_id,
                    "participant_id": pid,
                    "participant_session_id": sess_id,
                },
                {"$set": doc},
                upsert=True,
            )
            persisted.append(doc)

    return persisted


def list_participant_device_sessions(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
) -> list[dict[str, Any]]:
    return list(
        db.participant_device_sessions.find(
            {"organization_id": organization_id, "meeting_id": meeting_id},
            {"_id": 0},
        ).sort("join_time", 1)
    )
