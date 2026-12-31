"""Recall.ai webhook verification, real-time transcript/event ingestion, and artifact sync."""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import time
from typing import Any, Mapping

import requests
from pymongo.database import Database

from meeting_bot_service import RecallBotProvider, build_meeting_bot_provider
from participant_activity_service import (
    record_activity_event,
    resolve_canonical_meeting_id,
)
from rbac import utc_now_iso
from transcript_repository import upsert_final_segment, upsert_meeting_speaker
from transcription_service import detect_script_language

logger = logging.getLogger("syntra.recall")

RECALL_EVENT_MAP: dict[str, str] = {
    "participant_events.join": "participant_joined",
    "participant_events.leave": "participant_left",
    "participant_events.unmute": "mic_on",
    "participant_events.mute": "mic_off",
    "participant_events.mic_on": "mic_on",
    "participant_events.mic_off": "mic_off",
    "participant_events.camera_on": "camera_on",
    "participant_events.camera_off": "camera_off",
    "participant_events.webcam_on": "camera_on",
    "participant_events.webcam_off": "camera_off",
    "participant_events.screenshare_on": "screen_share_on",
    "participant_events.screenshare_off": "screen_share_off",
    "participant_events.speech_on": "speech_on",
    "participant_events.speech_off": "speech_off",
    # Raw action names inside participant_events_download_url JSON
    "join": "participant_joined",
    "leave": "participant_left",
    "mute": "mic_off",
    "unmute": "mic_on",
    "webcam_on": "camera_on",
    "webcam_off": "camera_off",
    "screenshare_on": "screen_share_on",
    "screenshare_off": "screen_share_off",
    "speech_on": "speech_on",
    "speech_off": "speech_off",
}


def verify_recall_webhook_signature(
    raw_body: bytes,
    headers: Mapping[str, str],
    secret: str,
    *,
    tolerance_seconds: int = 300,
) -> bool:
    """Verify Svix (`svix-*`), Standard Webhooks (`webhook-*`), or shared-secret header."""
    clean_secret = (secret or "").strip()
    if not clean_secret:
        return False

    norm_headers = {k.lower(): v for k, v in headers.items()}

    if clean_secret.startswith("whsec_"):
        prefix = "webhook" if "webhook-signature" in norm_headers else "svix"
        msg_id = (norm_headers.get(f"{prefix}-id") or "").strip()
        ts_raw = (norm_headers.get(f"{prefix}-timestamp") or "").strip()
        sig_header = (norm_headers.get(f"{prefix}-signature") or "").strip()
        if not msg_id or not ts_raw or not sig_header or not ts_raw.isdigit():
            return False

        if tolerance_seconds > 0 and abs(time.time() - int(ts_raw)) > tolerance_seconds:
            return False

        try:
            key = base64.b64decode(clean_secret[6:])
        except Exception:
            return False

        signed_content = f"{msg_id}.{ts_raw}.".encode("utf-8") + raw_body
        computed = hmac.new(key, signed_content, hashlib.sha256).digest()

        for entry in sig_header.split(" "):
            parts = entry.split(",", 1)
            if len(parts) != 2 or parts[0] != "v1":
                continue
            try:
                expected = base64.b64decode(parts[1])
            except Exception:
                continue
            if hmac.compare_digest(computed, expected):
                return True
        return False

    provided = (norm_headers.get("x-syntra-recall-secret") or "").strip()
    return bool(provided) and hmac.compare_digest(provided, clean_secret)


def upsert_participant_identity_mapping(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    provider_participant_id: str,
    display_name: str | None = None,
    speaker_id: str | None = None,
    is_host: bool | None = None,
    platform: str | None = None,
    source: str = "recall_ai_bot",
) -> dict[str, Any]:
    """Persist canonical link: provider_participant_id <-> speaker_id <-> display_name."""
    clean_pid = str(provider_participant_id).strip()
    clean_name = (display_name or "").strip() or None
    effective_speaker = (speaker_id or clean_pid).strip()

    doc: dict[str, Any] = {
        "organization_id": organization_id,
        "meeting_id": meeting_id,
        "provider_participant_id": clean_pid,
        "speaker_id": effective_speaker,
        "identity_verified": bool(clean_name),
        "source": source,
        "updated_at": utc_now_iso(),
    }
    if clean_name:
        doc["display_name"] = clean_name
    if is_host is not None:
        doc["is_host"] = bool(is_host)
    if platform:
        doc["platform"] = platform

    col = getattr(db, "participant_identity_mappings", None)
    if col is not None:
        col.update_one(
            {
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "provider_participant_id": clean_pid,
            },
            {"$set": doc},
            upsert=True,
        )

    # Also sync canonical meeting_participants and meeting_speakers without overwriting speaker_id
    mp_col = getattr(db, "meeting_participants", None)
    if mp_col is not None and clean_name:
        mp_col.update_one(
            {
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "participant_id": clean_pid,
            },
            {
                "$set": {
                    "display_name": clean_name,
                    "user_type": "signedin",
                    "identity_type": "RECALL_PARTICIPANT",
                    "provider_participant_id": clean_pid,
                    "updated_at": utc_now_iso(),
                },
                "$setOnInsert": {
                    "organization_id": organization_id,
                    "meeting_id": meeting_id,
                    "participant_id": clean_pid,
                    "sessions": [],
                },
            },
            upsert=True,
        )

    if clean_name:
        upsert_meeting_speaker(
            db,
            speaker_doc={
                "organization_id": organization_id,
                "meeting_id": meeting_id,
                "speaker_id": effective_speaker,
                "display_name": clean_name,
                "provider_participant_id": clean_pid,
                "identity_verified": True,
                "source": source,
            },
        )
    return doc


def _ingest_recall_transcript_chunk(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    session_id: str,
    chunk: dict[str, Any],
    idx: int = 0,
) -> dict[str, Any] | None:
    participant = chunk.get("participant") or {}
    pid = str(participant.get("id") or chunk.get("participant_id") or "").strip()
    pname = (participant.get("name") or chunk.get("participant_name") or "").strip() or None

    words = chunk.get("words") or []
    text = (chunk.get("text") or " ".join(str(w.get("text") or "") for w in words)).strip()
    if not text:
        return None

    def _ts_ms(val: Any) -> int:
        if isinstance(val, dict):
            val = val.get("relative")
        try:
            return max(0, int(float(val or 0) * 1000))
        except (TypeError, ValueError):
            return 0

    start_ms = _ts_ms(words[0].get("start_timestamp")) if words else _ts_ms(chunk.get("start_timestamp"))
    end_ms = _ts_ms(words[-1].get("end_timestamp")) if words else max(start_ms, _ts_ms(chunk.get("end_timestamp")))

    speaker_id = f"recall_{pid}" if pid else "Unidentified Speaker"
    if pid:
        upsert_participant_identity_mapping(
            db,
            meeting_id=meeting_id,
            organization_id=organization_id,
            provider_participant_id=pid,
            display_name=pname,
            speaker_id=speaker_id,
            is_host=participant.get("is_host"),
            platform=participant.get("platform"),
        )

    seg_id = f"rec_{meeting_id}_{speaker_id}_{start_ms}_{idx}"
    saved = upsert_final_segment(
        db,
        session_id=session_id,
        meeting_id=meeting_id,
        organization_id=organization_id,
        segment_id=seg_id,
        speaker_id=speaker_id,
        start_ms=start_ms,
        end_ms=end_ms,
        text=text,
        language=detect_script_language(text),
    )
    extra_fields = {
        "provider_participant_id": pid or None,
        "speaker_display_name": pname or ("Unidentified Speaker" if not pid else speaker_id),
        "identity_verified": bool(pname),
        "source": "recall_ai_bot",
    }
    db.transcript_segments.update_one(
        {"organization_id": organization_id, "meeting_id": meeting_id, "segment_id": seg_id},
        {"$set": extra_fields},
    )
    saved.update(extra_fields)
    return saved


def ingest_recall_webhook_payload(db: Database, payload: dict[str, Any]) -> dict[str, Any]:
    """Process Recall.ai realtime webhooks (`transcript.data`, `participant_events.*`, `bot.done`)."""
    event_name = str(payload.get("event") or "").strip()
    data = payload.get("data") or {}
    bot_meta = (data.get("bot") or {}).get("metadata") or data.get("metadata") or {}

    raw_meeting_id = str(data.get("meeting_id") or bot_meta.get("meeting_id") or data.get("meeting_url") or "").strip()
    org_id = str(data.get("organization_id") or bot_meta.get("organization_id") or "").strip()
    bot_id = str((data.get("bot") or {}).get("id") or data.get("bot_id") or "").strip()

    if not raw_meeting_id or not org_id:
        return {"status": "ignored", "reason": "missing_meeting_or_org"}

    canonical_mid = resolve_canonical_meeting_id(db, organization_id=org_id, meeting_key=raw_meeting_id)
    sess = db.transcription_sessions.find_one(
        {"organization_id": org_id, "meeting_id": canonical_mid},
        {"_id": 0, "session_id": 1},
        sort=[("started_at", -1)],
    )
    session_id = (sess or {}).get("session_id") or f"recall_sess_{canonical_mid}"

    if event_name == "transcript.data":
        chunk = (data.get("data") or data) if isinstance(data.get("data"), dict) else data
        saved = _ingest_recall_transcript_chunk(
            db,
            meeting_id=canonical_mid,
            organization_id=org_id,
            session_id=session_id,
            chunk=chunk,
        )
        return {
            "status": "accepted" if saved else "ignored",
            "meeting_id": canonical_mid,
            "segment_id": saved["segment_id"] if saved else None,
        }

    if event_name in ("bot.done", "recording.done") and bot_id:
        try:
            sync_res = sync_recall_bot_artifacts(
                db,
                meeting_id=canonical_mid,
                organization_id=org_id,
                bot_id=bot_id,
            )
            return {"status": "synced_artifacts", "meeting_id": canonical_mid, **sync_res}
        except Exception as exc:
            logger.warning("Recall artifact sync failed for bot %s: %s", bot_id, exc)
            return {"status": "artifact_sync_deferred", "meeting_id": canonical_mid, "error": str(exc)}

    mapped_type = RECALL_EVENT_MAP.get(event_name)
    participant = data.get("participant") or (data.get("data") or {}).get("participant") or {}
    pid = str(participant.get("id") or data.get("participant_id") or "").strip()
    pname = (participant.get("name") or data.get("participant_name") or "").strip() or None
    ts = (
        (data.get("timestamp") or {}).get("absolute")
        if isinstance(data.get("timestamp"), dict)
        else data.get("timestamp")
    )

    if pid:
        upsert_participant_identity_mapping(
            db,
            meeting_id=canonical_mid,
            organization_id=org_id,
            provider_participant_id=pid,
            display_name=pname,
            speaker_id=f"recall_{pid}",
            is_host=participant.get("is_host"),
            platform=participant.get("platform"),
        )

    if not mapped_type or not pid:
        return {"status": "ignored", "meeting_id": canonical_mid}

    ev = record_activity_event(
        db,
        meeting_id=canonical_mid,
        organization_id=org_id,
        participant_id=pid,
        provider_participant_id=pid,
        participant_name=pname or pid,
        event_type=mapped_type,
        timestamp=ts,
        source="recall_ai_bot",
        confidence="verified",
        raw_event_ref=event_name,
    )
    return {"status": "accepted", "event_id": ev["event_id"], "meeting_id": canonical_mid}


def _fetch_presigned_json(url: str, timeout: float = 20.0) -> Any:
    """Fetch Recall.ai pre-signed download_url without Authorization header."""
    resp = requests.get(url, timeout=timeout)
    resp.raise_for_status()
    return resp.json()


def sync_recall_bot_artifacts(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    bot_id: str,
    provider: RecallBotProvider | None = None,
) -> dict[str, Any]:
    """Fetch finalized participants, participant_events, and transcript artifacts from Recall.ai."""
    if provider is None:
        built = build_meeting_bot_provider()
        if not isinstance(built, RecallBotProvider):
            raise RuntimeError("Active meeting bot provider is not Recall.ai.")
        provider = built

    bot_data = provider.get_bot_status(bot_id=bot_id)
    shortcuts = bot_data.get("media_shortcuts") or {}
    if not shortcuts and isinstance(bot_data.get("recordings"), list) and bot_data["recordings"]:
        shortcuts = bot_data["recordings"][0].get("media_shortcuts") or {}

    pe_data = (shortcuts.get("participant_events") or {}).get("data") or {}
    tr_data = (shortcuts.get("transcript") or {}).get("data") or {}

    participants_synced = 0
    events_synced = 0
    segments_synced = 0

    if pe_data.get("participants_download_url"):
        plist = _fetch_presigned_json(pe_data["participants_download_url"])
        for p in plist if isinstance(plist, list) else []:
            pid = str(p.get("id") or "").strip()
            if not pid:
                continue
            upsert_participant_identity_mapping(
                db,
                meeting_id=meeting_id,
                organization_id=organization_id,
                provider_participant_id=pid,
                display_name=p.get("name"),
                speaker_id=f"recall_{pid}",
                is_host=p.get("is_host"),
                platform=p.get("platform"),
            )
            participants_synced += 1

    if pe_data.get("participant_events_download_url"):
        evlist = _fetch_presigned_json(pe_data["participant_events_download_url"])
        for ev in evlist if isinstance(evlist, list) else []:
            action = str(ev.get("action") or ev.get("event") or "").strip()
            mapped = RECALL_EVENT_MAP.get(action)
            part = ev.get("participant") or {}
            pid = str(part.get("id") or ev.get("participant_id") or "").strip()
            if not mapped or not pid:
                continue
            ts_obj = ev.get("timestamp")
            ts_abs = ts_obj.get("absolute") if isinstance(ts_obj, dict) else ts_obj
            record_activity_event(
                db,
                meeting_id=meeting_id,
                organization_id=organization_id,
                participant_id=pid,
                provider_participant_id=pid,
                participant_name=part.get("name") or pid,
                event_type=mapped,
                timestamp=ts_abs,
                source="recall_ai_bot",
                confidence="verified",
                raw_event_ref=action,
            )
            events_synced += 1

    if tr_data.get("download_url"):
        tr_items = _fetch_presigned_json(tr_data["download_url"])
        sess = db.transcription_sessions.find_one(
            {"organization_id": organization_id, "meeting_id": meeting_id},
            {"_id": 0, "session_id": 1},
            sort=[("started_at", -1)],
        )
        session_id = (sess or {}).get("session_id") or f"recall_sess_{meeting_id}"
        for idx, chunk in enumerate(tr_items if isinstance(tr_items, list) else []):
            if _ingest_recall_transcript_chunk(
                db,
                meeting_id=meeting_id,
                organization_id=organization_id,
                session_id=session_id,
                chunk=chunk,
                idx=idx,
            ):
                segments_synced += 1

    return {
        "bot_id": bot_id,
        "participants_synced": participants_synced,
        "events_synced": events_synced,
        "segments_synced": segments_synced,
    }
