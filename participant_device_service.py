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

import os
from typing import Any

from pymongo.database import Database

from rbac import utc_now_iso

# Configurable experimental thresholds for video tile aspect-ratio estimation
VIDEO_AR_DESKTOP_MIN = float(os.getenv("VIDEO_AR_DESKTOP_MIN", "1.25"))
VIDEO_AR_MOBILE_MAX = float(os.getenv("VIDEO_AR_MOBILE_MAX", "0.85"))
VIDEO_AR_MIN_FRAMES = int(os.getenv("VIDEO_AR_MIN_FRAMES", "3"))
VIDEO_AR_CONSISTENCY_MIN = float(os.getenv("VIDEO_AR_CONSISTENCY_MIN", "0.70"))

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


def classify_participant_device(
    *,
    user_type: str = "signedin",
    user_agent: str | None = None,
    client_hints: dict[str, Any] | None = None,
    video_track_settings: dict[str, Any] | None = None,
    provider_device_type: str | None = None,
    client_device_category: str | None = None,
    client_detection_source: str | None = None,
) -> dict[str, Any]:
    """Confidence-based device classification combining verified signals.

    Never uses aspect ratio alone as definitive evidence and never applies
    local browser metadata to remote Google Meet participants.
    """
    evidence: list[str] = []

    if user_type == "phone":
        return {
            "device_category": "Telephone Dial-in",
            "device_source": "google_meet_phone_user",
            "detection_confidence": "verified",
            "confidence_level": "high",
            "detection_status": "verified",
            "evidence_used": ["google_meet_phone_user"],
        }

    if user_type == "anonymous":
        return {
            "device_category": "Unknown",
            "device_source": "google_meet_anonymous_user",
            "detection_confidence": "unavailable",
            "confidence_level": "unavailable",
            "detection_status": "unavailable",
            "evidence_used": [],
        }

    if provider_device_type and provider_device_type in VALID_DEVICE_CATEGORIES and provider_device_type != "Unknown":
        return {
            "device_category": provider_device_type,
            "device_source": client_detection_source or "meeting_bot_provider",
            "detection_confidence": "verified",
            "confidence_level": "high",
            "detection_status": "verified",
            "evidence_used": ["meeting_bot_provider_metadata"],
        }

    if (
        client_device_category
        and client_device_category in VALID_DEVICE_CATEGORIES
        and client_device_category != "Unknown"
    ):
        evidence.append(client_detection_source or "syntra_browser_session")
        return {
            "device_category": client_device_category,
            "device_source": client_detection_source or "syntra_browser_session",
            "detection_confidence": "verified",
            "confidence_level": "high",
            "detection_status": "verified",
            "evidence_used": evidence,
        }

    # Combine User-Agent Client Hints + User-Agent + supporting camera track metadata
    ch = client_hints or {}
    ch_platform = str(ch.get("platform") or "").strip().lower()
    ch_mobile = ch.get("mobile")
    ch_category: str | None = None

    if ch_platform:
        evidence.append(f"ua_client_hints:{ch_platform}")
        if ch_platform in ("android", "ios") and ch_mobile is True:
            ch_category = "Mobile Phone"
        elif ch_platform in ("android", "ipados") and ch_mobile is False:
            ch_category = "Tablet"
        elif ch_platform in ("windows", "macos", "chrome os", "chromeos", "linux") and ch_mobile is not True:
            ch_category = "Laptop/Desktop"

    ua_cat, ua_status = classify_user_agent_device(user_agent)
    if ua_status == "verified":
        evidence.append("browser_user_agent")

    vts = video_track_settings or {}
    if vts.get("width") and vts.get("height"):
        evidence.append(f"camera_track:{vts.get('width')}x{vts.get('height')}")
        if vts.get("facingMode"):
            evidence.append(f"camera_facing:{vts.get('facingMode')}")

    final_cat = ch_category or (ua_cat if ua_status == "verified" else "Unknown")
    if final_cat != "Unknown":
        # High confidence when Client Hints + UA agree or Client Hints is explicit; medium for UA-only
        conf_level = "high" if (ch_category and (ua_cat == ch_category or ua_status != "verified")) else "medium"
        return {
            "device_category": final_cat,
            "device_source": client_detection_source or ("ua_client_hints" if ch_category else "browser_user_agent"),
            "detection_confidence": "verified",
            "confidence_level": conf_level,
            "detection_status": "verified",
            "evidence_used": evidence,
        }

    return {
        "device_category": "Unknown",
        "device_source": "google_meet_signedin_user",
        "detection_confidence": "unavailable",
        "confidence_level": "unavailable",
        "detection_status": "unavailable",
        "evidence_used": [],
    }


def classify_meet_participant_device(
    *,
    user_type: str,
    client_device_category: str | None = None,
    client_detection_source: str | None = None,
) -> dict[str, Any]:
    """Backward-compatible wrapper around `classify_participant_device`."""
    return classify_participant_device(
        user_type=user_type,
        client_device_category=client_device_category,
        client_detection_source=client_detection_source,
    )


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


def _safe_ratio(w: float | int | None, h: float | int | None) -> float | None:
    if not w or not h or float(h) <= 0 or float(w) <= 0:
        return None
    return round(float(w) / float(h), 4)


def aggregate_video_aspect_ratio_classification(
    samples: list[dict[str, Any]],
    *,
    desktop_min: float = VIDEO_AR_DESKTOP_MIN,
    mobile_max: float = VIDEO_AR_MOBILE_MAX,
    min_frames: int = VIDEO_AR_MIN_FRAMES,
    consistency_min: float = VIDEO_AR_CONSISTENCY_MIN,
) -> dict[str, Any]:
    """Classify Laptop/Desktop vs Mobile vs Unknown across multiple sampled video frames.

    Distinguishes original source video aspect ratio (`source_aspect_ratio`),
    rendered participant tile aspect ratio (`tile_aspect_ratio`), and visible
    video-content aspect ratio (`video_content_aspect_ratio`).
    """
    if not samples:
        return {
            "device_type": "Unknown",
            "display_label": "Unknown",
            "confidence": 0.0,
            "evidence_frames": 0,
            "is_estimated": True,
        }

    latest = samples[-1]
    wide_votes = 0
    portrait_votes = 0
    usable_frames = 0
    agreement_count = 0

    for s in samples:
        # Prefer uncropped source video aspect ratio when available; fall back to visible content AR
        src_ar = s.get("source_aspect_ratio")
        vid_ar = s.get("video_content_aspect_ratio")
        primary_ar = src_ar if src_ar is not None else vid_ar
        if primary_ar is None:
            continue
        usable_frames += 1
        if primary_ar >= desktop_min:
            wide_votes += 1
            if vid_ar is not None and vid_ar >= desktop_min:
                agreement_count += 1
        elif primary_ar <= mobile_max:
            portrait_votes += 1
            if vid_ar is not None and vid_ar <= mobile_max:
                agreement_count += 1

    if usable_frames < min_frames:
        return {
            "device_type": "Unknown",
            "display_label": "Unknown",
            "confidence": round(min(0.35, usable_frames * 0.1), 2),
            "evidence_frames": usable_frames,
            "tile_width": latest.get("tile_width", 0),
            "tile_height": latest.get("tile_height", 0),
            "tile_aspect_ratio": latest.get("tile_aspect_ratio", 0),
            "video_content_width": latest.get("video_content_width", 0),
            "video_content_height": latest.get("video_content_height", 0),
            "video_content_aspect_ratio": latest.get("video_content_aspect_ratio", 0),
            "source_aspect_ratio": latest.get("source_aspect_ratio"),
            "observed_at": latest.get("observed_at"),
            "is_estimated": True,
        }

    wide_ratio = wide_votes / usable_frames
    portrait_ratio = portrait_votes / usable_frames

    device_type = "Unknown"
    display_label = "Unknown"
    dominant_ratio = 0.0
    if wide_ratio >= consistency_min and portrait_ratio < 0.2:
        device_type = "Laptop/Desktop"
        display_label = "Laptop/Desktop (Estimated)"
        dominant_ratio = wide_ratio
    elif portrait_ratio >= consistency_min and wide_ratio < 0.2:
        device_type = "Mobile"
        display_label = "Mobile (Estimated)"
        dominant_ratio = portrait_ratio

    if device_type == "Unknown":
        confidence = 0.25
    else:
        frame_factor = min(1.0, usable_frames / 8.0)
        agreement_factor = agreement_count / usable_frames
        # Cap experimental visual estimation confidence at 0.85
        raw_conf = 0.45 * dominant_ratio + 0.25 * frame_factor + 0.15 * agreement_factor
        confidence = round(min(0.85, max(0.35, raw_conf)), 2)

    return {
        "device_type": device_type,
        "display_label": display_label,
        "confidence": confidence,
        "evidence_frames": usable_frames,
        "tile_width": latest.get("tile_width", 0),
        "tile_height": latest.get("tile_height", 0),
        "tile_aspect_ratio": latest.get("tile_aspect_ratio", 0),
        "video_content_width": latest.get("video_content_width", 0),
        "video_content_height": latest.get("video_content_height", 0),
        "video_content_aspect_ratio": latest.get("video_content_aspect_ratio", 0),
        "source_aspect_ratio": latest.get("source_aspect_ratio"),
        "observed_at": latest.get("observed_at"),
        "is_estimated": True,
    }


def record_video_aspect_ratio_observation(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    participant_name: str | None,
    participant_id: str | None,
    tile_width: float,
    tile_height: float,
    video_content_width: float,
    video_content_height: float,
    source_video_width: float | None = None,
    source_video_height: float | None = None,
    observed_at: str | None = None,
) -> dict[str, Any]:
    """Persist sampled tile/video dimensions separately from verified Meet participant records."""
    clean_name = (participant_name or "").strip() or None
    clean_pid = (participant_id or "").strip() or None
    # Unassigned if participant name cannot be reliably associated
    participant_key = clean_pid or clean_name or "unassigned"
    ts = (observed_at or "").strip() or utc_now_iso()

    tile_ar = _safe_ratio(tile_width, tile_height)
    content_ar = _safe_ratio(video_content_width, video_content_height)
    source_ar = _safe_ratio(source_video_width, source_video_height)

    sample = {
        "tile_width": round(float(tile_width), 1),
        "tile_height": round(float(tile_height), 1),
        "tile_aspect_ratio": tile_ar or 0.0,
        "video_content_width": round(float(video_content_width), 1),
        "video_content_height": round(float(video_content_height), 1),
        "video_content_aspect_ratio": content_ar or 0.0,
        "source_aspect_ratio": source_ar,
        "observed_at": ts,
    }

    col = getattr(db, "participant_device_observations", None)
    existing = None
    if col is not None:
        existing = col.find_one(
            {
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "participant_key": participant_key,
            },
            {"_id": 0},
        )

    samples = list((existing or {}).get("samples") or [])
    samples.append(sample)
    if len(samples) > 30:
        samples = samples[-30:]

    aggregated = aggregate_video_aspect_ratio_classification(samples)
    doc = {
        "organization_id": organization_id,
        "meeting_id": meeting_id,
        "participant_key": participant_key,
        "participant_id": clean_pid or participant_key,
        "participant_name": clean_name or "Unassigned",
        "detection_method": "screen_video_aspect_ratio",
        **aggregated,
        "samples": samples,
        "updated_at": utc_now_iso(),
    }

    if col is not None:
        col.update_one(
            {
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "participant_key": participant_key,
            },
            {"$set": doc},
            upsert=True,
        )
    out = dict(doc)
    out.pop("samples", None)
    return out


def list_video_device_observations(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
) -> list[dict[str, Any]]:
    col = getattr(db, "participant_device_observations", None)
    if col is None:
        return []
    return list(
        col.find(
            {"organization_id": organization_id, "meeting_id": meeting_id},
            {"_id": 0, "samples": 0},
        )
    )
