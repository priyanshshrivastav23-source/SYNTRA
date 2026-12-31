"""MongoDB persistence for transcription sessions, timestamped segments, summaries, and action items."""

from __future__ import annotations

from typing import Any

from pymongo.database import Database

from db import ensure_indexes
from rbac import new_id, utc_now_iso


def format_offset_hhmmss(ms: int) -> str:
    total_sec = max(0, int(ms // 1000))
    hours, rem = divmod(total_sec, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def create_transcription_session(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    initiated_by: str,
    meeting_title: str,
    provider: str,
    team_id: str | None = None,
    meeting_link: str | None = None,
    owner_user_id: str | None = None,
) -> dict[str, Any]:
    ensure_indexes(db)
    now = utc_now_iso()
    doc = {
        "session_id": new_id("tsess"),
        "meeting_id": meeting_id,
        "organization_id": organization_id,
        "initiated_by": initiated_by,
        "owner_user_id": owner_user_id or initiated_by,
        "team_id": team_id,
        "meeting_title": meeting_title,
        "meeting_link": meeting_link,
        "status": "connecting",
        "started_at": now,
        "ended_at": None,
        "duration_ms": 0,
        "transcription_provider": provider,
        "detected_languages": [],
        "error": None,
        "updated_at": now,
    }
    db.transcription_sessions.insert_one(doc)
    doc.pop("_id", None)
    return doc


def update_session_status(
    db: Database,
    session_id: str,
    *,
    status: str,
    duration_ms: int | None = None,
    detected_languages: list[str] | None = None,
    error: str | None = None,
    ended: bool = False,
) -> None:
    updates: dict[str, Any] = {
        "status": status,
        "updated_at": utc_now_iso(),
    }
    if duration_ms is not None:
        updates["duration_ms"] = max(0, int(duration_ms))
    if detected_languages is not None:
        updates["detected_languages"] = list(dict.fromkeys(l for l in detected_languages if l))
    if error is not None:
        updates["error"] = error
    if ended:
        updates["ended_at"] = utc_now_iso()
    db.transcription_sessions.update_one({"session_id": session_id}, {"$set": updates})


def get_latest_session(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
) -> dict[str, Any] | None:
    doc = db.transcription_sessions.find_one(
        {"meeting_id": meeting_id, "organization_id": organization_id},
        {"_id": 0},
        sort=[("started_at", -1)],
    )
    return doc


def get_session_by_id(
    db: Database,
    *,
    session_id: str,
    organization_id: str,
) -> dict[str, Any] | None:
    return db.transcription_sessions.find_one(
        {"session_id": session_id, "organization_id": organization_id},
        {"_id": 0},
    )


def upsert_final_segment(
    db: Database,
    *,
    session_id: str,
    meeting_id: str,
    organization_id: str,
    segment_id: str,
    speaker_id: str,
    start_ms: int,
    end_ms: int,
    text: str,
    language: str | None = None,
) -> dict[str, Any]:
    clean_text = text.strip()
    doc = {
        "segment_id": segment_id,
        "session_id": session_id,
        "meeting_id": meeting_id,
        "organization_id": organization_id,
        "speaker_id": speaker_id,
        "start_ms": max(0, int(start_ms)),
        "end_ms": max(int(start_ms), int(end_ms)),
        "start_time": format_offset_hhmmss(start_ms),
        "end_time": format_offset_hhmmss(end_ms),
        "text": clean_text,
        "language": language or "auto",
        "is_final": True,
        "created_at": utc_now_iso(),
    }
    db.transcript_segments.update_one(
        {"meeting_id": meeting_id, "segment_id": segment_id},
        {"$set": doc},
        upsert=True,
    )
    return doc


def list_transcript_segments(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    query: str | None = None,
) -> list[dict[str, Any]]:
    mongo_query: dict[str, Any] = {
        "meeting_id": meeting_id,
        "organization_id": organization_id,
        "is_final": True,
    }
    docs = list(db.transcript_segments.find(mongo_query, {"_id": 0}).sort("start_ms", 1))
    if query and query.strip():
        q = query.strip().lower()
        docs = [
            d
            for d in docs
            if q in (d.get("text") or "").lower() or q in (d.get("speaker_id") or "").lower()
        ]
    return docs


def save_meeting_summary(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    summary_payload: dict[str, Any],
    model: str,
    segment_count: int = 0,
) -> dict[str, Any]:
    doc = {
        "meeting_id": meeting_id,
        "organization_id": organization_id,
        "overview": summary_payload.get("overview") or {},
        "executive_summary": summary_payload.get("executive_summary") or summary_payload.get("discussion_summary") or "",
        "discussion_summary": summary_payload.get("discussion_summary") or "",
        "key_topics": list(summary_payload.get("key_topics") or []),
        "decisions": list(summary_payload.get("decisions") or []),
        "important_points": list(summary_payload.get("important_points") or []),
        "ai_provider": summary_payload.get("ai_provider") or "google-gemini",
        "model": model,
        "transcript_segment_count": int(segment_count),
        "processing_status": "completed",
        "error": None,
        "generated_at": utc_now_iso(),
    }
    db.meeting_summaries.update_one(
        {"organization_id": organization_id, "meeting_id": meeting_id},
        {"$set": doc},
        upsert=True,
    )
    return doc


def save_meeting_summary_failure(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    error_message: str,
    model: str,
    segment_count: int = 0,
) -> dict[str, Any]:
    doc = {
        "meeting_id": meeting_id,
        "organization_id": organization_id,
        "ai_provider": "google-gemini",
        "model": model,
        "transcript_segment_count": int(segment_count),
        "processing_status": "failed",
        "error": error_message,
        "generated_at": utc_now_iso(),
    }
    db.meeting_summaries.update_one(
        {"organization_id": organization_id, "meeting_id": meeting_id},
        {"$set": doc},
        upsert=True,
    )
    return doc


def upsert_meeting_speaker(
    db: Database,
    *,
    speaker_doc: dict[str, Any],
) -> None:
    db.meeting_speakers.update_one(
        {
            "organization_id": speaker_doc["organization_id"],
            "meeting_id": speaker_doc["meeting_id"],
            "speaker_id": speaker_doc["speaker_id"],
        },
        {"$set": speaker_doc},
        upsert=True,
    )


def rename_meeting_speaker(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    speaker_id: str,
    display_name: str,
) -> dict[str, Any] | None:
    clean_name = display_name.strip()
    if not clean_name:
        return None
    db.meeting_speakers.update_one(
        {
            "organization_id": organization_id,
            "meeting_id": meeting_id,
            "speaker_id": speaker_id,
        },
        {
            "$set": {
                "display_name": clean_name,
                "renamed_at": utc_now_iso(),
            },
            "$setOnInsert": {
                "meeting_id": meeting_id,
                "organization_id": organization_id,
                "speaker_id": speaker_id,
                "sample_count": 0,
            },
        },
        upsert=True,
    )
    db.transcript_segments.update_many(
        {
            "organization_id": organization_id,
            "meeting_id": meeting_id,
            "speaker_id": speaker_id,
        },
        {"$set": {"speaker_display_name": clean_name}},
    )
    return db.meeting_speakers.find_one(
        {
            "organization_id": organization_id,
            "meeting_id": meeting_id,
            "speaker_id": speaker_id,
        },
        {"_id": 0, "centroid": 0},
    )


def list_native_meet_transcript_segments(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    query: str | None = None,
) -> list[dict[str, Any]]:
    """Fallback reader for persisted Google Meet native transcript entries (<30d copy)."""
    col = getattr(db, "meet_native_transcript_entries", None)
    if col is None:
        return []
    filt: dict[str, Any] = {"organization_id": organization_id, "meeting_id": meeting_id}
    if query and query.strip():
        filt["text"] = {"$regex": re.escape(query.strip()), "$options": "i"}
    entries = list(col.find(filt, {"_id": 0}).sort("start_time", 1))
    segments: list[dict[str, Any]] = []
    for idx, entry in enumerate(entries):
        text = (entry.get("text") or "").strip()
        if not text:
            continue
        participant_ref = (entry.get("participant") or "").strip()
        speaker_label = participant_ref.rsplit("/", 1)[-1] if participant_ref else f"Participant {idx + 1}"
        segments.append({
            "segment_id": entry.get("entry_id") or f"meet_entry_{idx}",
            "meeting_id": meeting_id,
            "organization_id": organization_id,
            "speaker_id": speaker_label,
            "start_ms": idx * 1000,
            "end_ms": (idx + 1) * 1000,
            "start_time": (entry.get("start_time") or "")[11:19] or format_offset_hhmmss(idx * 1000),
            "end_time": (entry.get("end_time") or "")[11:19] or format_offset_hhmmss((idx + 1) * 1000),
            "text": text,
            "language": entry.get("language_code") or "auto",
            "is_final": True,
            "source": "google_meet_native",
        })
    return segments


def list_meeting_speakers(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    include_centroids: bool = False,
) -> list[dict[str, Any]]:
    projection: dict[str, int] = {"_id": 0}
    if not include_centroids:
        projection["centroid"] = 0
    return list(
        db.meeting_speakers.find(
            {"organization_id": organization_id, "meeting_id": meeting_id},
            projection,
        ).sort("speaker_id", 1)
    )


def get_meeting_summary(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
) -> dict[str, Any] | None:
    return db.meeting_summaries.find_one(
        {"organization_id": organization_id, "meeting_id": meeting_id},
        {"_id": 0},
    )


def replace_action_items(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    items: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    db.action_items.delete_many({"organization_id": organization_id, "meeting_id": meeting_id})
    now = utc_now_iso()
    docs: list[dict[str, Any]] = []
    for item in items:
        desc = (item.get("description") or "").strip()
        if not desc:
            continue
        doc = {
            "action_item_id": new_id("act"),
            "meeting_id": meeting_id,
            "organization_id": organization_id,
            "description": desc,
            "assigned_to": (item.get("assigned_to") or "").strip() or "Unassigned",
            "deadline": (item.get("deadline") or "").strip() or "Not specified",
            "priority": item.get("priority") if item.get("priority") in ("High", "Medium", "Low") else "Medium",
            "status": "Pending",
            "transcript_segment_id": item.get("transcript_segment_id"),
            "timestamp_label": item.get("timestamp_label") or "",
            "created_at": now,
            "updated_at": now,
        }
        docs.append(doc)
    if docs:
        db.action_items.insert_many([dict(d) for d in docs])
    return docs


def list_action_items(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
) -> list[dict[str, Any]]:
    return list(
        db.action_items.find(
            {"organization_id": organization_id, "meeting_id": meeting_id},
            {"_id": 0},
        ).sort("created_at", 1)
    )


def list_saved_transcription_reports(
    db: Database,
    *,
    user: dict[str, Any],
    team_name_map: dict[str, str],
    accessible_team_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Return completed transcription sessions formatted as MeetingItem-compatible report entries."""
    import main as app_main
    from rbac import get_accessible_teams, user_attended_meeting

    org_id = user["organization_id"]
    role = user.get("role", "employee")
    user_id = user["user_id"]

    team_member_ids: set[str] = {user_id}
    if role == "manager":
        teams = get_accessible_teams(db, user)
        if accessible_team_ids is None:
            accessible_team_ids = {t["team_id"] for t in teams}
        for t in teams:
            team_member_ids.update(t.get("manager_ids", []))
            team_member_ids.update(t.get("employee_ids", []))

    sessions = list(
        db.transcription_sessions.find(
            {"organization_id": org_id, "status": "completed"},
            {"_id": 0},
        ).sort("started_at", -1)
    )

    seen_meeting_ids: set[str] = set()
    reports: list[dict[str, Any]] = []
    for sess in sessions:
        mid = sess.get("meeting_id")
        if not mid or mid in seen_meeting_ids:
            continue

        team_id = sess.get("team_id")
        attended = user_attended_meeting(db, user, mid, sess)
        if role == "manager":
            allowed = bool(
                (team_id and accessible_team_ids is not None and team_id in accessible_team_ids)
                or sess.get("initiated_by") in team_member_ids
                or sess.get("owner_user_id") in team_member_ids
                or attended
            )
            if not allowed:
                continue
        elif role == "employee":
            if team_id and accessible_team_ids is not None and team_id not in accessible_team_ids:
                continue
            if not attended:
                continue

        seen_meeting_ids.add(mid)
        dur_ms = int(sess.get("duration_ms") or 0)
        started_at = sess.get("started_at")
        ended_at = sess.get("ended_at")

        reports.append({
            "meeting_id": mid,
            "conference_record_id": mid,
            "title": sess.get("meeting_title") or "Recorded Meeting",
            "status": "completed",
            "date": started_at[:10] if isinstance(started_at, str) and len(started_at) >= 10 else None,
            "timezone": "Asia/Kolkata",
            "actual_start_time": started_at,
            "actual_start_time_formatted": app_main._format_ist(started_at) if started_at else None,
            "actual_end_time": ended_at,
            "actual_end_time_formatted": app_main._format_ist(ended_at) if ended_at else None,
            "duration_seconds": dur_ms // 1000,
            "duration_formatted": format_offset_hhmmss(dur_ms),
            "report_available": True,
            "attended_by_current_user": attended,
            "team_id": team_id,
            "team_name": team_name_map.get(team_id) if team_id else None,
            "assignment_status": "assigned" if team_id and team_id in team_name_map else "unassigned",
        })

    return reports


def update_action_item_status(
    db: Database,
    *,
    action_item_id: str,
    meeting_id: str,
    organization_id: str,
    status: str,
) -> dict[str, Any] | None:
    if status not in ("Pending", "In Progress", "Completed"):
        return None
    db.action_items.update_one(
        {
            "action_item_id": action_item_id,
            "meeting_id": meeting_id,
            "organization_id": organization_id,
        },
        {"$set": {"status": status, "updated_at": utc_now_iso()}},
    )
    return db.action_items.find_one(
        {
            "action_item_id": action_item_id,
            "meeting_id": meeting_id,
            "organization_id": organization_id,
        },
        {"_id": 0},
    )
