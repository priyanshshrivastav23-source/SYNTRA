"""Canonical Participant Activity & Speaking Duration Analytics Service.

Computes strictly separated metrics:
1. Attendance & Device Sessions (from Google Meet REST API v2 `participantSessions`)
2. Microphone ON/OFF duration & transition counts (from verified `mic_on`/`mic_off` events)
3. Camera ON/OFF duration & transition counts (from verified `camera_on`/`camera_off` events)
4. Estimated speaking duration, turns & words spoken (from diarized `transcript_segments`
   with overlapping intervals merged per speaker — never conflated with mic ON duration).
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pymongo.database import Database

from participant_activity_service import list_participant_activity_events
from participant_device_service import (
    list_participant_device_sessions,
    list_video_device_observations,
)
from transcript_repository import list_transcript_segments


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _format_duration_human(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    secs = max(0, int(seconds))
    hours, rem = divmod(secs, 3600)
    minutes, sec = divmod(rem, 60)
    parts: list[str] = []
    if hours:
        parts.append(f"{hours} hour{'s' if hours != 1 else ''}")
    if minutes:
        parts.append(f"{minutes} minute{'s' if minutes != 1 else ''}")
    if sec or parts:
        parts.append(f"{sec} second{'s' if sec != 1 else ''}")
    return " ".join(parts)


def calculate_on_off_metrics(
    events: list[dict[str, Any]],
    *,
    on_type: str,
    off_type: str,
    window_start: datetime | None,
    window_end: datetime | None,
) -> dict[str, Any]:
    """Calculate ON/OFF durations and counts strictly from observed events.

    - Returns None for durations when no events were observed (never fakes 0).
    - Deduplicates consecutive identical state transitions.
    - Never assumes an unclosed ON state continued after `window_end`.
    """
    raw = [
        (ev, _parse_iso(ev.get("timestamp")))
        for ev in events
        if ev.get("event_type") in (on_type, off_type, "capture_lost")
    ]
    raw = [(ev, dt) for ev, dt in raw if dt is not None]
    raw.sort(key=lambda pair: pair[1])

    has_toggle = any(ev.get("event_type") in (on_type, off_type) for ev, _ in raw)
    has_capture_lost = any(ev.get("event_type") == "capture_lost" for ev, _ in raw)
    if not has_toggle:
        return {
            "on_duration_seconds": None,
            "on_duration_formatted": None,
            "off_duration_seconds": None,
            "off_duration_formatted": None,
            "on_count": 0,
            "off_count": 0,
            "current_state": "capture_lost" if has_capture_lost else "unknown",
            "data_completeness": "Capture Lost" if has_capture_lost else "Not Captured",
        }

    # Collapse redundant consecutive same-type transitions
    relevant: list[tuple[dict[str, Any], datetime]] = []
    for ev, dt in raw:
        if not relevant or relevant[-1][0].get("event_type") != ev.get("event_type"):
            relevant.append((ev, dt))

    on_count = sum(1 for ev, _ in relevant if ev.get("event_type") == on_type)
    off_count = sum(1 for ev, _ in relevant if ev.get("event_type") == off_type)

    on_seconds = 0
    off_seconds = 0
    state: str | None = None
    last_dt: datetime | None = window_start
    capture_lost_active = False

    for ev, dt in relevant:
        ev_type = ev.get("event_type")
        if state == "on" and last_dt is not None and dt > last_dt:
            on_seconds += int((dt - last_dt).total_seconds())
        elif state == "off" and last_dt is not None and dt > last_dt:
            off_seconds += int((dt - last_dt).total_seconds())

        if ev_type == "capture_lost":
            state = "capture_lost"
            capture_lost_active = True
        else:
            state = "on" if ev_type == on_type else "off"
            capture_lost_active = False
        last_dt = dt

    has_unclosed_trailing = False
    if last_dt is not None and window_end is not None and window_end > last_dt and state in ("on", "off"):
        if state == "on":
            on_seconds += int((window_end - last_dt).total_seconds())
        elif state == "off":
            off_seconds += int((window_end - last_dt).total_seconds())
    elif last_dt is not None and window_end is None and state in ("on", "off"):
        has_unclosed_trailing = True

    if capture_lost_active:
        completeness = "Capture Lost"
    elif has_unclosed_trailing:
        completeness = "Estimated"
    else:
        completeness = "Available"
    return {
        "on_duration_seconds": on_seconds,
        "on_duration_formatted": _format_duration_human(on_seconds),
        "off_duration_seconds": off_seconds if (off_count > 0 or window_end is not None) else None,
        "off_duration_formatted": (
            _format_duration_human(off_seconds)
            if (off_count > 0 or window_end is not None)
            else None
        ),
        "on_count": on_count,
        "off_count": off_count,
        "current_state": state or "unknown",
        "data_completeness": completeness,
    }


def calculate_speaking_metrics_from_transcript(
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Estimate per-speaker speaking duration by merging overlapping intervals."""
    by_speaker: dict[str, list[dict[str, Any]]] = {}
    for seg in segments:
        if not seg.get("is_final", True):
            continue
        spk = (seg.get("speaker_display_name") or seg.get("speaker_id") or "Speaker 1").strip()
        by_speaker.setdefault(spk, []).append(seg)

    results: list[dict[str, Any]] = []
    for spk, segs in sorted(by_speaker.items()):
        intervals: list[tuple[int, int]] = []
        words = 0
        for seg in segs:
            s_ms = max(0, int(seg.get("start_ms") or 0))
            e_ms = max(s_ms, int(seg.get("end_ms") or s_ms))
            if e_ms > s_ms:
                intervals.append((s_ms, e_ms))
            txt = (seg.get("text") or "").strip()
            if txt:
                words += len(txt.split())

        intervals.sort(key=lambda iv: (iv[0], iv[1]))
        merged: list[tuple[int, int]] = []
        for s_ms, e_ms in intervals:
            if not merged or s_ms > merged[-1][1]:
                merged.append((s_ms, e_ms))
            else:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e_ms))

        total_ms = sum(e - s for s, e in merged)
        sec = round(total_ms / 1000)
        results.append({
            "speaker_id": spk,
            "speaking_duration_seconds": sec,
            "speaking_duration_formatted": _format_duration_human(sec),
            "speaking_turn_count": len(segs),
            "total_words_spoken": words,
            "is_estimated": True,
            "estimation_source": "diarized_transcript_segments",
        })

    return results


def build_meeting_participant_analytics(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    participants: list[dict[str, Any]] | None = None,
    meeting_start: str | None = None,
    meeting_end: str | None = None,
) -> dict[str, Any]:
    """Build canonical participant activity & device analytics for a meeting.

    - Separates actual Google Meet participants (`google_meet_rest_v2`) from
      local-only browser observations (`syntra_browser_observer`).
    - When a Meet participant is matched to a Syntra `matched_user_id`, local browser
      mic/device events for that user are attached to the canonical Meet participant
      instead of creating a duplicate row.
    """
    events = list_participant_activity_events(
        db, meeting_id=meeting_id, organization_id=organization_id
    )
    device_sessions = list_participant_device_sessions(
        db, meeting_id=meeting_id, organization_id=organization_id
    )
    video_observations = list_video_device_observations(
        db, meeting_id=meeting_id, organization_id=organization_id
    )
    obs_by_pid = {o["participant_id"]: o for o in video_observations if o.get("participant_id")}
    obs_by_name = {
        str(o.get("participant_name") or "").strip().lower(): o
        for o in video_observations
        if o.get("participant_name") and o.get("participant_name") != "Unassigned"
    }
    segments = list_transcript_segments(
        db, meeting_id=meeting_id, organization_id=organization_id
    )
    speaking_by_speaker = calculate_speaking_metrics_from_transcript(segments)

    # Map matched_user_id -> canonical Google Meet participant_id
    user_to_meet_pid: dict[str, str] = {}
    for p in participants or []:
        pid = p.get("participant_id") or p.get("resource_name") or ""
        muid = p.get("matched_user_id")
        if pid and muid:
            user_to_meet_pid[muid] = pid

    # Group device sessions and events by canonical participant_id
    sessions_by_pid: dict[str, list[dict[str, Any]]] = {}
    for ds in device_sessions:
        canon_pid = user_to_meet_pid.get(ds["participant_id"], ds["participant_id"])
        sessions_by_pid.setdefault(canon_pid, []).append(ds)

    events_by_pid: dict[str, list[dict[str, Any]]] = {}
    timeline_events: list[dict[str, Any]] = []
    seen_timeline_keys: set[tuple[str, str, str]] = set()
    for ev in events:
        canon_pid = user_to_meet_pid.get(ev["participant_id"], ev["participant_id"])
        ev_copy = {**ev, "canonical_participant_id": canon_pid}
        events_by_pid.setdefault(canon_pid, []).append(ev_copy)
        t_key = (canon_pid, ev.get("event_type", ""), ev.get("timestamp", ""))
        if t_key not in seen_timeline_keys:
            seen_timeline_keys.add(t_key)
            timeline_events.append(ev_copy)

    # Build canonical participant list: Meet participants first, then unmatched local-only
    meet_pids: set[str] = set()
    meta_by_pid: dict[str, dict[str, Any]] = {}
    ordered_pids: list[str] = []

    for p in participants or []:
        pid = p.get("participant_id") or p.get("resource_name") or ""
        if pid and pid not in meta_by_pid:
            ordered_pids.append(pid)
            meet_pids.add(pid)
            meta_by_pid[pid] = p

    # Only include local-only observer entries if they were NOT merged into a Meet participant
    local_only_activity: list[dict[str, Any]] = []
    for pid in list(sessions_by_pid.keys()) + list(events_by_pid.keys()):
        if pid not in meta_by_pid:
            ordered_pids.append(pid)
            meta_by_pid[pid] = {}

    m_start_dt = _parse_iso(meeting_start)
    m_end_dt = _parse_iso(meeting_end)

    meet_participants_out: list[dict[str, Any]] = []
    for pid in ordered_pids:
        p_meta = meta_by_pid[pid]
        is_meet_verified = pid in meet_pids
        p_events = events_by_pid.get(pid, [])
        p_sessions = sessions_by_pid.get(pid, [])

        p_name = (
            p_meta.get("name")
            or (p_sessions[0].get("participant_name") if p_sessions else None)
            or (p_events[0].get("participant_name") if p_events else None)
            or "Unnamed participant"
        )

        join_ts = p_meta.get("first_join_time") or (
            p_sessions[0].get("join_time") if p_sessions else None
        )
        leave_ts = p_meta.get("last_leave_time") or (
            p_sessions[-1].get("leave_time") if p_sessions else None
        )
        win_start = _parse_iso(join_ts) or m_start_dt
        win_end = _parse_iso(leave_ts) or m_end_dt

        mic_metrics = calculate_on_off_metrics(
            p_events,
            on_type="mic_on",
            off_type="mic_off",
            window_start=win_start,
            window_end=win_end,
        )
        cam_metrics = calculate_on_off_metrics(
            p_events,
            on_type="camera_on",
            off_type="camera_off",
            window_start=win_start,
            window_end=win_end,
        )
        screen_share_metrics = calculate_on_off_metrics(
            p_events,
            on_type="screen_share_on",
            off_type="screen_share_off",
            window_start=win_start,
            window_end=win_end,
        )

        verified_cats = [
            s.get("device_category")
            for s in p_sessions
            if s.get("detection_status") == "verified" and s.get("device_category") != "Unknown"
        ]
        if len(set(verified_cats)) == 1 and verified_cats:
            primary_device = verified_cats[0]
        elif len(set(verified_cats)) > 1:
            primary_device = "Multiple Devices"
        else:
            primary_device = "Unknown"

        att_sec = (p_meta.get("total_attendance_duration") or {}).get("duration_seconds")
        att_fmt = (p_meta.get("total_attendance_duration") or {}).get("duration_formatted")
        if att_fmt is None and att_sec is not None:
            att_fmt = _format_duration_human(att_sec)

        entry = {
            "meeting_id": meeting_id,
            "organization_id": organization_id,
            "participant_id": pid,
            "participant_name": p_name,
            "user_type": p_meta.get("user_type") or (p_sessions[0].get("user_type") if p_sessions else "unknown"),
            "identity_type": p_meta.get("identity_type") or "UNKNOWN",
            "data_source": "google_meet_rest_v2" if is_meet_verified else "syntra_browser_observer",
            "is_meet_participant": is_meet_verified,
            "device_category": primary_device,
            "experimental_device_estimation": (
                obs_by_pid.get(pid)
                or obs_by_name.get(str(p_name or "").strip().lower())
            ),
            "device_sessions": p_sessions,
            "first_join_time": join_ts,
            "last_leave_time": leave_ts,
            "attendance_duration_seconds": att_sec,
            "attendance_duration_formatted": att_fmt,
            "mic": mic_metrics,
            "camera": cam_metrics,
            "screen_share": screen_share_metrics,
            "captured_event_count": len(p_events),
            "data_completeness": (
                "Available"
                if is_meet_verified
                else ("Estimated" if p_events else "Not Captured")
            ),
            "activity_history": p_events,
        }

        if is_meet_verified:
            meet_participants_out.append(entry)
        else:
            local_only_activity.append(entry)

        db.participant_activity_summary.update_one(
            {
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "participant_id": pid,
            },
            {"$set": entry},
            upsert=True,
        )

    timeline_events.sort(key=lambda e: e.get("timestamp") or "")

    coverage_pool = meet_participants_out if meet_participants_out else local_only_activity
    total_cov = len(coverage_pool)
    mic_cam_captured = sum(
        1
        for row in coverage_pool
        if (row["mic"].get("on_count", 0) + row["mic"].get("off_count", 0) + row["camera"].get("on_count", 0) + row["camera"].get("off_count", 0)) > 0
    )
    device_verified = sum(
        1 for row in coverage_pool if (row.get("device_category") or "Unknown") != "Unknown"
    )
    capture_lost_count = sum(
        1
        for row in (meet_participants_out + local_only_activity)
        if row["mic"].get("current_state") == "capture_lost" or row["camera"].get("current_state") == "capture_lost"
    )
    coverage = {
        "total_participants": total_cov,
        "mic_cam_captured_count": mic_cam_captured,
        "mic_cam_coverage_pct": round((mic_cam_captured / total_cov) * 100.0, 1) if total_cov > 0 else 0.0,
        "device_verified_count": device_verified,
        "device_coverage_pct": round((device_verified / total_cov) * 100.0, 1) if total_cov > 0 else 0.0,
        "capture_lost_count": capture_lost_count,
    }

    return {
        "meeting_id": meeting_id,
        "participants": meet_participants_out,
        "local_observations": local_only_activity,
        "experimental_device_observations": video_observations,
        "speaking_analytics": speaking_by_speaker,
        "activity_timeline": timeline_events,
        "coverage": coverage,
        "capability_notice": {
            "join_leave_source": "Google Meet REST API v2 participantSessions (Available when Meet conference is synced)",
            "device_detection": "Google Meet phoneUser -> Telephone Dial-in; local Syntra browser -> User-Agent; remote Meet participants -> Unknown",
            "mic_camera_tracking": "Google Meet REST API v2 does not expose remote mute/camera events. Local Syntra browser & optional Chrome Extension events are labeled separately.",
            "speaking_duration": "Estimated from WeSpeaker diarized transcript segments (overlapping intervals merged per speaker).",
        },
    }
