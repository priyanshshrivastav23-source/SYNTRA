"""AI Meeting Summary generation from persisted meeting transcripts using Gemini."""

from __future__ import annotations

import json
import os
from typing import Any

from google import genai
from google.genai import types

from reliability import call_with_backoff, validate_summary_citations

SUMMARY_MODEL = os.getenv("GEMINI_SUMMARY_MODEL", "gemini-3.5-flash-lite").strip()
FALLBACK_SUMMARY_MODELS = [SUMMARY_MODEL, "gemini-3.5-flash", "gemini-flash-latest"]
MAX_CHARS_SINGLE_PASS = 22_000


def _chunk_transcript_lines(lines: list[str], max_chars: int = MAX_CHARS_SINGLE_PASS) -> list[str]:
    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for line in lines:
        line_len = len(line) + 1
        if current and current_len + line_len > max_chars:
            chunks.append("\n".join(current))
            # Keep 2 lines of overlap for context continuity
            overlap = current[-2:] if len(current) >= 2 else current[:]
            current = list(overlap)
            current_len = sum(len(x) + 1 for x in current)
        current.append(line)
        current_len += line_len
    if current:
        chunks.append("\n".join(current))
    return chunks


def _call_gemini_json(client: genai.Client, prompt: str) -> tuple[dict[str, Any], str]:
    last_exc: Exception | None = None
    for model_name in dict.fromkeys(FALLBACK_SUMMARY_MODELS):
        try:
            def _invoke() -> Any:
                return client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        temperature=0.2,
                    ),
                )

            resp = call_with_backoff(_invoke, max_attempts=3)
            return json.loads(resp.text or "{}"), model_name
        except Exception as exc:
            last_exc = exc
            continue
    assert last_exc is not None
    raise last_exc


def generate_meeting_summary_from_transcript(
    *,
    meeting_title: str,
    meeting_date: str,
    duration_formatted: str,
    participants: list[str],
    segments: list[dict[str, Any]],
) -> dict[str, Any]:
    """Generate structured summary strictly grounded in transcript segments.

    Uses context-preserving chunking + final synthesis for long meetings.
    """
    if not segments:
        return {
            "overview": {
                "title": meeting_title,
                "date": meeting_date,
                "duration": duration_formatted,
                "participants": participants,
                "purpose": "No transcript segments were recorded for this meeting.",
            },
            "executive_summary": "No speech transcript was captured during this session.",
            "discussion_summary": "No speech transcript was captured during this session.",
            "key_topics": [],
            "decisions": [],
            "important_points": [],
            "ai_provider": "google-gemini",
            "model": "none",
        }

    api_key = (os.getenv("GEMINI_API_KEY") or "").strip()
    if not api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured.")

    lines = [
        f"[{s.get('start_time', '00:00:00')}] {s.get('speaker_id', 'Speaker 1')}: {s.get('text', '')}"
        for s in segments
    ]
    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})
    chunks = _chunk_transcript_lines(lines)

    if len(chunks) == 1:
        transcript_input = chunks[0]
    else:
        # Map-reduce synthesis for long meetings so context is preserved without truncation
        partial_notes: list[str] = []
        for idx, chunk in enumerate(chunks, start=1):
            chunk_prompt = (
                "Extract key discussion points, speaker commitments, decisions, and observations "
                f"from part {idx}/{len(chunks)} of this meeting transcript. Do not fabricate anything.\n\n"
                f"{chunk}\n\n"
                'Return JSON: {"notes": "concise factual notes preserving speaker labels and timestamps"}'
            )
            chunk_res, _ = _call_gemini_json(client, chunk_prompt)
            partial_notes.append(f"Part {idx}: {chunk_res.get('notes', '')}")
        transcript_input = "\n\n".join(partial_notes)

    prompt = (
        "You are Syntra's Meeting Intelligence engine. Summarize ONLY what is explicitly stated in the transcript below.\n"
        "Strict rules:\n"
        "- Do NOT fabricate topics, decisions, participants, or facts not present in the transcript.\n"
        "- Preserve speaker labels (e.g., Speaker 1, Speaker 2) where helpful.\n"
        "- If no explicit decisions were agreed upon, return an empty list for `decisions`.\n"
        "- If the transcript is in Hindi, Hinglish, or multilingual, write a clear English summary while preserving key terms.\n\n"
        f"Meeting Title: {meeting_title}\n"
        f"Date: {meeting_date}\n"
        f"Duration: {duration_formatted}\n"
        f"Identified Speakers: {', '.join(participants) if participants else 'Not available'}\n\n"
        f"Transcript:\n{transcript_input}\n\n"
        "Return strict JSON matching this schema:\n"
        "{\n"
        '  "purpose": "1-2 sentence main purpose of the meeting based only on transcript",\n'
        '  "executive_summary": "Concise executive summary covering the full meeting",\n'
        '  "key_topics": ["topic 1", "topic 2"],\n'
        '  "decisions": ["explicitly agreed decision 1"],\n'
        '  "important_points": ["important observation, blocker, or concern"]\n'
        "}"
    )

    parsed, used_model = _call_gemini_json(client, prompt)
    exec_sum = parsed.get("executive_summary") or parsed.get("discussion_summary") or ""
    return validate_summary_citations({
        "overview": {
            "title": meeting_title,
            "date": meeting_date,
            "duration": duration_formatted,
            "participants": participants,
            "purpose": parsed.get("purpose") or "Summary generated from recorded meeting transcript.",
        },
        "executive_summary": exec_sum,
        "discussion_summary": exec_sum,
        "key_topics": list(parsed.get("key_topics") or []),
        "decisions": list(parsed.get("decisions") or []),
        "important_points": list(parsed.get("important_points") or []),
        "cited_segment_ids": list(parsed.get("cited_segment_ids") or []),
        "ai_provider": "google-gemini",
        "model": used_model,
    }, segments)
