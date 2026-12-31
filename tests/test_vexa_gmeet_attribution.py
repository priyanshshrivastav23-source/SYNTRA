"""Unit tests for Vexa-adapted GmeetChannelBinder (energy<->glow correlation, self-exclusion, 1:1 exclusivity)."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

os.environ.setdefault("SESSION_SECRET", "test-session-secret-vexa")

from speaker_identity_service import GmeetChannelBinder  # noqa: E402


class VexaGmeetAttributionTests(unittest.TestCase):
    def test_energy_glow_correlation_and_1to1_exclusivity(self) -> None:
        binder = GmeetChannelBinder(self_name="Priyansh Shrivastav")

        # Self-name must never bind to any remote channel even if record_glow is called
        binder.record_glow("Priyansh Shrivastav", False, 1000)
        for t in range(1000, 1600, 100):
            self.assertIsNone(binder.name_for_channel(0, t, 0.25))

        # Rahul glows while channel 0 is loud -> binds to Rahul Sharma after passing min_score=2.5
        binder.record_glow("Rahul Sharma", False, 2000)
        bound = None
        for t in range(2000, 2500, 100):
            bound = binder.name_for_channel(0, t, 0.30)
        self.assertEqual(bound, "Rahul Sharma")

        # Amit glows while channel 1 is loud -> binds to Amit Verma without leaking onto channel 0
        binder.record_glow("Rahul Sharma", True, 2600)
        binder.record_glow("Amit Verma", False, 2700)
        bound1 = None
        for t in range(2700, 3200, 100):
            bound1 = binder.name_for_channel(1, t, 0.28)
        self.assertEqual(bound1, "Amit Verma")
        self.assertNotEqual(binder.name_for_channel(0, 3200, 0.0), "Amit Verma")

    def test_below_confidence_floor_stays_unknown(self) -> None:
        binder = GmeetChannelBinder(min_score=2.5)
        binder.record_glow("Guest Speaker", False, 1000)
        # Single brief frame (< min_score) must stay None (UNKNOWN)
        self.assertIsNone(binder.name_for_channel(0, 1000, 0.2))


if __name__ == "__main__":
    unittest.main()
