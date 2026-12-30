"""FastAPI REST & WebSocket endpoints for live meeting transcription and AI meeting intelligence."""

from __future__ import annotations

import asyncio
import base64
import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

from action_item_service import extract_action_items_from_transcript
from db import ensure_indexes, get_db
from meet_sync_service import sync_meet_participants_for_meeting
from meeting_summary_service import generate_meeting_summary_from_transcript
from rbac import get_current_user, new_id, normalize_email, user_can_access_team
from speaker_service import MeetingSpeakerDiarizer, format_speaker_summary
from transcript_repository import (
    create_transcription_session,
    format_offset_hhmmss,
    get_latest_session,
    get_meeting_summary,
    get_session_by_id,
    list_action_items,
    list_meeting_speakers,
    list_transcript_segments,
    replace_action_items,
    save_meeting_summary,
    save_meeting_summary_failure,
    update_action_item_status,
    update_session_status,
    upsert_final_segment,
    upsert_meeting_speaker,
)
from transcription_service import (
    TranscriptionProviderError,
    build_transcription_provider,
)

logger = logging.getLogger("syntra.routes_transcription")

router = APIRouter()


class StartTranscriptionRequest(BaseModel):
    meeting_title: str = Field(default="Scheduled Meeting", min_length=1, max_length=240)
    meeting_link: str | None = Field(default=None, max_length=512)
    team_id: str | None = Field(default=None, max_length=100)
    owner_user_id: str | None = Field(default=None, max_length=100)


class StopTranscriptionRequest(BaseModel):
    session_id: str = Field(min_length=4, max_length=120)
    duration_ms: int = Field(default=0, ge=0)
    generate_intelligence: bool = True


class UpdateActionItemRequest(BaseModel):
    status: Literal["Pending", "In Progress", "Completed"]


def _authorize_meeting_access(
    db: Any,
    user: dict[str, Any],
    meeting_id: str,
    team_id: str | None = None,
) -> dict[str, Any] | None:
    """Enforce org isolation and team/meeting RBAC."""
    org_id = user["organization_id"]
    session_doc = get_latest_session(db, meeting_id=meeting_id, organization_id=org_id)
    effective_team_id = team_id or (session_doc.get("team_id") if session_doc else None)

    if effective_team_id:
        team = db.teams.find_one({"team_id": effective_team_id, "organization_id": org_id})
        if team and not user_can_access_team(user, team):
            raise HTTPException(
                status_code=403,
                detail="Forbidden. You do not have access to this team's meeting.",
            )
    elif session_doc and user["role"] == "employee":
        if session_doc.get("initiated_by") != user["user_id"] and session_doc.get("owner_user_id") != user["user_id"]:
            raise HTTPException(
                status_code=403,
                detail="Forbidden. You do not have access to this meeting's transcript.",
            )
    return session_doc


def _generate_and_persist_intelligence(meeting_id: str, organization_id: str) -> dict[str, Any]:
    """Generate and persist AI summary and action items from stored transcript segments."""
    db = get_db()
    ensure_indexes(db)
    session_doc = get_latest_session(db, meeting_id=meeting_id, organization_id=organization_id)
    segments = list_transcript_segments(db, meeting_id=meeting_id, organization_id=organization_id)

    title = (session_doc or {}).get("meeting_title") or "Syntra Meeting"
    started_at = (session_doc or {}).get("started_at") or ""
    meeting_date = started_at[:10] if len(started_at) >= 10 else ""
    duration_ms = (session_doc or {}).get("duration_ms") or (segments[-1]["end_ms"] if segments else 0)
    duration_fmt = format_offset_hhmmss(duration_ms)
    speakers = format_speaker_summary(segments)

    summary_payload = generate_meeting_summary_from_transcript(
        meeting_title=title,
        meeting_date=meeting_date,
        duration_formatted=duration_fmt,
        participants=speakers,
        segments=segments,
    )
    saved_summary = save_meeting_summary(
        db,
        meeting_id=meeting_id,
        organization_id=organization_id,
        summary_payload=summary_payload,
        model=summary_payload.get("model", "gemini-3.5-flash-lite"),
        segment_count=len(segments),
    )

    raw_actions = extract_action_items_from_transcript(
        meeting_title=title,
        segments=segments,
    )
    saved_actions = replace_action_items(
        db,
        meeting_id=meeting_id,
        organization_id=organization_id,
        items=raw_actions,
    )
    return {"summary": saved_summary, "action_items": saved_actions}


@router.post("/meetings/{meeting_id}/transcription/start")
def start_meeting_transcription(
    meeting_id: str,
    body: StartTranscriptionRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    _authorize_meeting_access(db, user, meeting_id, team_id=body.team_id)

    try:
        provider = build_transcription_provider()
    except TranscriptionProviderError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    session_doc = create_transcription_session(
        db,
        meeting_id=meeting_id,
        organization_id=user["organization_id"],
        initiated_by=user["user_id"],
        meeting_title=body.meeting_title.strip(),
        provider=provider.provider_name,
        team_id=body.team_id,
        meeting_link=body.meeting_link,
        owner_user_id=body.owner_user_id,
    )
    return {
        "session": session_doc,
        "ws_path": f"/ws/meetings/{meeting_id}/transcription?session_id={session_doc['session_id']}",
    }


@router.post("/meetings/{meeting_id}/transcription/stop")
async def stop_meeting_transcription(
    meeting_id: str,
    body: StopTranscriptionRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    _authorize_meeting_access(db, user, meeting_id)
    session_doc = get_session_by_id(db, session_id=body.session_id, organization_id=org_id)
    if not session_doc or session_doc.get("meeting_id") != meeting_id:
        raise HTTPException(status_code=404, detail="Transcription session not found.")

    # Idempotent stop: if already completed and intelligence exists, do not duplicate work.
    if session_doc.get("status") == "completed":
        existing_summary = get_meeting_summary(db, meeting_id=meeting_id, organization_id=org_id)
        sync_res = None
        if session_doc.get("participant_sync_status") not in ("SUCCESS", "ZERO_PARTICIPANTS"):
            sync_res = await asyncio.to_thread(
                sync_meet_participants_for_meeting,
                db,
                meeting_id=meeting_id,
                organization_id=org_id,
                user=user,
                meeting_link=session_doc.get("meeting_link"),
                conference_record_id=session_doc.get("conference_record_id"),
                reference_started_at=session_doc.get("started_at"),
                max_attempts=2,
            )
        return {
            "status": "completed",
            "session": get_session_by_id(db, session_id=body.session_id, organization_id=org_id),
            "intelligence_generated": existing_summary is not None,
            "participant_sync": sync_res,
        }

    update_session_status(
        db,
        body.session_id,
        status="completed",
        duration_ms=body.duration_ms,
        ended=True,
    )

    sync_res = await asyncio.to_thread(
        sync_meet_participants_for_meeting,
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        user=user,
        meeting_link=session_doc.get("meeting_link"),
        conference_record_id=session_doc.get("conference_record_id"),
        reference_started_at=session_doc.get("started_at"),
        max_attempts=3,
    )

    intelligence = None
    intelligence_error = None
    if body.generate_intelligence:
        try:
            intelligence = await asyncio.to_thread(_generate_and_persist_intelligence, meeting_id, org_id)
        except Exception as exc:
            intelligence_error = str(exc)
            logger.warning("Post-meeting AI analysis failed for %s: %s", meeting_id, exc)
            segs = list_transcript_segments(db, meeting_id=meeting_id, organization_id=org_id)
            save_meeting_summary_failure(
                db,
                meeting_id=meeting_id,
                organization_id=org_id,
                error_message=intelligence_error,
                model="gemini-3.5-flash-lite",
                segment_count=len(segs),
            )

    return {
        "status": "completed",
        "session": get_session_by_id(db, session_id=body.session_id, organization_id=org_id),
        "intelligence_generated": intelligence is not None,
        "intelligence_error": intelligence_error,
        "participant_sync": sync_res,
    }


@router.get("/meetings/{meeting_id}/transcript")
def get_meeting_transcript(
    meeting_id: str,
    q: str | None = Query(default=None, max_length=120),
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    session_doc = _authorize_meeting_access(db, user, meeting_id)
    segments = list_transcript_segments(db, meeting_id=meeting_id, organization_id=org_id, query=q)
    speakers = list_meeting_speakers(db, meeting_id=meeting_id, organization_id=org_id)
    return {
        "meeting_id": meeting_id,
        "session": session_doc,
        "total_segments": len(segments),
        "segments": segments,
        "speakers": speakers,
    }


@router.get("/meetings/{meeting_id}/summary")
def get_meeting_summary_endpoint(
    meeting_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    _authorize_meeting_access(db, user, meeting_id)
    summary = get_meeting_summary(db, meeting_id=meeting_id, organization_id=org_id)
    return {
        "meeting_id": meeting_id,
        "available": summary is not None,
        "summary": summary,
    }


@router.post("/meetings/{meeting_id}/summary/regenerate")
async def regenerate_meeting_summary_endpoint(
    meeting_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    _authorize_meeting_access(db, user, meeting_id)
    try:
        result = await asyncio.to_thread(_generate_and_persist_intelligence, meeting_id, org_id)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Failed to generate AI meeting summary: {exc}") from exc
    return {
        "meeting_id": meeting_id,
        "summary": result["summary"],
        "action_items": result["action_items"],
    }


@router.get("/meetings/{meeting_id}/action-items")
def get_meeting_action_items_endpoint(
    meeting_id: str,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    _authorize_meeting_access(db, user, meeting_id)
    items = list_action_items(db, meeting_id=meeting_id, organization_id=org_id)
    return {
        "meeting_id": meeting_id,
        "total": len(items),
        "action_items": items,
    }


@router.patch("/meetings/{meeting_id}/action-items/{action_item_id}")
def update_meeting_action_item_endpoint(
    meeting_id: str,
    action_item_id: str,
    body: UpdateActionItemRequest,
    user: dict[str, Any] = Depends(get_current_user),
):
    db = get_db()
    org_id = user["organization_id"]
    _authorize_meeting_access(db, user, meeting_id)
    updated = update_action_item_status(
        db,
        action_item_id=action_item_id,
        meeting_id=meeting_id,
        organization_id=org_id,
        status=body.status,
    )
    if not updated:
        raise HTTPException(status_code=404, detail="Action item not found.")
    return {"action_item": updated}


@router.websocket("/ws/meetings/{meeting_id}/transcription")
async def websocket_meeting_transcription(websocket: WebSocket, meeting_id: str):
    """Stream 16kHz PCM audio from authenticated user to transcription provider and persist final segments."""
    session_id = (websocket.query_params.get("session_id") or "").strip()
    google_email = normalize_email(websocket.session.get("google_email"))

    if not google_email:
        await websocket.close(code=4401, reason="Authentication required.")
        return

    db = get_db()
    user = db.users.find_one({"google_email": google_email})
    if not user or user.get("status") != "active":
        await websocket.close(code=4403, reason="User account not active.")
        return

    org_id = user["organization_id"]
    if not session_id:
        await websocket.close(code=4400, reason="Missing session_id.")
        return

    session_doc = get_session_by_id(db, session_id=session_id, organization_id=org_id)
    if not session_doc or session_doc.get("meeting_id") != meeting_id:
        await websocket.close(code=4404, reason="Transcription session not found.")
        return

    try:
        _authorize_meeting_access(db, user, meeting_id, team_id=session_doc.get("team_id"))
    except HTTPException:
        await websocket.close(code=4403, reason="Forbidden.")
        return

    await websocket.accept()

    try:
        provider = build_transcription_provider()
        await provider.connect()
    except Exception as exc:
        update_session_status(db, session_id, status="failed", error=str(exc))
        await websocket.send_json({"type": "status", "status": "failed", "error": str(exc)})
        await websocket.close(code=1011)
        return

    update_session_status(db, session_id, status="recording")
    await websocket.send_json({"type": "status", "status": "recording", "provider": provider.provider_name})

    detected_langs: list[str] = list(session_doc.get("detected_languages") or [])
    active_segment_id = new_id("seg")
    latest_offset_ms = int(session_doc.get("duration_ms") or 0)
    stop_requested = False

    diarizer = MeetingSpeakerDiarizer(meeting_id=meeting_id, organization_id=org_id)
    existing_speakers = list_meeting_speakers(
        db,
        meeting_id=meeting_id,
        organization_id=org_id,
        include_centroids=True,
    )
    if existing_speakers:
        diarizer.load_existing_speakers(existing_speakers)

    async def _relay_provider_events() -> None:
        nonlocal active_segment_id
        try:
            async for ev in provider.receive_events():
                if ev.language and ev.language != "auto" and ev.language not in detected_langs:
                    detected_langs.append(ev.language)
                speaker_id, updated_profile = await asyncio.to_thread(
                    diarizer.assign_speaker,
                    start_ms=ev.start_ms,
                    end_ms=ev.end_ms,
                    update_centroids=ev.is_final,
                )
                if updated_profile is not None:
                    upsert_meeting_speaker(
                        db,
                        speaker_doc=updated_profile.to_db_doc(meeting_id, org_id),
                    )
                if ev.is_final:
                    saved = upsert_final_segment(
                        db,
                        session_id=session_id,
                        meeting_id=meeting_id,
                        organization_id=org_id,
                        segment_id=active_segment_id,
                        speaker_id=speaker_id,
                        start_ms=ev.start_ms,
                        end_ms=ev.end_ms,
                        text=ev.text,
                        language=ev.language,
                    )
                    update_session_status(
                        db,
                        session_id,
                        status="transcribing" if not stop_requested else "completed",
                        duration_ms=max(latest_offset_ms, ev.end_ms),
                        detected_languages=detected_langs,
                    )
                    await websocket.send_json({"type": "transcript", "is_final": True, "segment": saved})
                    active_segment_id = new_id("seg")
                else:
                    await websocket.send_json({
                        "type": "transcript",
                        "is_final": False,
                        "segment": {
                            "segment_id": active_segment_id,
                            "meeting_id": meeting_id,
                            "speaker_id": speaker_id,
                            "start_ms": ev.start_ms,
                            "end_ms": ev.end_ms,
                            "start_time": format_offset_hhmmss(ev.start_ms),
                            "end_time": format_offset_hhmmss(ev.end_ms),
                            "text": ev.text,
                            "language": ev.language or "auto",
                            "is_final": False,
                        },
                    })
        except WebSocketDisconnect:
            pass
        except TranscriptionProviderError as exc:
            update_session_status(db, session_id, status="failed", error=str(exc))
            try:
                await websocket.send_json({"type": "status", "status": "failed", "error": str(exc)})
            except Exception:
                pass
        except Exception as exc:
            logger.exception("Unexpected error relaying transcription events")
            update_session_status(db, session_id, status="failed", error=str(exc))

    relay_task = asyncio.create_task(_relay_provider_events())

    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            msg_type = msg.get("type")

            if msg_type == "audio":
                b64 = msg.get("pcm_b64") or ""
                offset_ms = int(msg.get("offset_ms") or latest_offset_ms)
                latest_offset_ms = max(latest_offset_ms, offset_ms)
                if b64:
                    pcm_bytes = base64.b64decode(b64)
                    diarizer.append_audio_pcm16(pcm_bytes, offset_ms)
                    await provider.send_audio_pcm16(pcm_bytes, offset_ms)
            elif msg_type == "pause":
                update_session_status(db, session_id, status="paused", duration_ms=latest_offset_ms)
                await websocket.send_json({"type": "status", "status": "paused"})
            elif msg_type == "resume":
                update_session_status(db, session_id, status="recording", duration_ms=latest_offset_ms)
                await websocket.send_json({"type": "status", "status": "recording"})
            elif msg_type == "stop":
                stop_requested = True
                latest_offset_ms = max(latest_offset_ms, int(msg.get("duration_ms") or 0))
                await websocket.send_json({"type": "status", "status": "finalizing"})
                await provider.finish()
                try:
                    await asyncio.wait_for(relay_task, timeout=4.0)
                except asyncio.TimeoutError:
                    pass
                update_session_status(
                    db,
                    session_id,
                    status="completed",
                    duration_ms=latest_offset_ms,
                    detected_languages=detected_langs,
                    ended=True,
                )
                await websocket.send_json({"type": "status", "status": "fetching_participants"})
                try:
                    await asyncio.to_thread(
                        sync_meet_participants_for_meeting,
                        db,
                        meeting_id=meeting_id,
                        organization_id=org_id,
                        user=user,
                        meeting_link=session_doc.get("meeting_link"),
                        conference_record_id=session_doc.get("conference_record_id"),
                        reference_started_at=session_doc.get("started_at"),
                        max_attempts=2,
                    )
                except Exception as exc:
                    logger.warning("Meet participant sync failed on stop for %s: %s", meeting_id, exc)
                await websocket.send_json({"type": "status", "status": "generating_report"})
                try:
                    await asyncio.to_thread(_generate_and_persist_intelligence, meeting_id, org_id)
                except Exception as exc:
                    logger.warning("Background intelligence generation failed for %s: %s", meeting_id, exc)
                await websocket.send_json({"type": "status", "status": "completed"})
                break
    except WebSocketDisconnect:
        if not stop_requested:
            # Preserve already persisted finalized segments on unexpected disconnect
            update_session_status(
                db,
                session_id,
                status="reconnecting",
                duration_ms=latest_offset_ms,
                detected_languages=detected_langs,
            )
    finally:
        if not relay_task.done():
            relay_task.cancel()
            try:
                await relay_task
            except asyncio.CancelledError:
                pass
            except Exception:
                pass
        await provider.close()
