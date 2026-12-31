"""AI Action Item extraction from persisted meeting transcripts using Gemini."""

from __future__ import annotations

import json
import os
from typing import Any

from google import genai
from google.genai import types

from reliability import call_with_backoff, validate_action_item_citations

ACTION_MODEL = os.getenv("GEMINI_SUMMARY_MODEL", "gemini-3.5-flash-lite").strip()
FALLBACK_ACTION_MODELS = [ACTION_MODEL, "gemini-3.5-flash", "gemini-flash-latest"]


def extract_action_items_from_transcript(
    *,
    meeting_title: str,
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Extract only explicit action items from transcript; never invent owners or deadlines."""
    if not segments:
        return []

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    transcript_lines = "\n".join(
        f"(id={s.get('segment_id')}, ts={s.get('start_time', '00:00:00')}) "
        f"{s.get('speaker_id', 'Speaker 1')}: {s.get('text', '')}"
        for s in segments
    )

    prompt = (
        "Extract explicit action items / tasks from this meeting transcript.\n"
        "Strict rules:\n"
        "- Only include tasks explicitly discussed or committed to in the transcript.\n"
        '- If no owner is explicitly named, set "assigned_to" to "Unassigned". Never guess an owner.\n'
        '- If no deadline is explicitly mentioned, set "deadline" to "Not specified".\n'
        '- Set "priority" to "High", "Medium", or "Low" based on urgency in discussion.\n'
        "- Link each item to the matching `transcript_segment_id` and `timestamp_label`.\n\n"
        f"Meeting Title: {meeting_title}\n"
        f"Transcript:\n{transcript_lines}\n\n"
        "Return strict JSON:\n"
        '{\n  "action_items": [\n    {\n'
        '      "description": "Task description",\n'
        '      "assigned_to": "Unassigned",\n'
        '      "deadline": "Not specified",\n'
        '      "priority": "Medium",\n'
        '      "transcript_segment_id": "seg_...",\n'
        '      "timestamp_label": "00:00:05"\n'
        "    }\n  ]\n}"
    )

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    last_exc: Exception | None = None
    for model_name in dict.fromkeys(FALLBACK_ACTION_MODELS):
        try:
            def _invoke() -> Any:
                return client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.1,
                    ),
                )

            resp = call_with_backoff(_invoke, max_attempts=3)
            parsed = json.loads(resp.text or "{}")
            return validate_action_item_citations(list(parsed.get("action_items") or []), segments)
        except Exception as exc:
            last_exc = exc
            continue
    assert last_exc is not None
    raise last_exc
