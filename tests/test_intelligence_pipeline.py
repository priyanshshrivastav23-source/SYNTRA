"""Automated verification for mic/cam event resolution, Meeting BaaS webhook, device detection, and speaker name mapping."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, r"C:\Users\HP\.gemini\antigravity\brain\6db73cff-19c5-4047-ac67-e984beef1a94\scratch")

os.environ.setdefault("SESSION_SECRET", "test-session-secret-intel")
os.environ.setdefault("OAUTH_CLIENT_ID", "test-client-id")
os.environ.setdefault("OAUTH_CLIENT_SECRET", "test-client-secret")

import main as app_main  # noqa: E402
from participant_activity_service import resolve_canonical_meeting_id  # noqa: E402
from participant_analytics_service import build_meeting_participant_analytics  # noqa: E402
from participant_device_service import classify_participant_device  # noqa: E402
from speaker_identity_service import auto_map_speakers_to_participants  # noqa: E402
from verify_phase2_rbac import FakeDB  # noqa: E402


class IntelligencePipelineTests(unittest.TestCase):
    def test_extension_meet_code_resolves_to_canonical_meeting_id(self) -> None:
        db = FakeDB()
        db.users.insert_one({
            "user_id": "emp_1",
            "google_email": "priyansh@org.com",
            "name": "Priyansh Shrivastav",
            "organization_id": "org_1",
            "role": "employee",
            "status": "active",
        })
        db.transcription_sessions.insert_one({
            "session_id": "tr_1",
            "meeting_id": "cal_evt_999",
            "meeting_code": "abc-defg-hij",
            "meeting_link": "https://meet.google.com/abc-defg-hij",
            "organization_id": "org_1",
            "initiated_by": "emp_1",
            "started_at": "2026-12-30T10:00:00Z",
            "status": "recording",
        })

        resolved = resolve_canonical_meeting_id(db, organization_id="org_1", meeting_key="abc-defg-hij")
        self.assertEqual(resolved, "cal_evt_999")

        with (
            patch("db.get_db", return_value=db),
            patch("rbac.get_db", return_value=db),
            patch("routes_participant_analytics.get_db", return_value=db),
            patch("routes_participant_analytics.ensure_indexes", return_value=None),
            patch("rbac.get_session_identity", return_value={"google_email": "priyansh@org.com"}),
        ):
            client = TestClient(app_main.app)
            resp = client.post(
                "/meetings/abc-defg-hij/analytics/events",
                json={
                    "event_type": "mic_on",
                    "timestamp": "2026-12-30T10:01:00Z",
                    "source": "chrome_extension_dom",
                    "client_hints": {"platform": "Windows", "mobile": False},
                    "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
                },
            )
            self.assertEqual(resp.status_code, 201, resp.text)
            body = resp.json()
            self.assertEqual(body["meeting_id"], "cal_evt_999")
            self.assertEqual(body["device_category"], "Laptop/Desktop")
            self.assertEqual(body["device_confidence"], "high")
            self.assertEqual(db.participant_activity_events.docs[0]["meeting_id"], "cal_evt_999")

    def test_meeting_baas_webhook_idempotent_mic_cam_and_speech(self) -> None:
        db = FakeDB()
        db.transcription_sessions.insert_one({
            "session_id": "tr_2",
            "meeting_id": "cal_evt_200",
            "meeting_code": "xyz-abcd-efg",
            "organization_id": "org_1",
            "started_at": "2026-12-30T11:00:00Z",
        })

        with (
            patch("db.get_db", return_value=db),
            patch("routes_participant_analytics.get_db", return_value=db),
            patch("routes_participant_analytics.ensure_indexes", return_value=None),
            patch.dict(os.environ, {"MEETING_BAAS_WEBHOOK_SECRET": "baas-secret"}, clear=False),
        ):
            client = TestClient(app_main.app)
            payload = {
                "event": "bot.participant_updated",
                "data": {
                    "meeting_id": "xyz-abcd-efg",
                    "organization_id": "org_1",
                    "timestamp": "2026-12-30T11:02:00Z",
                    "participant": {
                        "id": "baas_p_rahul",
                        "name": "Rahul Sharma",
                        "mic_enabled": True,
                        "camera_enabled": False,
                    },
                },
            }
            r1 = client.post("/webhooks/meeting-baas", json=payload, headers={"x-meeting-baas-secret": "baas-secret"})
            r2 = client.post("/webhooks/meeting-baas", json=payload, headers={"x-meeting-baas-secret": "baas-secret"})
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(len(r1.json()["event_ids"]), 2)
            # Idempotent deduplication in DB -> still only 2 events
            self.assertEqual(len(db.participant_activity_events.docs), 2)

    def test_device_classification_confidence_and_aspect_ratio_guard(self) -> None:
        # 1. Mobile Client Hints -> Mobile Phone (high)
        mob = classify_participant_device(
            user_type="signedin",
            client_hints={"platform": "Android", "mobile": True},
            user_agent="Mozilla/5.0 (Linux; Android 14; Mobile)",
        )
        self.assertEqual(mob["device_category"], "Mobile Phone")
        self.assertEqual(mob["confidence_level"], "high")

        # 2. Aspect ratio alone without UA/Client Hints -> Unknown (never definitive)
        ar_only = classify_participant_device(
            user_type="signedin",
            video_track_settings={"width": 720, "height": 1280, "aspectRatio": 0.5625},
        )
        self.assertEqual(ar_only["device_category"], "Unknown")
        self.assertEqual(ar_only["confidence_level"], "unavailable")

        # 3. Phone user -> Telephone Dial-in (high)
        phone = classify_participant_device(user_type="phone")
        self.assertEqual(phone["device_category"], "Telephone Dial-in")
        self.assertEqual(phone["confidence_level"], "high")

    def test_three_party_speaker_name_mapping_and_speaking_analytics(self) -> None:
        db = FakeDB()
        meeting_id = "cal_evt_3way"
        org_id = "org_1"
        db.transcription_sessions.insert_one({
            "session_id": "tr_3",
            "meeting_id": meeting_id,
            "organization_id": org_id,
            "initiated_by": "u_priyansh",
            "started_at": "2026-12-30T10:00:00Z",
            "status": "completed",
        })
        db.transcript_segments.insert_many([
            {
                "segment_id": "seg_p",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "speaker_id": "Priyansh Shrivastav (You)",
                "start_ms": 0,
                "end_ms": 5000,
                "text": "Let us discuss the meeting analytics.",
                "is_final": True,
            },
            {
                "segment_id": "seg_r",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "speaker_id": "Speaker 1",
                "start_ms": 10000,
                "end_ms": 20000,
                "text": "I have completed the backend implementation.",
                "is_final": True,
            },
            {
                "segment_id": "seg_a",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "speaker_id": "Speaker 2",
                "start_ms": 30000,
                "end_ms": 40000,
                "text": "We need to improve participant detection.",
                "is_final": True,
            },
        ])
        db.participant_activity_events.insert_many([
            {
                "event_id": "e1",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "participant_id": "p_rahul",
                "participant_name": "Rahul Sharma",
                "event_type": "speech_on",
                "timestamp": "2026-12-30T10:00:10Z",
                "source": "chrome_extension_dom",
            },
            {
                "event_id": "e2",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "participant_id": "p_rahul",
                "participant_name": "Rahul Sharma",
                "event_type": "speech_off",
                "timestamp": "2026-12-30T10:00:20Z",
                "source": "chrome_extension_dom",
            },
            {
                "event_id": "e3",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "participant_id": "p_amit",
                "participant_name": "Amit Verma",
                "event_type": "speech_on",
                "timestamp": "2026-12-30T10:00:30Z",
                "source": "chrome_extension_dom",
            },
            {
                "event_id": "e4",
                "meeting_id": meeting_id,
                "organization_id": org_id,
                "participant_id": "p_amit",
                "participant_name": "Amit Verma",
                "event_type": "speech_off",
                "timestamp": "2026-12-30T10:00:40Z",
                "source": "chrome_extension_dom",
            },
        ])

        mappings = auto_map_speakers_to_participants(
            db,
            meeting_id=meeting_id,
            organization_id=org_id,
            local_user_id="u_priyansh",
        )
        self.assertEqual(mappings["Speaker 1"]["display_name"], "Rahul Sharma")
        self.assertEqual(mappings["Speaker 2"]["display_name"], "Amit Verma")

        analytics = build_meeting_participant_analytics(
            db,
            meeting_id=meeting_id,
            organization_id=org_id,
            meeting_start="2026-12-30T10:00:00Z",
            meeting_end="2026-12-30T10:01:00Z",
        )
        speaker_names = {s["speaker_id"] for s in analytics["speaking_analytics"]}
        self.assertEqual(
            speaker_names,
            {"Priyansh Shrivastav (You)", "Rahul Sharma", "Amit Verma"},
        )


if __name__ == "__main__":
    unittest.main()
