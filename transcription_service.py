"""Modular real-time streaming transcription service.

Active provider: Gemini Live API (`GEMINI_API_KEY`) for multilingual real-time
audio transcription (English, Hindi, Hinglish, and 100+ languages).
Swappable provider boundary: `WisprFlowTranscriptionProvider` is wired for
future Developer Platform (`WISPRFLOW_API_KEY`) use without rewriting routes.
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from typing import Any, AsyncIterator

from google import genai
from google.genai import types

logger = logging.getLogger("syntra.transcription")

DEFAULT_GEMINI_LIVE_MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-3.5-transcribe-live").strip()
DEFAULT_GEMINI_BATCH_MODEL = os.getenv("GEMINI_BATCH_TRANSCRIBE_MODEL", "gemini-3.5-transcribe").strip()
DEFAULT_LIVE_ROTATE_MS = int(os.getenv("GEMINI_LIVE_ROTATE_MS", str(9 * 60 * 1000)))  # 9 min (< 10 min limit)
DEFAULT_LIVE_OVERLAP_MS = int(os.getenv("GEMINI_LIVE_OVERLAP_MS", "3000"))  # 3s audio overlap
PCM16_BYTES_PER_MS = 32  # 16000 Hz * 2 bytes/sample / 1000 ms


class TranscriptionProviderError(RuntimeError):
    """Raised when the configured streaming transcription provider cannot connect or fails."""


@dataclass
class TranscriptEvent:
    text: str
    is_final: bool
    start_ms: int
    end_ms: int
    language: str | None = None
    speaker_id: str = "Speaker 1"


def detect_script_language(text: str) -> str:
    """Detect Devanagari (Hindi) vs Latin (English/Hinglish) script without fabricating accuracy."""
    has_devanagari = bool(re.search(r"[\u0900-\u097F]", text))
    has_latin = bool(re.search(r"[A-Za-z]", text))
    if has_devanagari and has_latin:
        return "hi-en"
    if has_devanagari:
        return "hi"
    if has_latin:
        return "en"
    return "auto"


class StreamingTranscriptionProvider(ABC):
    provider_name: str = "base"

    @abstractmethod
    async def connect(self) -> None: ...

    @abstractmethod
    async def send_audio_pcm16(self, pcm_bytes: bytes, offset_ms: int) -> None: ...

    @abstractmethod
    async def finish(self) -> None: ...

    @abstractmethod
    async def close(self) -> None: ...

    @abstractmethod
    def receive_events(self) -> AsyncIterator[TranscriptEvent]: ...


class GeminiLiveTranscriptionProvider(StreamingTranscriptionProvider):
    """Real-time multilingual streaming STT via Gemini Live WebSocket (v1beta).

    Automatically rotates sessions before the 10-minute Gemini Live limit
    (default 9m) with a 3s rolling audio overlap, overlap text deduplication,
    and reconnect buffering so 60+ minute meetings run without dropping audio.
    """

    provider_name = "gemini-live"

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_GEMINI_LIVE_MODEL,
        *,
        max_session_ms: int = DEFAULT_LIVE_ROTATE_MS,
        overlap_ms: int = DEFAULT_LIVE_OVERLAP_MS,
        max_reconnects: int = 4,
    ) -> None:
        if not api_key:
            raise TranscriptionProviderError("GEMINI_API_KEY is not configured on the server.")
        self._client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        self._model = model
        self._max_session_ms = max(1000, int(max_session_ms))
        self._overlap_ms = max(0, int(overlap_ms))
        self._max_overlap_bytes = self._overlap_ms * PCM16_BYTES_PER_MS
        self._max_reconnects = max(0, int(max_reconnects))

        self._ctx: Any = None
        self._session: Any = None
        self._current_offset_ms = 0
        self._session_start_offset_ms = 0
        self._segment_start_ms: int | None = None
        self._buffer = ""
        self._last_final_text = ""
        self._closed = False
        self._finishing = False
        self._rotating = False
        self._rotation_count = 0

        self._overlap_buffer = bytearray()
        self._pending_audio: deque[tuple[bytes, int]] = deque(maxlen=400)
        self._session_ready = asyncio.Event()
        self._rotate_lock = asyncio.Lock()

    async def _open_session(self) -> None:
        config = types.LiveConnectConfig(
            response_modalities=["TEXT"],
            input_audio_transcription=types.AudioTranscriptionConfig(),
        )
        self._ctx = self._client.aio.live.connect(model=self._model, config=config)
        self._session = await self._ctx.__aenter__()
        self._session_start_offset_ms = self._current_offset_ms
        self._session_ready.set()

    async def _close_current_session(self) -> None:
        self._session_ready.clear()
        if self._ctx is not None:
            try:
                await self._ctx.__aexit__(None, None, None)
            except Exception:
                logger.debug("Gemini Live context exit error ignored.", exc_info=True)
            finally:
                self._ctx = None
                self._session = None

    async def connect(self) -> None:
        await self._open_session()

    def _append_overlap(self, pcm_bytes: bytes) -> None:
        if self._max_overlap_bytes <= 0 or not pcm_bytes:
            return
        self._overlap_buffer.extend(pcm_bytes)
        excess = len(self._overlap_buffer) - self._max_overlap_bytes
        if excess > 0:
            del self._overlap_buffer[:excess]

    async def _flush_pending_audio(self) -> None:
        while self._pending_audio and self._session and not self._closed and not self._rotating:
            chunk, offset_ms = self._pending_audio.popleft()
            self._current_offset_ms = max(self._current_offset_ms, int(offset_ms))
            await self._session.send_realtime_input(
                audio=types.Blob(data=chunk, mime_type="audio/pcm;rate=16000")
            )

    async def _rotate_session(self, *, replay_overlap: bool = True) -> None:
        async with self._rotate_lock:
            if self._closed or self._finishing:
                return
            self._rotating = True
            try:
                if self._session is not None:
                    try:
                        await self._session.send_realtime_input(audio_stream_end=True)
                    except Exception:
                        pass
                await self._close_current_session()
                await self._open_session()
                self._rotation_count += 1
                if replay_overlap and self._overlap_buffer and self._session is not None:
                    await self._session.send_realtime_input(
                        audio=types.Blob(data=bytes(self._overlap_buffer), mime_type="audio/pcm;rate=16000")
                    )
                await self._flush_pending_audio()
            finally:
                self._rotating = False

    async def send_audio_pcm16(self, pcm_bytes: bytes, offset_ms: int) -> None:
        if self._closed or not pcm_bytes:
            return
        self._current_offset_ms = max(self._current_offset_ms, int(offset_ms))
        self._append_overlap(pcm_bytes)

        if self._rotating or not self._session:
            self._pending_audio.append((pcm_bytes, int(offset_ms)))
            return

        if (self._current_offset_ms - self._session_start_offset_ms) >= self._max_session_ms:
            self._pending_audio.append((pcm_bytes, int(offset_ms)))
            await self._rotate_session(replay_overlap=True)
            return

        try:
            await self._flush_pending_audio()
            await self._session.send_realtime_input(
                audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
            )
        except Exception:
            self._pending_audio.append((pcm_bytes, int(offset_ms)))

    async def finish(self) -> None:
        self._finishing = True
        if self._session and not self._closed:
            try:
                await self._flush_pending_audio()
                await self._session.send_realtime_input(audio_stream_end=True)
            except Exception:
                logger.debug("Gemini Live audio_stream_end ignored during shutdown.", exc_info=True)

    async def close(self) -> None:
        self._closed = True
        self._finishing = True
        await self._close_current_session()

    def _emit_final_event(self, raw_text: str, start_ms: int, end_ms: int) -> TranscriptEvent | None:
        deduped = deduplicate_overlap(self._last_final_text, raw_text)
        if not deduped:
            return None
        self._last_final_text = deduped
        return TranscriptEvent(
            text=deduped,
            is_final=True,
            start_ms=start_ms,
            end_ms=end_ms,
            language=detect_script_language(deduped),
        )

    async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        reconnect_attempts = 0
        while not self._closed:
            if not self._session:
                if self._finishing:
                    break
                await asyncio.sleep(0.05)
                continue

            active_session = self._session
            try:
                async for message in active_session.receive():
                    sc = getattr(message, "server_content", None)
                    if sc is None:
                        continue

                    in_tr = getattr(sc, "input_transcription", None)
                    chunk_text = getattr(in_tr, "text", None) if in_tr else None
                    if chunk_text:
                        if self._segment_start_ms is None:
                            self._segment_start_ms = self._current_offset_ms
                        self._buffer = _merge_transcript_chunk(self._buffer, chunk_text)
                        preview = deduplicate_overlap(self._last_final_text, self._buffer)
                        if preview:
                            yield TranscriptEvent(
                                text=preview,
                                is_final=False,
                                start_ms=self._segment_start_ms,
                                end_ms=max(self._segment_start_ms, self._current_offset_ms),
                                language=detect_script_language(preview),
                            )

                    turn_complete = bool(getattr(sc, "turn_complete", False)) or bool(
                        getattr(sc, "generation_complete", False)
                    )
                    in_finished = bool(getattr(in_tr, "finished", False)) if in_tr else False
                    if (turn_complete or in_finished) and self._buffer.strip():
                        final_text = self._buffer.strip()
                        start_ms = self._segment_start_ms if self._segment_start_ms is not None else self._current_offset_ms
                        end_ms = max(start_ms, self._current_offset_ms)
                        self._buffer = ""
                        self._segment_start_ms = None
                        ev = self._emit_final_event(final_text, start_ms, end_ms)
                        if ev is not None:
                            yield ev
                reconnect_attempts = 0
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                if self._closed:
                    break
                if self._rotating:
                    continue
                reconnect_attempts += 1
                if self._finishing or reconnect_attempts > self._max_reconnects:
                    raise TranscriptionProviderError(f"Gemini Live stream error: {exc}") from exc
                logger.warning("Gemini Live stream dropped (attempt %d/%d); reconnecting...", reconnect_attempts, self._max_reconnects)
                await asyncio.sleep(min(2.0, 0.4 * reconnect_attempts))
                await self._rotate_session(replay_overlap=True)
                continue

            # Flush any buffered partial text as final when a session leg ends.
            if self._buffer.strip():
                final_text = self._buffer.strip()
                start_ms = self._segment_start_ms if self._segment_start_ms is not None else self._current_offset_ms
                self._buffer = ""
                self._segment_start_ms = None
                ev = self._emit_final_event(final_text, start_ms, end_ms=max(start_ms, self._current_offset_ms))
                if ev is not None:
                    yield ev

            if self._finishing or self._closed:
                break
            # If the underlying session ended cleanly due to rotation, continue with the new session.
            if self._session is active_session and not self._rotating:
                await self._rotate_session(replay_overlap=True)


def deduplicate_overlap(prev_text: str, new_text: str, max_words: int = 24) -> str:
    """Remove leading words in `new_text` that overlap the trailing words of `prev_text`."""
    clean_new = (new_text or "").strip()
    clean_prev = (prev_text or "").strip()
    if not clean_new or not clean_prev:
        return clean_new

    def _norm(w: str) -> str:
        return re.sub(r"[^\w\u0900-\u097F]", "", w).lower()

    prev_words = clean_prev.split()
    new_words = clean_new.split()
    prev_tail = [_norm(w) for w in prev_words[-max_words:]]
    new_head = [_norm(w) for w in new_words[:max_words]]

    max_k = min(len(prev_tail), len(new_head))
    overlap_k = 0
    for k in range(max_k, 1, -1):
        if prev_tail[-k:] == new_head[:k]:
            overlap_k = k
            break
    if overlap_k == 0 and max_k >= 1 and prev_tail[-1] and prev_tail[-1] == new_head[0]:
        overlap_k = 1

    if overlap_k > 0:
        return " ".join(new_words[overlap_k:]).strip()
    return clean_new


def _merge_transcript_chunk(existing: str, incoming: str) -> str:
    """Merge incremental vs cumulative transcript fragments cleanly without duplicating words."""
    if not existing:
        return incoming.lstrip()
    if incoming.startswith(existing):
        return incoming
    if existing.endswith(incoming):
        return existing
    if existing.endswith(" ") or incoming.startswith((" ", ".", ",", "?", "!", "।")):
        return existing + incoming
    return f"{existing} {incoming}"


class WisprFlowTranscriptionProvider(StreamingTranscriptionProvider):
    """Wispr Flow Developer Platform adapter (requires WISPRFLOW_API_KEY from platform.wisprflow.ai)."""

    provider_name = "wisprflow"

    def __init__(self, api_key: str) -> None:
        if not api_key:
            raise TranscriptionProviderError(
                "WISPRFLOW_API_KEY is not configured. Wispr Flow desktop accounts do not include Developer Platform API access."
            )
        self._api_key = api_key

    async def connect(self) -> None:
        raise TranscriptionProviderError(
            "Wispr Flow Developer API adapter requires an active platform.wisprflow.ai key."
        )

    async def send_audio_pcm16(self, pcm_bytes: bytes, offset_ms: int) -> None:
        return None

    async def finish(self) -> None:
        return None

    async def close(self) -> None:
        return None

    async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        if False:
            yield TranscriptEvent(text="", is_final=True, start_ms=0, end_ms=0)


def build_transcription_provider() -> StreamingTranscriptionProvider:
    preferred = (os.getenv("TRANSCRIPTION_PROVIDER") or "gemini").strip().lower()
    if preferred == "wisprflow":
        return WisprFlowTranscriptionProvider((os.getenv("WISPRFLOW_API_KEY") or "").strip())
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not gemini_key:
        raise TranscriptionProviderError(
            "No streaming transcription API key is configured. Set GEMINI_API_KEY in .env."
        )
    return GeminiLiveTranscriptionProvider(api_key=gemini_key)


def reconcile_chunked_speaker_labels(
    chunk_segments: list[list[dict[str, Any]]],
) -> list[dict[str, Any]]:
    """Reconcile generic speaker labels across <30-min post-meeting chunks using boundary continuity."""
    merged: list[dict[str, Any]] = []
    global_map: dict[tuple[int, str], str] = {}
    next_idx = 1

    for chunk_idx, segs in enumerate(chunk_segments):
        if not segs:
            continue
        # If the previous chunk ended with a speaker and the new chunk starts with the same
        # local speaker tag (or within 2s boundary), preserve continuity where unambiguous.
        last_global = merged[-1]["speaker_id"] if merged else None
        first_local = segs[0].get("speaker_id") or "Speaker 1"
        if chunk_idx > 0 and last_global and (chunk_idx, first_local) not in global_map:
            prev_end = int(merged[-1].get("end_ms") or 0)
            curr_start = int(segs[0].get("start_ms") or 0)
            if abs(curr_start - prev_end) <= 2000:
                global_map[(chunk_idx, first_local)] = last_global

        for seg in segs:
            local_spk = (seg.get("speaker_id") or "Speaker 1").strip()
            key = (chunk_idx, local_spk)
            if key not in global_map:
                global_map[key] = f"Speaker {next_idx}"
                next_idx += 1
            out = dict(seg)
            out["speaker_id"] = global_map[key]
            merged.append(out)
    return merged


def transcribe_consented_audio_wav(
    wav_path: str,
    *,
    consent_granted: bool,
    chunk_seconds: int = 1500,  # 25 minutes (< 30 min gemini-3.5-transcribe limit)
    api_key: str | None = None,
) -> list[dict[str, Any]]:
    """Optional post-meeting pass with `gemini-3.5-transcribe` on consented audio, deleting the file afterward."""
    if not consent_granted:
        raise TranscriptionProviderError("Explicit recording consent is required before post-meeting audio processing.")

    import json as _json
    import wave as _wave
    from pathlib import Path as _Path

    target = _Path(wav_path)
    key = (api_key or os.getenv("GEMINI_API_KEY") or "").strip()
    if not key:
        raise TranscriptionProviderError("GEMINI_API_KEY is not configured on the server.")
    if not target.exists():
        raise TranscriptionProviderError("Consented audio file not found.")

    client = genai.Client(api_key=key)
    chunk_results: list[list[dict[str, Any]]] = []
    max_chunk_sec = min(1740, max(60, int(chunk_seconds)))  # strictly < 30 minutes

    try:
        with _wave.open(str(target), "rb") as wf:
            rate = wf.getframerate()
            channels = wf.getnchannels()
            sampwidth = wf.getsampwidth()
            total_frames = wf.getnframes()
            frames_per_chunk = rate * max_chunk_sec

            chunk_idx = 0
            offset_frames = 0
            while offset_frames < total_frames:
                frames = wf.readframes(frames_per_chunk)
                if not frames:
                    break
                chunk_path = target.with_name(f"{target.stem}_chunk{chunk_idx}.wav")
                try:
                    with _wave.open(str(chunk_path), "wb") as out_wf:
                        out_wf.setnchannels(channels)
                        out_wf.setsampwidth(sampwidth)
                        out_wf.setframerate(rate)
                        out_wf.writeframes(frames)

                    uploaded = client.files.upload(file=str(chunk_path))
                    prompt = (
                        "Transcribe this meeting audio verbatim with speaker diarization. "
                        "Return ONLY a JSON array of objects with keys: "
                        "speaker_id (e.g. 'Speaker 1'), start_ms (integer offset in chunk), "
                        "end_ms (integer offset in chunk), text, language."
                    )
                    resp = client.models.generate_content(
                        model=DEFAULT_GEMINI_BATCH_MODEL,
                        contents=[uploaded, prompt],
                        config=types.GenerateContentConfig(response_mime_type="application/json"),
                    )
                    raw_items = _json.loads(resp.text or "[]")
                    chunk_offset_ms = int((offset_frames * 1000) / rate)
                    norm_items: list[dict[str, Any]] = []
                    for item in raw_items if isinstance(raw_items, list) else []:
                        txt = str(item.get("text") or "").strip()
                        if not txt:
                            continue
                        s_ms = chunk_offset_ms + int(item.get("start_ms") or 0)
                        e_ms = chunk_offset_ms + int(item.get("end_ms") or s_ms)
                        norm_items.append({
                            "speaker_id": str(item.get("speaker_id") or "Speaker 1"),
                            "start_ms": s_ms,
                            "end_ms": max(s_ms, e_ms),
                            "text": txt,
                            "language": str(item.get("language") or detect_script_language(txt)),
                        })
                    chunk_results.append(norm_items)
                finally:
                    chunk_path.unlink(missing_ok=True)
                offset_frames += frames_per_chunk
                chunk_idx += 1
    finally:
        # Always delete consented temporary audio after processing
        target.unlink(missing_ok=True)

    return reconcile_chunked_speaker_labels(chunk_results)
