"""Unit tests for Recall.ai Svix verification, participant-based diarization, screenshare events, and artifact sync."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import sys
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, r"C:\Users\HP\.gemini\antigravity\brain\6db73cff-19c5-4047-ac67-e984beef1a94\scratch")

os.environ.setdefault("SESSION_SECRET", "test-session-secret-recall")
os.environ.setdefault("OAUTH_CLIENT_ID", "test-client-id")
os.environ.setdefault("OAUTH_CLIENT_SECRET", "test-client-secret")

import main as app_main  # noqa: E402
from meeting_bot_service import RecallBotProvider  # noqa: E402
from participant_analytics_service import build_meeting_participant_analytics  # noqa: E402
from recall_integration_service import (  # noqa: E402
    sync_recall_bot_artifacts,
    verify_recall_webhook_signature,
)
from verify_phase2_rbac import FakeCollection, FakeDB  # noqa: E402


def _make_svix_headers(raw_body: bytes, secret: str) -> dict[str, str]:
    msg_id = "msg_test_123"
    ts = str(int(time.time()))
    key = base64.b64decode(secret[6:])
    signed = f"{msg_id}.{ts}.".encode("utf-8") + raw_body
    sig = base64.b64encode(hmac.new(key, signed, hashlib.sha256).digest()).decode("utf-8")
    return {
        "svix-id": msg_id,
        "svix-timestamp": ts,
        "svix-signature": f"v1,{sig}",
    }


class RecallIntegrationTests(unittest.TestCase):
    def _make_db(self) -> FakeDB:
        db = FakeDB()
        db.participant_identity_mappings = FakeCollection()
        return db

    def test_svix_webhook_signature_and_transcript_and_screenshare(self) -> None:
        db = self._make_db()
        db.transcription_sessions.insert_one({
            "session_id": "sess_rec_1",
            "meeting_id": "mtg_rec_1",
            "organization_id": "org_1",
            "started_at": "2026-12-30T10:00:00Z",
        })

        raw_secret = base64.b64encode(b"supersecretkey32byteslongenough!").decode("utf-8")
        whsec = f"whsec_{raw_secret}"

        transcript_payload = json.dumps({
            "event": "transcript.data",
            "data": {
                "meeting_id": "mtg_rec_1",
                "organization_id": "org_1",
                "data": {
                    "participant": {"id": 101, "name": "Rahul Sharma", "is_host": False, "platform": "desktop"},
                    "words": [
                        {"text": "Backend", "start_timestamp": {"relative": 1.0}, "end_timestamp": {"relative": 1.5}},
                        {"text": "ready.", "start_timestamp": {"relative": 1.6}, "end_timestamp": {"relative": 2.0}},
                    ],
                },
            },
        }).encode("utf-8")

        screenshare_payload = json.dumps({
            "event": "participant_events.screenshare_on",
            "data": {
                "meeting_id": "mtg_rec_1",
                "organization_id": "org_1",
                "timestamp": {"absolute": "2026-12-30T10:01:00Z"},
                "participant": {"id": 101, "name": "Rahul Sharma"},
            },
        }).encode("utf-8")

        # Negative signature check
        self.assertFalse(verify_recall_webhook_signature(transcript_payload, {"svix-id": "x"}, whsec))

        with (
            patch("db.get_db", return_value=db),
            patch("routes_participant_analytics.get_db", return_value=db),
            patch("routes_participant_analytics.ensure_indexes", return_value=None),
            patch.dict(os.environ, {"RECALL_WEBHOOK_SECRET": whsec}, clear=False),
        ):
            client = TestClient(app_main.app)

            r_bad = client.post("/webhooks/recall", content=transcript_payload, headers={"svix-id": "bad"})
            self.assertEqual(r_bad.status_code, 403)

            r_tr = client.post("/webhooks/recall", content=transcript_payload, headers=_make_svix_headers(transcript_payload, whsec))
            self.assertEqual(r_tr.status_code, 200, r_tr.text)

            r_ss = client.post("/webhooks/recall", content=screenshare_payload, headers=_make_svix_headers(screenshare_payload, whsec))
            self.assertEqual(r_ss.status_code, 200, r_ss.text)

        self.assertEqual(len(db.transcript_segments.docs), 1)
        seg = db.transcript_segments.docs[0]
        self.assertEqual(seg["speaker_id"], "recall_101")
        self.assertEqual(seg["speaker_display_name"], "Rahul Sharma")
        self.assertTrue(seg["identity_verified"])
        self.assertEqual(len(db.participant_identity_mappings.docs), 1)
        self.assertEqual(db.participant_activity_events.docs[0]["event_type"], "screen_share_on")

        analytics = build_meeting_participant_analytics(
            db,
            meeting_id="mtg_rec_1",
            organization_id="org_1",
            meeting_start="2026-12-30T10:00:00Z",
            meeting_end="2026-12-30T10:05:00Z",
        )
        self.assertEqual(analytics["speaking_analytics"][0]["speaker_id"], "Rahul Sharma")
        self.assertEqual(analytics["local_observations"][0]["screen_share"]["on_duration_seconds"], 240)

    def test_recall_bot_create_and_artifact_sync(self) -> None:
        db = self._make_db()
        prov = RecallBotProvider(api_key="rec_test_key", region="us-west-2", webhook_url="https://syntra.example/webhooks/recall")

        def _fake_post(url, headers=None, json=None, timeout=None):
            self.assertTrue(json["recording_config"]["transcript"]["diarization"]["use_separate_streams_when_available"])
            return SimpleNamespace(ok=True, status_code=201, content=b'{"id":"bot_r_1"}', json=lambda: {"id": "bot_r_1"})

        def _fake_get(url, headers=None, timeout=None):
            if "/api/v1/bot/bot_r_1/" in url:
                return SimpleNamespace(
                    ok=True,
                    status_code=200,
                    content=b"{}",
                    json=lambda: {
                        "id": "bot_r_1",
                        "media_shortcuts": {
                            "participant_events": {
                                "data": {
                                    "participants_download_url": "https://dl.recall/participants.json",
                                    "participant_events_download_url": "https://dl.recall/events.json",
                                }
                            },
                            "transcript": {"data": {"download_url": "https://dl.recall/transcript.json"}},
                        },
                    },
                )
            if url == "https://dl.recall/participants.json":
                return SimpleNamespace(raise_for_status=lambda: None, json=lambda: [{"id": 202, "name": "Amit Verma", "is_host": True}])
            if url == "https://dl.recall/events.json":
                return SimpleNamespace(raise_for_status=lambda: None, json=lambda: [
                    {"action": "webcam_on", "participant": {"id": 202, "name": "Amit Verma"}, "timestamp": {"absolute": "2026-12-30T10:00:05Z"}},
                ])
            if url == "https://dl.recall/transcript.json":
                return SimpleNamespace(raise_for_status=lambda: None, json=lambda: [
                    {"participant": {"id": 202, "name": "Amit Verma"}, "words": [{"text": "All good", "start_timestamp": 5.0, "end_timestamp": 6.0}]},
                ])
            raise AssertionError(f"Unexpected URL: {url}")

        with patch("requests.post", side_effect=_fake_post), patch("requests.get", side_effect=_fake_get):
            created = prov.join_meeting(meeting_url="https://meet.google.com/abc-defg-hij")
            self.assertEqual(created["bot_id"], "bot_r_1")
            synced = sync_recall_bot_artifacts(db, meeting_id="mtg_art_1", organization_id="org_1", bot_id="bot_r_1", provider=prov)
            self.assertEqual(synced["participants_synced"], 1)
            self.assertEqual(synced["events_synced"], 1)
            self.assertEqual(synced["segments_synced"], 1)


if __name__ == "__main__":
    unittest.main()
