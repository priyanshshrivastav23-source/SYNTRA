"""CI-ready unittest/pytest suite for Syntra Phase 6 reliability, citations, health & retention."""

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

os.environ.setdefault("SESSION_SECRET", "test-session-secret-ci")
os.environ.setdefault("OAUTH_CLIENT_ID", "test-client-id")
os.environ.setdefault("OAUTH_CLIENT_SECRET", "test-client-secret")

import main as app_main  # noqa: E402
from meet_sync_service import compute_session_interval_union_seconds  # noqa: E402
from reliability import (  # noqa: E402
    call_with_backoff,
    validate_action_item_citations,
    validate_summary_citations,
)
from transcription_service import deduplicate_overlap  # noqa: E402


class _FakeDeleteResult:
    def __init__(self, count: int) -> None:
        self.deleted_count = count


class _FakeCol:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []

    def insert_one(self, doc: dict[str, Any]) -> None:
        self.docs.append(dict(doc))

    def find_one(self, query: dict[str, Any] | None = None, projection: Any = None, sort: Any = None):
        for d in self.docs:
            if all(d.get(k) == v for k, v in (query or {}).items()):
                return dict(d)
        return None

    def find(self, query: dict[str, Any] | None = None, projection: Any = None):
        matches = [dict(d) for d in self.docs if all(d.get(k) == v for k, v in (query or {}).items())]

        class _Cur(list):
            def sort(self, field, direction=1):
                super().sort(key=lambda x: x.get(field) or "", reverse=(direction < 0))
                return self

        return _Cur(matches)

    def delete_many(self, query: dict[str, Any]) -> _FakeDeleteResult:
        before = len(self.docs)
        self.docs = [d for d in self.docs if not all(d.get(k) == v for k, v in query.items())]
        return _FakeDeleteResult(before - len(self.docs))


class _FakeDB:
    def __init__(self) -> None:
        for name in (
            "organizations",
            "users",
            "teams",
            "transcription_sessions",
            "transcript_segments",
            "meeting_speakers",
            "meeting_summaries",
            "action_items",
            "meeting_participants",
            "participant_activity_events",
            "participant_activity_summary",
            "participant_device_sessions",
            "meet_native_transcript_entries",
            "ingest_jobs",
        ):
            setattr(self, name, _FakeCol())


class _Transient429Error(RuntimeError):
    status_code = 429


class SyntraReliabilityTests(unittest.TestCase):
    def test_backoff_retries_429_and_succeeds(self) -> None:
        attempts = {"n": 0}

        def _flaky():
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise _Transient429Error("Rate limited (429)")
            return "ok"

        with patch("reliability.time.sleep", return_value=None):
            res = call_with_backoff(_flaky, max_attempts=3, base_delay_sec=0.01)
        self.assertEqual(res, "ok")
        self.assertEqual(attempts["n"], 3)

    def test_citation_validation_strips_hallucinated_ids(self) -> None:
        segments = [
            {"segment_id": "seg_1", "start_time": "00:00:05", "text": "Ship phase 6"},
        ]
        items = [
            {"description": "Ship phase 6", "transcript_segment_id": "seg_1"},
            {"description": "Fake task", "transcript_segment_id": "seg_hallucinated"},
        ]
        validated = validate_action_item_citations(items, segments)
        self.assertTrue(validated[0]["citation_verified"])
        self.assertEqual(validated[0]["timestamp_label"], "00:00:05")
        self.assertFalse(validated[1]["citation_verified"])
        self.assertIsNone(validated[1]["transcript_segment_id"])

        summary = validate_summary_citations({"cited_segment_ids": ["seg_1", "seg_missing"]}, segments)
        self.assertEqual(summary["cited_segment_ids"], ["seg_1"])

    def test_interval_union_and_overlap_dedup(self) -> None:
        secs, _ = compute_session_interval_union_seconds([
            {"join_time": "2026-12-30T10:00:00Z", "leave_time": "2026-12-30T10:10:00Z"},
            {"join_time": "2026-12-30T10:05:00Z", "leave_time": "2026-12-30T10:15:00Z"},
        ])
        self.assertEqual(secs, 900)
        self.assertEqual(deduplicate_overlap("let us review roadmap", "review roadmap and ship"), "and ship")

    def test_admin_health_and_retention_delete(self) -> None:
        db = _FakeDB()
        db.users.insert_one({
            "user_id": "admin_1",
            "google_email": "admin@org.com",
            "organization_id": "org_1",
            "role": "admin",
            "status": "active",
        })
        db.users.insert_one({
            "user_id": "emp_1",
            "google_email": "emp@org.com",
            "organization_id": "org_1",
            "role": "employee",
            "status": "active",
        })
        db.ingest_jobs.insert_one({
            "job_id": "job_1",
            "meeting_id": "mtg_1",
            "organization_id": "org_1",
            "status": "failed",
            "error": "Timeout",
            "updated_at": "2026-12-30T10:00:00Z",
        })
        db.meeting_summaries.insert_one({
            "meeting_id": "mtg_1",
            "organization_id": "org_1",
            "processing_status": "failed",
            "error": "Gemini 503",
            "generated_at": "2026-12-30T10:01:00Z",
        })
        db.transcript_segments.insert_one({
            "segment_id": "seg_1",
            "meeting_id": "mtg_1",
            "organization_id": "org_1",
            "text": "Hello",
        })

        current_email = {"email": "emp@org.com"}
        with (
            patch("rbac.get_db", return_value=db),
            patch("routes_participant_analytics.get_db", return_value=db),
            patch("rbac.get_session_identity", side_effect=lambda req: {"google_email": current_email["email"]}),
        ):
            client = TestClient(app_main.app)
            self.assertEqual(client.get("/admin/health").status_code, 403)
            self.assertEqual(client.delete("/admin/meetings/mtg_1/data").status_code, 403)

            current_email["email"] = "admin@org.com"
            h = client.get("/admin/health")
            self.assertEqual(h.status_code, 200)
            body = h.json()
            self.assertEqual(body["status"], "degraded")
            self.assertEqual(body["failed_ingest_count"], 1)
            self.assertEqual(body["failed_summary_count"], 1)

            d = client.delete("/admin/meetings/mtg_1/data")
            self.assertEqual(d.status_code, 200)
            self.assertEqual(d.json()["deleted_counts"]["transcript_segments"], 1)
            self.assertEqual(d.json()["deleted_counts"]["ingest_jobs"], 1)


if __name__ == "__main__":
    unittest.main()
