"""Unit tests for experimental screen-video aspect-ratio participant device detection."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, r"C:\Users\HP\.gemini\antigravity\brain\6db73cff-19c5-4047-ac67-e984beef1a94\scratch")

os.environ.setdefault("SESSION_SECRET", "test-session-secret-video-ar")
os.environ.setdefault("OAUTH_CLIENT_ID", "test-client-id")
os.environ.setdefault("OAUTH_CLIENT_SECRET", "test-client-secret")

import main as app_main  # noqa: E402
from participant_analytics_service import build_meeting_participant_analytics  # noqa: E402
from participant_device_service import (  # noqa: E402
    aggregate_video_aspect_ratio_classification,
    record_video_aspect_ratio_observation,
)
from verify_phase2_rbac import FakeCollection, FakeDB  # noqa: E402


class VideoDeviceAspectRatioTests(unittest.TestCase):
    def _make_db(self) -> FakeDB:
        db = FakeDB()
        db.participant_device_observations = FakeCollection()
        return db

    def test_multi_frame_wide_desktop_and_portrait_mobile(self) -> None:
        # < 3 frames -> Unknown
        few = aggregate_video_aspect_ratio_classification([
            {"video_content_aspect_ratio": 1.77, "source_aspect_ratio": 1.77},
            {"video_content_aspect_ratio": 1.77, "source_aspect_ratio": 1.77},
        ])
        self.assertEqual(few["device_type"], "Unknown")

        # >= 3 wide frames -> Laptop/Desktop (Estimated)
        desktop = aggregate_video_aspect_ratio_classification([
            {"tile_width": 640, "tile_height": 380, "tile_aspect_ratio": 1.68, "video_content_width": 640, "video_content_height": 360, "video_content_aspect_ratio": 1.77, "source_aspect_ratio": 1.77, "observed_at": "2026-12-31T10:00:00Z"},
            {"tile_width": 640, "tile_height": 380, "tile_aspect_ratio": 1.68, "video_content_width": 640, "video_content_height": 360, "video_content_aspect_ratio": 1.77, "source_aspect_ratio": 1.77, "observed_at": "2026-12-31T10:00:10Z"},
            {"tile_width": 640, "tile_height": 380, "tile_aspect_ratio": 1.68, "video_content_width": 640, "video_content_height": 360, "video_content_aspect_ratio": 1.77, "source_aspect_ratio": 1.77, "observed_at": "2026-12-31T10:00:20Z"},
        ])
        self.assertEqual(desktop["device_type"], "Laptop/Desktop")
        self.assertEqual(desktop["display_label"], "Laptop/Desktop (Estimated)")
        self.assertGreater(desktop["confidence"], 0.4)
        self.assertLessEqual(desktop["confidence"], 0.85)

        # >= 3 portrait frames -> Mobile (Estimated)
        mobile = aggregate_video_aspect_ratio_classification([
            {"video_content_aspect_ratio": 0.56, "source_aspect_ratio": 0.56},
            {"video_content_aspect_ratio": 0.56, "source_aspect_ratio": 0.56},
            {"video_content_aspect_ratio": 0.56, "source_aspect_ratio": 0.56},
        ])
        self.assertEqual(mobile["device_type"], "Mobile")
        self.assertEqual(mobile["display_label"], "Mobile (Estimated)")

        # Rotating / mixed orientation -> Unknown
        rotated = aggregate_video_aspect_ratio_classification([
            {"video_content_aspect_ratio": 0.56, "source_aspect_ratio": 0.56},
            {"video_content_aspect_ratio": 1.77, "source_aspect_ratio": 1.77},
            {"video_content_aspect_ratio": 0.56, "source_aspect_ratio": 0.56},
        ])
        self.assertEqual(rotated["device_type"], "Unknown")

    def test_endpoint_and_analytics_preserve_verified_device(self) -> None:
        db = self._make_db()
        db.users.insert_one({
            "user_id": "emp_1",
            "google_email": "emp1@org.com",
            "name": "Emp One",
            "organization_id": "org_1",
            "role": "employee",
            "status": "active",
        })
        db.transcription_sessions.insert_one({
            "session_id": "sess_v1",
            "meeting_id": "mtg_v1",
            "meeting_code": "vid-test-abc",
            "organization_id": "org_1",
            "initiated_by": "emp_1",
            "started_at": "2026-12-31T10:00:00Z",
        })

        with (
            patch("db.get_db", return_value=db),
            patch("rbac.get_db", return_value=db),
            patch("routes_participant_analytics.get_db", return_value=db),
            patch("routes_participant_analytics.ensure_indexes", return_value=None),
            patch("rbac.get_session_identity", return_value={"google_email": "emp1@org.com"}),
        ):
            client = TestClient(app_main.app)
            for i in range(3):
                r = client.post(
                    "/meetings/vid-test-abc/analytics/video-device-observation",
                    json={
                        "participant_id": "p_mobile",
                        "participant_name": "Mobile Guest",
                        "tile_width": 300,
                        "tile_height": 500,
                        "video_content_width": 280,
                        "video_content_height": 480,
                        "source_video_width": 720,
                        "source_video_height": 1280,
                    },
                )
                self.assertEqual(r.status_code, 201, r.text)

        analytics = build_meeting_participant_analytics(
            db,
            meeting_id="mtg_v1",
            organization_id="org_1",
            participants=[
                {
                    "participant_id": "p_mobile",
                    "name": "Mobile Guest",
                    "user_type": "signedin",
                    "identity_type": "SIGNED_IN_USER",
                    "sessions": [],
                }
            ],
        )
        p_row = analytics["participants"][0]
        # Verified device_category stays Unknown; experimental estimate is stored separately
        self.assertEqual(p_row["device_category"], "Unknown")
        self.assertEqual(p_row["experimental_device_estimation"]["display_label"], "Mobile (Estimated)")
        self.assertEqual(p_row["experimental_device_estimation"]["detection_method"], "screen_video_aspect_ratio")


if __name__ == "__main__":
    unittest.main()
