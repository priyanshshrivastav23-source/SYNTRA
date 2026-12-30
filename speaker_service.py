"""Real-time neural speaker diarization using WeSpeaker ResNet34 (sherpa-onnx).

Extracts 256-dimensional L2-normalized speaker embeddings from 16kHz mono PCM
audio windows and performs online cosine-similarity clustering per meeting so
multiple speakers are consistently labeled Speaker 1, Speaker 2, Speaker 3, etc.
"""

from __future__ import annotations

import logging
import os
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import sherpa_onnx

from rbac import utc_now_iso

logger = logging.getLogger("syntra.diarization")

DEFAULT_SPEAKER_MODEL_PATH = Path(__file__).resolve().parent / "models" / "wespeaker_en_voxceleb_resnet34.onnx"
SPEAKER_MODEL_PATH = Path(os.getenv("SPEAKER_EMBEDDING_MODEL_PATH") or DEFAULT_SPEAKER_MODEL_PATH)

# Tuned for 16kHz WeSpeaker ResNet34 embeddings (same-speaker ~0.55-0.80, diff-speaker ~0.10-0.28)
SIMILARITY_THRESHOLD = float(os.getenv("SPEAKER_SIMILARITY_THRESHOLD", "0.45"))
MIN_VOICED_RMS = float(os.getenv("SPEAKER_MIN_VOICED_RMS", "0.004"))
MIN_EMBEDDING_SAMPLES = 8000  # 0.50s at 16kHz
SAMPLE_RATE = 16000

_EXTRACTOR_LOCK = threading.Lock()
_EXTRACTOR: sherpa_onnx.SpeakerEmbeddingExtractor | None = None


def get_speaker_extractor() -> sherpa_onnx.SpeakerEmbeddingExtractor:
    """Load the WeSpeaker ONNX model once per process (thread-safe singleton)."""
    global _EXTRACTOR
    if _EXTRACTOR is not None:
        return _EXTRACTOR
    with _EXTRACTOR_LOCK:
        if _EXTRACTOR is not None:
            return _EXTRACTOR
        if not SPEAKER_MODEL_PATH.exists():
            raise RuntimeError(
                f"Speaker diarization model not found at {SPEAKER_MODEL_PATH}. "
                "Download wespeaker_en_voxceleb_resnet34.onnx into models/."
            )
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(SPEAKER_MODEL_PATH),
            num_threads=2,
            debug=False,
            provider="cpu",
        )
        _EXTRACTOR = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        logger.info("Loaded WeSpeaker ONNX speaker embedding extractor (dim=%d)", _EXTRACTOR.dim)
        return _EXTRACTOR


@dataclass
class SpeakerProfile:
    speaker_id: str
    display_name: str
    centroid: np.ndarray
    sample_count: int = 1
    first_seen: str = field(default_factory=utc_now_iso)
    last_seen: str = field(default_factory=utc_now_iso)

    def to_db_doc(self, meeting_id: str, organization_id: str) -> dict[str, Any]:
        return {
            "meeting_id": meeting_id,
            "organization_id": organization_id,
            "speaker_id": self.speaker_id,
            "display_name": self.display_name,
            "centroid": [float(x) for x in self.centroid.tolist()],
            "sample_count": int(self.sample_count),
            "first_seen": self.first_seen,
            "last_seen": self.last_seen,
        }


class MeetingSpeakerDiarizer:
    """Incremental online speaker diarizer scoped to a single meeting."""

    def __init__(
        self,
        *,
        meeting_id: str,
        organization_id: str,
        similarity_threshold: float = SIMILARITY_THRESHOLD,
    ) -> None:
        self.meeting_id = meeting_id
        self.organization_id = organization_id
        self.similarity_threshold = similarity_threshold
        self._extractor = get_speaker_extractor()
        self._speakers: list[SpeakerProfile] = []
        self._last_speaker_id: str | None = None

        # Indexed 16kHz float32 audio timeline chunks: list of (start_ms, samples_np)
        self._audio_chunks: list[tuple[int, np.ndarray]] = []
        self._max_buffer_ms = 120_000  # keep last 2 minutes in RAM

    def load_existing_speakers(self, docs: list[dict[str, Any]]) -> None:
        """Restore speaker centroids on WebSocket reconnect so IDs stay consistent."""
        self._speakers.clear()
        for doc in docs:
            raw_c = doc.get("centroid")
            if not raw_c:
                continue
            vec = np.asarray(raw_c, dtype=np.float32)
            norm = float(np.linalg.norm(vec))
            if norm <= 1e-8:
                continue
            vec = vec / norm
            self._speakers.append(
                SpeakerProfile(
                    speaker_id=doc["speaker_id"],
                    display_name=doc.get("display_name") or doc["speaker_id"],
                    centroid=vec,
                    sample_count=int(doc.get("sample_count") or 1),
                    first_seen=doc.get("first_seen") or utc_now_iso(),
                    last_seen=doc.get("last_seen") or utc_now_iso(),
                )
            )
        if self._speakers:
            self._last_speaker_id = self._speakers[-1].speaker_id

    def append_audio_pcm16(self, pcm_bytes: bytes, offset_ms: int) -> None:
        """Buffer incoming 16kHz mono PCM16 audio with its meeting-relative offset."""
        if not pcm_bytes:
            return
        n_samples = len(pcm_bytes) // 2
        if n_samples <= 0:
            return
        pcm_int16 = np.frombuffer(pcm_bytes[: n_samples * 2], dtype=np.int16)
        samples = (pcm_int16.astype(np.float32)) / 32768.0
        duration_ms = int((n_samples * 1000) / SAMPLE_RATE)
        chunk_start_ms = max(0, int(offset_ms) - duration_ms)
        self._audio_chunks.append((chunk_start_ms, samples))

        # Prune old audio beyond rolling window
        cutoff_ms = max(0, int(offset_ms) - self._max_buffer_ms)
        while len(self._audio_chunks) > 1 and self._audio_chunks[0][0] < cutoff_ms:
            self._audio_chunks.pop(0)

    def _extract_window_samples(self, start_ms: int, end_ms: int) -> np.ndarray:
        """Collect audio samples overlapping [start_ms, end_ms], or fall back to latest ~1.5s."""
        if not self._audio_chunks:
            return np.empty(0, dtype=np.float32)

        parts: list[np.ndarray] = []
        win_start = max(0, int(start_ms) - 250)
        win_end = max(win_start + 1000, int(end_ms) + 250)

        for c_start, samples in self._audio_chunks:
            c_end = c_start + int((len(samples) * 1000) / SAMPLE_RATE)
            if c_end < win_start or c_start > win_end:
                continue
            s_idx = max(0, int(((win_start - c_start) * SAMPLE_RATE) / 1000))
            e_idx = min(len(samples), int(((win_end - c_start) * SAMPLE_RATE) / 1000))
            if e_idx > s_idx:
                parts.append(samples[s_idx:e_idx])

        if not parts:
            # Fallback to the most recent ~1.5s of buffered audio
            tail = [s for _, s in self._audio_chunks[-3:]]
            return np.concatenate(tail) if tail else np.empty(0, dtype=np.float32)

        return np.concatenate(parts)

    def _compute_embedding(self, samples: np.ndarray) -> np.ndarray | None:
        if len(samples) < MIN_EMBEDDING_SAMPLES:
            return None
        rms = float(np.sqrt(np.mean(np.square(samples))))
        if rms < MIN_VOICED_RMS:
            return None

        # Trim silence frames so pauses do not dilute the speaker embedding
        voiced = samples[np.abs(samples) > 0.008]
        target = voiced if len(voiced) >= MIN_EMBEDDING_SAMPLES else samples

        stream = self._extractor.create_stream()
        stream.accept_waveform(SAMPLE_RATE, target.tolist())
        stream.input_finished()
        if not self._extractor.is_ready(stream):
            return None
        emb = np.asarray(self._extractor.compute(stream), dtype=np.float32)
        norm = float(np.linalg.norm(emb))
        if norm <= 1e-8:
            return None
        return emb / norm

    def assign_speaker(
        self,
        *,
        start_ms: int,
        end_ms: int,
        update_centroids: bool = True,
    ) -> tuple[str, SpeakerProfile | None]:
        """Identify or register the speaker for [start_ms, end_ms] using neural embeddings."""
        samples = self._extract_window_samples(start_ms, end_ms)
        emb = self._compute_embedding(samples)
        if emb is None:
            # Short or silent slice: keep most recent speaker if one exists
            return (self._last_speaker_id or "Speaker 1"), None

        best_idx = -1
        best_sim = -1.0
        for idx, spk in enumerate(self._speakers):
            sim = float(np.dot(emb, spk.centroid))
            if sim > best_sim:
                best_sim = sim
                best_idx = idx

        now = utc_now_iso()
        if best_idx >= 0 and best_sim >= self.similarity_threshold:
            matched = self._speakers[best_idx]
            matched.last_seen = now
            if update_centroids:
                n = matched.sample_count
                updated = (matched.centroid * n + emb) / (n + 1)
                norm = float(np.linalg.norm(updated))
                if norm > 1e-8:
                    matched.centroid = updated / norm
                matched.sample_count = n + 1
            self._last_speaker_id = matched.speaker_id
            return matched.speaker_id, matched

        # Register a new distinct speaker
        next_num = len(self._speakers) + 1
        label = f"Speaker {next_num}"
        profile = SpeakerProfile(
            speaker_id=label,
            display_name=label,
            centroid=emb,
            sample_count=1,
            first_seen=now,
            last_seen=now,
        )
        self._speakers.append(profile)
        self._last_speaker_id = label
        return label, profile

    def list_speakers(self) -> list[dict[str, Any]]:
        return [
            {
                "speaker_id": s.speaker_id,
                "display_name": s.display_name,
                "sample_count": s.sample_count,
                "first_seen": s.first_seen,
                "last_seen": s.last_seen,
            }
            for s in self._speakers
        ]


def resolve_speaker_label(
    *,
    diarized_speaker_id: str | None = None,
    source_hint: str | None = None,
) -> str:
    """Return a deterministic generic speaker label without fabricating names."""
    if diarized_speaker_id and diarized_speaker_id.strip():
        return diarized_speaker_id.strip()
    return "Speaker 1"


def format_speaker_summary(segments: list[dict[str, Any]]) -> list[str]:
    seen: list[str] = []
    for seg in segments:
        spk = (seg.get("speaker_id") or "").strip()
        if spk and spk not in seen:
            seen.append(spk)
    return seen
