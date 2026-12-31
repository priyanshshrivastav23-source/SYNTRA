"""Evaluation harness for Syntra WER and speaker attribution accuracy."""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from typing import Any


def _tokenize(text: str) -> list[str]:
    cleaned = re.sub(r"[^\w\s\u0900-\u097F]", "", (text or "").lower())
    return [tok for tok in cleaned.split() if tok]


def compute_wer(reference_text: str, hypothesis_text: str) -> float:
    """Compute standard Levenshtein Word Error Rate."""
    ref = _tokenize(reference_text)
    hyp = _tokenize(hypothesis_text)
    if not ref:
        return 0.0 if not hyp else 1.0

    dp = list(range(len(hyp) + 1))
    for i, r_word in enumerate(ref, start=1):
        prev = dp[0]
        dp[0] = i
        for j, h_word in enumerate(hyp, start=1):
            cur = dp[j]
            if r_word == h_word:
                dp[j] = prev
            else:
                dp[j] = 1 + min(prev, dp[j], dp[j - 1])
            prev = cur
    return round(dp[-1] / len(ref), 4)


def compute_speaker_attribution_accuracy(
    reference_turns: list[dict[str, Any]],
    hypothesis_turns: list[dict[str, Any]],
) -> float:
    """Compare speaker attribution across aligned turns (order-aligned)."""
    total = min(len(reference_turns), len(hypothesis_turns))
    if total == 0:
        return 0.0
    matched = sum(
        1
        for r, h in zip(reference_turns[:total], hypothesis_turns[:total])
        if (r.get("speaker_id") or "").strip() == (h.get("speaker_id") or "").strip()
    )
    return round(matched / total, 4)


def evaluate_manifest(items: list[dict[str, Any]]) -> dict[str, Any]:
    results: list[dict[str, Any]] = []
    for item in items:
        ref_turns = item.get("reference") or []
        hyp_turns = item.get("hypothesis") or []
        ref_text = " ".join(t.get("text", "") for t in ref_turns)
        hyp_text = " ".join(t.get("text", "") for t in hyp_turns)
        results.append({
            "id": item.get("id", "unnamed"),
            "wer": compute_wer(ref_text, hyp_text),
            "speaker_accuracy": compute_speaker_attribution_accuracy(ref_turns, hyp_turns),
            "turn_count": len(ref_turns),
        })
    avg_wer = round(sum(r["wer"] for r in results) / len(results), 4) if results else 0.0
    avg_spk = round(sum(r["speaker_accuracy"] for r in results) / len(results), 4) if results else 0.0
    return {"cases": results, "average_wer": avg_wer, "average_speaker_accuracy": avg_spk}


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Syntra WER and speaker attribution.")
    parser.add_argument("--manifest", type=str, default=None, help="Path to JSON evaluation manifest.")
    args = parser.parse_args()

    if args.manifest:
        items = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
    else:
        items = [
            {
                "id": "baseline_en_hi_hinglish",
                "reference": [
                    {"speaker_id": "Speaker 1", "text": "Hello everyone let us start today's standup"},
                    {"speaker_id": "Speaker 2", "text": "Haan backend API integration complete hai"},
                ],
                "hypothesis": [
                    {"speaker_id": "Speaker 1", "text": "Hello everyone let us start today's standup"},
                    {"speaker_id": "Speaker 2", "text": "Haan backend API integration complete hai"},
                ],
            }
        ]

    summary = evaluate_manifest(items)
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
