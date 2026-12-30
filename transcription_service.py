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
from dataclasses import dataclass
from typing import Any, AsyncIterator

from google import genai
from google.genai import types

logger = logging.getLogger("syntra.transcription")

DEFAULT_GEMINI_LIVE_MODEL = os.getenv("GEMINI_LIVE_MODEL", "gemini-3.5-transcribe-live").strip()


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
    """Real-time multilingual streaming STT via Gemini Live WebSocket (v1beta)."""

    provider_name = "gemini-live"

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_LIVE_MODEL) -> None:
        if not api_key:
            raise TranscriptionProviderError("GEMINI_API_KEY is not configured on the server.")
        self._client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
        self._model = model
        self._ctx: Any = None
        self._session: Any = None
        self._current_offset_ms = 0
        self._segment_start_ms: int | None = None
        self._buffer = ""
        self._closed = False

    async def connect(self) -> None:
        config = types.LiveConnectConfig(
            response_modalities=["TEXT"],
            input_audio_transcription=types.AudioTranscriptionConfig(),
        )
        self._ctx = self._client.aio.live.connect(model=self._model, config=config)
        self._session = await self._ctx.__aenter__()

    async def send_audio_pcm16(self, pcm_bytes: bytes, offset_ms: int) -> None:
        if not self._session or self._closed or not pcm_bytes:
            return
        self._current_offset_ms = max(self._current_offset_ms, int(offset_ms))
        await self._session.send_realtime_input(
            audio=types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")
        )

    async def finish(self) -> None:
        if self._session and not self._closed:
            try:
                await self._session.send_realtime_input(audio_stream_end=True)
            except Exception:
                logger.debug("Gemini Live audio_stream_end ignored during shutdown.", exc_info=True)

    async def close(self) -> None:
        self._closed = True
        if self._ctx is not None:
            try:
                await self._ctx.__aexit__(None, None, None)
            except Exception:
                logger.debug("Gemini Live context exit error ignored.", exc_info=True)
            finally:
                self._ctx = None
                self._session = None

    async def receive_events(self) -> AsyncIterator[TranscriptEvent]:
        if not self._session:
            return
        try:
            async for message in self._session.receive():
                sc = getattr(message, "server_content", None)
                if sc is None:
                    continue

                in_tr = getattr(sc, "input_transcription", None)
                chunk_text = getattr(in_tr, "text", None) if in_tr else None
                if chunk_text:
                    if self._segment_start_ms is None:
                        self._segment_start_ms = self._current_offset_ms
                    self._buffer = _merge_transcript_chunk(self._buffer, chunk_text)
                    yield TranscriptEvent(
                        text=self._buffer,
                        is_final=False,
                        start_ms=self._segment_start_ms,
                        end_ms=max(self._segment_start_ms, self._current_offset_ms),
                        language=detect_script_language(self._buffer),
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
                    yield TranscriptEvent(
                        text=final_text,
                        is_final=True,
                        start_ms=start_ms,
                        end_ms=end_ms,
                        language=detect_script_language(final_text),
                    )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            if not self._closed:
                raise TranscriptionProviderError(f"Gemini Live stream error: {exc}") from exc

        # Flush any buffered partial text as final when stream cleanly ends.
        if self._buffer.strip():
            final_text = self._buffer.strip()
            start_ms = self._segment_start_ms if self._segment_start_ms is not None else self._current_offset_ms
            self._buffer = ""
            self._segment_start_ms = None
            yield TranscriptEvent(
                text=final_text,
                is_final=True,
                start_ms=start_ms,
                end_ms=max(start_ms, self._current_offset_ms),
                language=detect_script_language(final_text),
            )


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
