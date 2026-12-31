"""Speaker-to-Participant Identity Mapping Service.

Maps diarized generic labels (Speaker 1, Speaker 2, ...) to actual Google Meet
participant display names strictly from verified evidence:
1. Active-speaker timeline intervals (`speech_on` / `speech_off` from Recall.ai,
   Meeting BaaS, or Chrome Extension DOM active-speaker observer).
2. Deterministic 2-party rule when Google Meet `meeting_participants` has
   exactly one remote participant besides the local signed-in user.

Never guesses participant names from voice embeddings alone or when multiple
unattributed speakers overlap.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any

from pymongo.database import Database

from transcript_repository import list_transcript_segments, rename_meeting_speaker


class GmeetChannelBinder:
    """Python adaptation of Vexa's `GmeetChannelBinder` (`modules/gmeet-capture/src/naming.ts`, Apache-2.0).

    Correlates per-channel audio energy with Google Meet tile speaking glow:
      channel C <-> tile X  when C is LOUD while X GLOWS.
    Enforces 1:1 channel-to-tile exclusivity, sticky self-name exclusion, and
    returns None (UNKNOWN) below `min_score`.
    """

    def __init__(
        self,
        *,
        tau_ms: float = 2500.0,
        loud_threshold: float = 0.02,
        min_score: float = 2.5,
        self_name: str | None = None,
    ) -> None:
        self.tau_ms = tau_ms
        self.loud_threshold = loud_threshold
        self.min_score = min_score
        self.self_name: str | None = None
        self.glowing: set[str] = set()
        self.agree: dict[int, dict[str, tuple[float, int]]] = {}
        if self_name:
            self.set_self_name(self_name)

    def set_self_name(self, name: str | None) -> None:
        self.self_name = name
        if not name:
            return
        self.glowing.discard(name)
        for m in self.agree.values():
            m.pop(name, None)

    def record_glow(self, name: str, is_end: bool, ts_ms: int) -> None:
        if name == self.self_name:
            return
        if is_end:
            self.glowing.discard(name)
        else:
            self.glowing.add(name)

    def _cur(self, channel: int, name: str, ts_ms: int) -> float:
        entry = self.agree.get(channel, {}).get(name)
        if not entry:
            return 0.0
        score, prev_ts = entry
        return score * math.exp(-(ts_ms - prev_ts) / self.tau_ms)

    def name_for_channel(self, channel: int, ts_ms: int, energy: float) -> str | None:
        if energy > self.loud_threshold and self.glowing:
            m = self.agree.setdefault(channel, {})
            for x in self.glowing:
                decayed = self._cur(channel, x, ts_ms)
                m[x] = (decayed + 1.0, ts_ms)

        m = self.agree.get(channel)
        if not m:
            return None
        best: str | None = None
        best_score = 0.0
        for name in m:
            if name == self.self_name:
                continue
            s = self._cur(channel, name, ts_ms)
            if s > best_score:
                best_score = s
                best = name

        if best is None or best_score < self.min_score:
            return None
        for other in self.agree:
            if other != channel and self._cur(other, best, ts_ms) > best_score:
                return None
        return best


def _parse_iso(ts: str | None) -> datetime | None:
    if not ts or not isinstance(ts, str):
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def build_speech_timeline_intervals(
    events: list[dict[str, Any]],
    *,
    session_start_iso: str | None,
) -> list[dict[str, Any]]:
    """Build `[start_ms, end_ms, participant_id, participant_name]` intervals from `speech_on`/`speech_off`."""
    base_dt = _parse_iso(session_start_iso)
    if base_dt is None:
        return []

    speech_events = [
        (ev, _parse_iso(ev.get("timestamp")))
        for ev in events
        if ev.get("event_type") in ("speech_on", "speech_off")
    ]
    speech_events = [(ev, dt) for ev, dt in speech_events if dt is not None]
    speech_events.sort(key=lambda pair: pair[1])

    open_by_name: dict[str, tuple[int, dict[str, Any]]] = {}
    intervals: list[dict[str, Any]] = []

    for ev, dt in speech_events:
        rel_ms = max(0, int((dt - base_dt).total_seconds() * 1000))
        pname = (ev.get("participant_name") or ev.get("participant_id") or "").strip()
        if not pname:
            continue
        if ev.get("event_type") == "speech_on":
            if pname not in open_by_name:
                open_by_name[pname] = (rel_ms, ev)
        elif ev.get("event_type") == "speech_off":
            started = open_by_name.pop(pname, None)
            if started is not None:
                s_ms, s_ev = started
                intervals.append({
                    "start_ms": s_ms,
                    "end_ms": max(s_ms, rel_ms),
                    "participant_id": s_ev.get("participant_id") or pname,
                    "participant_name": pname,
                    "source": s_ev.get("source") or "active_speaker_timeline",
                })

    # Close any trailing unclosed speech_on with a conservative 4s window (never extend indefinitely)
    for pname, (s_ms, s_ev) in open_by_name.items():
        intervals.append({
            "start_ms": s_ms,
            "end_ms": s_ms + 4000,
            "participant_id": s_ev.get("participant_id") or pname,
            "participant_name": pname,
            "source": s_ev.get("source") or "active_speaker_timeline",
        })

    return intervals


def auto_map_speakers_to_participants(
    db: Database,
    *,
    meeting_id: str,
    organization_id: str,
    local_user_id: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Map generic `Speaker K` labels to actual Meet display names when evidence is unambiguous."""
    sess = db.transcription_sessions.find_one(
        {"organization_id": organization_id, "meeting_id": meeting_id},
        {"_id": 0},
        sort=[("started_at", -1)],
    )
    segments = list_transcript_segments(db, meeting_id=meeting_id, organization_id=organization_id)
    if not segments:
        return {}

    events = list(
        db.participant_activity_events.find(
            {"organization_id": organization_id, "meeting_id": meeting_id},
            {"_id": 0},
        )
    )
    timeline = build_speech_timeline_intervals(
        events,
        session_start_iso=(sess or {}).get("started_at"),
    )

    # Collect generic speaker IDs (exclude already-attributed local "(You)" channel)
    speaker_segs: dict[str, list[dict[str, Any]]] = {}
    for seg in segments:
        spk = (seg.get("speaker_id") or "").strip()
        if not spk or spk.endswith("(You)"):
            continue
        speaker_segs.setdefault(spk, []).append(seg)

    mappings: dict[str, dict[str, Any]] = {}

    # 1. Active-speaker timeline voting per Speaker K
    if timeline:
        for spk, segs in speaker_segs.items():
            overlap_by_name: dict[str, int] = {}
            for seg in segs:
                s0 = int(seg.get("start_ms") or 0)
                s1 = max(s0 + 500, int(seg.get("end_ms") or s0))
                for iv in timeline:
                    ov = min(s1, iv["end_ms"]) - max(s0, iv["start_ms"])
                    if ov > 0:
                        overlap_by_name[iv["participant_name"]] = overlap_by_name.get(iv["participant_name"], 0) + ov

            if overlap_by_name:
                ranked = sorted(overlap_by_name.items(), key=lambda kv: kv[1], reverse=True)
                best_name, best_ms = ranked[0]
                second_ms = ranked[1][1] if len(ranked) > 1 else 0
                # Require unambiguous dominance (>= 2x any runner-up)
                if best_ms > 0 and (second_ms == 0 or best_ms >= second_ms * 2):
                    rename_meeting_speaker(
                        db,
                        meeting_id=meeting_id,
                        organization_id=organization_id,
                        speaker_id=spk,
                        display_name=best_name,
                    )
                    mappings[spk] = {
                        "speaker_id": spk,
                        "display_name": best_name,
                        "confidence": "verified_timeline",
                    }

    # 2. Deterministic 2-party fallback: 1 diarized remote speaker + 1 remote Meet participant
    if len(speaker_segs) == 1:
        only_spk = next(iter(speaker_segs))
        if only_spk not in mappings:
            meet_parts = list(
                db.meeting_participants.find(
                    {"organization_id": organization_id, "meeting_id": meeting_id},
                    {"_id": 0},
                )
            )
            remote_parts = [
                p for p in meet_parts
                if p.get("matched_user_id") != local_user_id and (p.get("display_name") or p.get("name"))
            ]
            if len(remote_parts) == 1:
                remote_name = (remote_parts[0].get("display_name") or remote_parts[0].get("name")).strip()
                rename_meeting_speaker(
                    db,
                    meeting_id=meeting_id,
                    organization_id=organization_id,
                    speaker_id=only_spk,
                    display_name=remote_name,
                )
                mappings[only_spk] = {
                    "speaker_id": only_spk,
                    "display_name": remote_name,
                    "confidence": "verified_two_party",
                }

    return mappings
