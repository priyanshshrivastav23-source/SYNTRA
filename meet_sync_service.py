"""Google Meet Conference Record Resolution & Participant Synchronization Service.

Resolves the actual Google Meet `conferenceRecord` associated with a Syntra
meeting (via `conference_record_id`, `meeting_link`, or `meeting_code`), paginates
all `participants` and `participantSessions` with bounded exponential-backoff retry,
and persists normalized records into MongoDB without ever fabricating data.
"""

from __future__ import annotations

import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import quote

from fastapi import HTTPException
from google.auth.transport.requests import AuthorizedSession
from pymongo.database import Database

from db import ensure_indexes
from participant_activity_service import sync_meet_join_leave_events
from participant_analytics_service import build_meeting_participant_analytics
from participant_device_service import sync_participant_device_sessions
from rbac import load_user_credentials, participant_matches_user, utc_now_iso

logger = logging.getLogger("syntra.meet_sync")

MEET_SCOPE = "https://www.googleapis.com/auth/meetings.space.readonly"
MEET_CODE_RE = re.compile(r"([a-z]{3}-[a-z]{4}-[a-z]{3})", re.IGNORECASE)
CONFERENCE_MATCH_WINDOW_SECONDS = 6 * 3600  # ±6h window for recurring / reused Meet codes


def extract_meeting_code(meeting_link_or_code: str | None) -> str | None:
    if not meeting_link_or_code:
        return None
    m = MEET_CODE_RE.search(meeting_link_or_code.strip())
    return m.group(1).lower() if m else None


def _parse_dt(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _normalize_identity_type(user_type: str) -> str:
    if user_type == "signedin":
        return "SIGNED_IN_USER"
    if user_type == "anonymous":
        return "ANONYMOUS_USER"
    if user_type == "phone":
        return "PHONE_USER"
    return "UNKNOWN"


def compute_session_interval_union_seconds(
    sessions: list[dict[str, Any]],
    *,
    conference_end_time: str | None = None,
) -> tuple[int | None, bool]:
    """Compute non-overlapping union of [join_time, leave_time] intervals in seconds.

    Prevents double-counting when a participant joins from two devices simultaneously.
    Returns (union_seconds_or_none, has_active_session).
    """
    conf_end_dt = _parse_dt(conference_end_time)
    intervals: list[tuple[datetime, datetime]] = []
    has_active = False

    for sess in sessions:
        start_dt = _parse_dt(sess.get("join_time") or sess.get("startTime"))
        end_dt = _parse_dt(sess.get("leave_time") or sess.get("endTime"))
        if start_dt is None:
            continue
        if end_dt is None:
            has_active = True
            if conf_end_dt is not None and conf_end_dt >= start_dt:
                end_dt = conf_end_dt
            else:
                continue
        if end_dt >= start_dt:
            intervals.append((start_dt, end_dt))

    if not intervals:
        return None, has_active

    intervals.sort(key=lambda iv: (iv[0], iv[1]))
    merged: list[tuple[datetime, datetime]] = [intervals[0]]
    for start_dt, end_dt in intervals[1:]:
        prev_start, prev_end = merged[-1]
        if start_dt <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end_dt))
        else:
            merged.append((start_dt, end_dt))

    total_sec = sum(int((e - s).total_seconds()) for s, e in merged)
    return total_sec, has_active


def _meet_request(
    session: AuthorizedSession,
    path: str,
    *,
    meeting_id: str,
    conference_record_name: str | None = None,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    import main as app_main

    url = f"{app_main.MEET_API_BASE}{path}"
    resp = session.get(url, params=params, timeout=20)
    logger.info(
        "Meet API request: meeting_id=%s conference=%s endpoint=%s status=%s ts=%s",
        meeting_id,
        conference_record_name or "-",
        path,
        resp.status_code,
        utc_now_iso(),
    )
    if resp.status_code in (401, 403):
        raise HTTPException(
            status_code=resp.status_code,
            detail="Google Meet API permission denied or token expired. Please reconnect Google with Meet read permissions.",
        )
    if resp.status_code == 404:
        raise HTTPException(status_code=404, detail="Google Meet conference record not found.")
    if not resp.ok:
        raise HTTPException(
            status_code=502,
            detail=f"Google Meet API request failed (HTTP {resp.status_code}).",
        )
    return resp.json()


def _list_paginated(
    session: AuthorizedSession,
    path: str,
    *,
    items_key: str,
    meeting_id: str,
    conference_record_name: str | None = None,
    params: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    page_token: str | None = None
    page_num = 0
    while True:
        page_num += 1
        req_params = dict(params or {})
        req_params.setdefault("pageSize", 250)
        if page_token:
            req_params["pageToken"] = page_token

        payload = _meet_request(
            session,
            path,
            meeting_id=meeting_id,
            conference_record_name=conference_record_name,
            params=req_params,
        )
        batch = payload.get(items_key) or []
        collected.extend(batch)
        page_token = payload.get("nextPageToken")
        logger.info(
            "Meet API pagination: meeting_id=%s endpoint=%s page=%d returned=%d has_next=%s",
            meeting_id,
            path,
            page_num,
            len(batch),
            bool(page_token),
        )
        if not page_token:
            break
    return collected


def resolve_conference_record(
    session: AuthorizedSession,
    *,
    meeting_id: str,
    meeting_code: str | None,
    conference_record_id: str | None = None,
    reference_started_at: str | None = None,
) -> dict[str, Any] | None:
    """Resolve the matching Google Meet conferenceRecord resource."""
    if conference_record_id:
        safe_id = quote(conference_record_id.strip(), safe="")
        try:
            return _meet_request(
                session,
                f"/conferenceRecords/{safe_id}",
                meeting_id=meeting_id,
                conference_record_name=conference_record_id,
            )
        except HTTPException as exc:
            if exc.status_code != 404:
                raise

    if not meeting_code:
        return None

    records = _list_paginated(
        session,
        "/conferenceRecords",
        items_key="conferenceRecords",
        meeting_id=meeting_id,
        params={"filter": f'space.meeting_code="{meeting_code}"', "pageSize": 50},
    )
    if not records:
        return None

    ref_dt = _parse_dt(reference_started_at)
    if not ref_dt:
        records.sort(key=lambda r: r.get("startTime") or "", reverse=True)
        return records[0]

    # Pick the conference record closest in startTime within a bounded ±6h window
    # so recurring meetings or reused Meet codes never bind to an unrelated conference.
    candidates: list[tuple[float, dict[str, Any]]] = []
    for rec in records:
        rec_dt = _parse_dt(rec.get("startTime"))
        if not rec_dt:
            continue
        diff = abs((rec_dt - ref_dt).total_seconds())
        if diff <= CONFERENCE_MATCH_WINDOW_SECONDS:
            candidates.append((diff, rec))

    if not candidates:
        logger.warning(
            "No conferenceRecord within ±%ds for meeting_id=%s code=%s",
            CONFERENCE_MATCH_WINDOW_SECONDS,
            meeting_id,
            meeting_code,
        )
        return None
    candidates.sort(key=lambda pair: pair[0])
    return candidates[0][1]


def sync_meet_participants_for_meeting(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    user: dict[str, Any],
    meeting_link: str | None = None,
    conference_record_id: str | None = None,
    reference_started_at: str | None = None,
    max_attempts: int = 3,
) -> dict[str, Any]:
    """Fetch Google Meet participants & sessions with bounded retry and persist to MongoDB."""
    import main as app_main

    ensure_indexes(db)
    session_doc = db.transcription_sessions.find_one(
        {"meeting_id": meeting_id, "organization_id": organization_id},
        {"_id": 0},
        sort=[("started_at", -1)],
    )
    eff_link = meeting_link or (session_doc or {}).get("meeting_link")
    eff_conf_id = conference_record_id or (session_doc or {}).get("conference_record_id")
    eff_started = reference_started_at or (session_doc or {}).get("started_at")

    # If meeting_id itself is already a Google Meet conference record ID (e.g. from /meet/conferences),
    # allow direct lookup when no meeting_link is present.
    meeting_code = extract_meeting_code(eff_link)
    if not eff_conf_id and not meeting_code and not eff_link:
        eff_conf_id = meeting_id if "-" in meeting_id or len(meeting_id) >= 16 else None

    if not eff_conf_id and not meeting_code:
        status_out = {
            "participant_sync_status": "NO_MEET_LINK",
            "participant_sync_error": "No Google Meet link or conference record ID is associated with this meeting.",
            "conference_record_id": None,
            "participants_count": 0,
        }
        if session_doc:
            db.transcription_sessions.update_one(
                {"session_id": session_doc["session_id"]},
                {"$set": status_out},
            )
        return status_out

    # Resolve credentials from caller, initiator, owner, or org Admin/Manager fallback
    candidate_emails: list[str] = [user["google_email"]]
    for uid_field in ("initiated_by", "owner_user_id"):
        uid = (session_doc or {}).get(uid_field)
        if uid:
            u_doc = db.users.find_one({"user_id": uid, "organization_id": organization_id})
            if u_doc and u_doc["google_email"] not in candidate_emails:
                candidate_emails.append(u_doc["google_email"])
    for org_u in db.users.find({"organization_id": organization_id, "role": {"$in": ["admin", "manager"]}, "status": "active"}):
        if org_u["google_email"] not in candidate_emails:
            candidate_emails.append(org_u["google_email"])

    creds = None
    last_auth_err: str | None = None
    for email in candidate_emails:
        try:
            creds = load_user_credentials(email, required_scopes=[MEET_SCOPE])
            break
        except HTTPException as exc:
            last_auth_err = exc.detail

    if creds is None:
        status_out = {
            "participant_sync_status": "PERMISSION_DENIED",
            "participant_sync_error": last_auth_err or "Google Meet read permission is required.",
            "conference_record_id": eff_conf_id,
            "participants_count": 0,
        }
        if session_doc:
            db.transcription_sessions.update_one(
                {"session_id": session_doc["session_id"]},
                {"$set": status_out},
            )
        return status_out

    auth_session = AuthorizedSession(creds)
    org_users = list(db.users.find({"organization_id": organization_id}))

    record: dict[str, Any] | None = None
    raw_participants: list[dict[str, Any]] = []
    last_error: str | None = None
    sync_status = "NOT_YET_AVAILABLE"

    for attempt in range(max_attempts):
        if attempt > 0:
            time.sleep(1.5 * attempt)
        try:
            record = resolve_conference_record(
                auth_session,
                meeting_id=meeting_id,
                meeting_code=meeting_code,
                conference_record_id=eff_conf_id,
                reference_started_at=eff_started,
            )
            if not record:
                sync_status = "NOT_YET_AVAILABLE"
                last_error = "Google Meet conference record is not available yet."
                continue

            rec_name = record.get("name", "")
            resolved_conf_id = rec_name.rsplit("/", 1)[-1] if rec_name else eff_conf_id
            if not resolved_conf_id:
                continue

            safe_rec = quote(resolved_conf_id, safe="")
            raw_participants = _list_paginated(
                auth_session,
                f"/conferenceRecords/{safe_rec}/participants",
                items_key="participants",
                meeting_id=meeting_id,
                conference_record_name=rec_name,
            )
            eff_conf_id = resolved_conf_id
            if raw_participants:
                sync_status = "SUCCESS"
                last_error = None
                break
            # If conference is still active (no endTime), retry briefly; if ended with 0, record ZERO_PARTICIPANTS
            if record.get("endTime"):
                sync_status = "ZERO_PARTICIPANTS"
                last_error = None
                break
            sync_status = "NOT_YET_AVAILABLE"
            last_error = "Conference is still active or participant records are still finalizing."
        except HTTPException as exc:
            if exc.status_code in (401, 403):
                sync_status = "PERMISSION_DENIED"
                last_error = str(exc.detail)
                break
            sync_status = "FAILED" if exc.status_code != 404 else "NOT_YET_AVAILABLE"
            last_error = str(exc.detail)
        except Exception as exc:
            sync_status = "FAILED"
            last_error = f"Unexpected Meet sync error: {exc}"

    formatted_participants: list[dict[str, Any]] = []
    if record and eff_conf_id and raw_participants:
        safe_rec = quote(eff_conf_id, safe="")
        now_iso = utc_now_iso()
        for raw_p in raw_participants:
            p = app_main._format_participant(raw_p)
            pid = p.get("participant_id")
            if not pid:
                continue
            safe_pid = quote(pid, safe="")
            raw_sessions = _list_paginated(
                auth_session,
                f"/conferenceRecords/{safe_rec}/participants/{safe_pid}/participantSessions",
                items_key="participantSessions",
                meeting_id=meeting_id,
                conference_record_name=record.get("name"),
            )
            sessions_out: list[dict[str, Any]] = []
            for rs in raw_sessions:
                jt = rs.get("startTime")
                lt = rs.get("endTime")
                dur = app_main._duration_seconds(jt, lt)
                sname = rs.get("name", "")
                sessions_out.append({
                    "session_id": sname.rsplit("/", 1)[-1] if sname else None,
                    "join_time": jt,
                    "join_time_formatted": app_main._format_ist(jt),
                    "leave_time": lt,
                    "leave_time_formatted": app_main._format_ist(lt),
                    "duration_seconds": dur,
                    "duration_formatted": app_main._format_duration(dur),
                })

            total_sec, has_active_session = compute_session_interval_union_seconds(
                sessions_out,
                conference_end_time=(record or {}).get("endTime"),
            )
            matched_uid = None
            for ou in org_users:
                if participant_matches_user(p, ou):
                    matched_uid = ou["user_id"]
                    break

            p_entry = {
                **p,
                "identity_type": _normalize_identity_type(p.get("user_type") or "unknown"),
                "matched_user_id": matched_uid,
                "has_active_session": has_active_session,
                "total_attendance_duration": {
                    "duration_seconds": total_sec,
                    "duration_formatted": app_main._format_duration(total_sec),
                },
                "total_sessions": len(sessions_out),
                "sessions": sessions_out,
            }
            formatted_participants.append(p_entry)

            # Persist normalized participant document (never merge different resource IDs)
            db.meeting_participants.update_one(
                {
                    "organization_id": organization_id,
                    "meeting_id": meeting_id,
                    "participant_id": pid,
                },
                {
                    "$set": {
                        "organization_id": organization_id,
                        "meeting_id": meeting_id,
                        "conference_record_id": eff_conf_id,
                        "participant_id": pid,
                        "resource_name": p.get("resource_name"),
                        "display_name": p.get("name") or "Unnamed participant",
                        "identity_type": p_entry["identity_type"],
                        "user_type": p.get("user_type") or "unknown",
                        "google_user_id": p.get("identifier"),
                        "matched_user_id": matched_uid,
                        "earliest_join_time": p.get("first_join_time"),
                        "latest_leave_time": p.get("last_leave_time"),
                        "sessions": sessions_out,
                        "total_attendance_seconds": total_sec,
                        "data_source": "google_meet_rest_v2",
                        "data_availability_status": "available",
                        "updated_at": now_iso,
                    }
                },
                upsert=True,
            )

        sync_participant_device_sessions(
            db,
            meeting_id=meeting_id,
            organization_id=organization_id,
            participants=formatted_participants,
        )
        sync_meet_join_leave_events(
            db,
            meeting_id=meeting_id,
            organization_id=organization_id,
            participants=formatted_participants,
        )
        build_meeting_participant_analytics(
            db,
            meeting_id=meeting_id,
            organization_id=organization_id,
            participants=formatted_participants,
            meeting_start=(record or {}).get("startTime") or eff_started,
            meeting_end=(record or {}).get("endTime"),
        )
        # Copy Google Meet native transcript entries before 30-day retention expiry
        sync_meet_native_transcripts(
            db,
            auth_session=auth_session,
            conference_record_id=eff_conf_id,
            meeting_id=meeting_id,
            organization_id=organization_id,
        )

    if session_doc:
        db.transcription_sessions.update_one(
            {"session_id": session_doc["session_id"]},
            {
                "$set": {
                    "conference_record_id": eff_conf_id,
                    "meeting_code": meeting_code,
                    "space_name": (record or {}).get("space"),
                    "participant_sync_status": sync_status,
                    "participant_sync_error": last_error,
                    "participant_synced_at": utc_now_iso(),
                }
            },
        )

    return {
        "participant_sync_status": sync_status,
        "participant_sync_error": last_error,
        "conference_record_id": eff_conf_id,
        "meeting_code": meeting_code,
        "participants_count": len(formatted_participants),
        "participants": formatted_participants,
    }


def sync_meet_native_transcripts(
    db: Database,
    *,
    auth_session: AuthorizedSession,
    conference_record_id: str,
    meeting_id: str,
    organization_id: str,
) -> int:
    """Copy Google Meet native transcript entries into MongoDB before Google's 30-day deletion.

    Note: Google Meet native transcripts do not support Hindi; used only as optional backup.
    """
    safe_rec = quote(conference_record_id, safe="")
    try:
        transcripts = _list_paginated(
            auth_session,
            f"/conferenceRecords/{safe_rec}/transcripts",
            items_key="transcripts",
            meeting_id=meeting_id,
            conference_record_name=conference_record_id,
            params={"pageSize": 50},
        )
    except HTTPException as exc:
        logger.info("Meet native transcripts unavailable for %s: %s", conference_record_id, exc.detail)
        return 0

    copied = 0
    now_iso = utc_now_iso()
    for tr in transcripts:
        tr_name = tr.get("name") or ""
        tr_id = tr_name.rsplit("/", 1)[-1] if tr_name else ""
        if not tr_id:
            continue
        safe_tr = quote(tr_id, safe="")
        try:
            entries = _list_paginated(
                auth_session,
                f"/conferenceRecords/{safe_rec}/transcripts/{safe_tr}/entries",
                items_key="transcriptEntries",
                meeting_id=meeting_id,
                conference_record_name=conference_record_id,
                params={"pageSize": 100},
            )
        except HTTPException:
            continue

        for ent in entries:
            ent_name = ent.get("name") or ""
            ent_id = ent_name.rsplit("/", 1)[-1] if ent_name else ""
            if not ent_id:
                continue
            doc = {
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "conference_record_id": conference_record_id,
                "transcript_id": tr_id,
                "entry_id": ent_id,
                "participant": ent.get("participant"),
                "text": ent.get("text") or "",
                "language_code": ent.get("languageCode") or "",
                "start_time": ent.get("startTime"),
                "end_time": ent.get("endTime"),
                "source": "google_meet_native",
                "copied_at": now_iso,
            }
            db.meet_native_transcript_entries.update_one(
                {
                    "organization_id": organization_id,
                    "conference_record_id": conference_record_id,
                    "entry_id": ent_id,
                },
                {"$set": doc},
                upsert=True,
            )
            copied += 1

    return copied
