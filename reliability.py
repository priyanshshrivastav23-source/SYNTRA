"""Shared reliability helpers: 429/5xx exponential backoff, citation validation, structured logging."""

from __future__ import annotations

import json
import logging
import random
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")

RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}


class _JsonLogFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%SZ"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, ensure_ascii=False)


def configure_structured_logging(level: int = logging.INFO) -> None:
    root = logging.getLogger("syntra")
    if getattr(root, "_syntra_json_configured", False):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(_JsonLogFormatter())
    root.handlers = [handler]
    root.setLevel(level)
    root.propagate = False
    root._syntra_json_configured = True  # type: ignore[attr-defined]


def _extract_status_code(exc: Exception) -> int | None:
    for attr in ("status_code", "code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    resp = getattr(exc, "resp", None) or getattr(exc, "response", None)
    if resp is not None:
        st = getattr(resp, "status", None) or getattr(resp, "status_code", None)
        if isinstance(st, int):
            return st
    msg = str(exc)
    for code in RETRYABLE_STATUS_CODES:
        if f" {code}" in msg or f"({code})" in msg or f"HTTP {code}" in msg:
            return code
    return None


def call_with_backoff(
    fn: Callable[[], T],
    *,
    max_attempts: int = 3,
    base_delay_sec: float = 0.5,
) -> T:
    """Retry transient 429/5xx/timeout errors with exponential backoff + jitter."""
    last_exc: Exception | None = None
    for attempt in range(1, max(1, max_attempts) + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            code = _extract_status_code(exc)
            is_timeout = isinstance(exc, TimeoutError) or "timeout" in str(exc).lower()
            if attempt >= max_attempts or (code not in RETRYABLE_STATUS_CODES and not is_timeout):
                raise
            delay = base_delay_sec * (2 ** (attempt - 1)) + random.uniform(0.0, 0.2)
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


def validate_action_item_citations(
    items: list[dict[str, Any]],
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Verify action item segment citations against persisted transcript_segments."""
    seg_by_id = {
        str(s.get("segment_id")): s
        for s in segments
        if s.get("segment_id")
    }
    validated: list[dict[str, Any]] = []
    for item in items:
        out = dict(item)
        sid = str(out.get("transcript_segment_id") or "").strip()
        if sid and sid in seg_by_id:
            out["transcript_segment_id"] = sid
            out["citation_verified"] = True
            if not out.get("timestamp_label"):
                out["timestamp_label"] = seg_by_id[sid].get("start_time") or ""
        else:
            out["transcript_segment_id"] = None
            out["citation_verified"] = False
        validated.append(out)
    return validated


def validate_summary_citations(
    summary: dict[str, Any],
    segments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Filter any summary `cited_segment_ids` to only IDs present in `segments`."""
    valid_ids = {str(s.get("segment_id")) for s in segments if s.get("segment_id")}
    out = dict(summary)
    raw_cites = out.get("cited_segment_ids")
    if isinstance(raw_cites, list):
        out["cited_segment_ids"] = [str(cid) for cid in raw_cites if str(cid) in valid_ids]
    return out
