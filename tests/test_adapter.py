from __future__ import annotations

import json
import unittest
from pathlib import Path

from pft_validator_reliability_evidence_handoff_adapter import build_bundle


ROOT = Path(__file__).resolve().parents[1]


def _build(scenario_id: str) -> dict:
    fixture_dir = ROOT / "fixtures" / scenario_id
    return build_bundle(
        scenario_id=scenario_id,
        restart_plan_path=fixture_dir / "restart_plan.json",
        checkpoint_path=fixture_dir / "checkpoint_decision.json",
        recovery_path=fixture_dir / "recovery_attribution.json",
        threshold_path=fixture_dir / "threshold_calibration.json",
    )


class AdapterTests(unittest.TestCase):
    def test_safe_rollout_bundle_is_safe_to_score(self) -> None:
        bundle = _build("safe-rollout")
        self.assertEqual(bundle["overall_verdict"], "safe_to_score")
        self.assertEqual(bundle["modules"]["restart_planning"]["verdict"], "proceed")
        self.assertEqual(bundle["modules"]["checkpoint_tracking"]["verdict"], "continue_batch")

    def test_rollback_backfire_bundle_requests_rollback(self) -> None:
        bundle = _build("rollback-backfire")
        self.assertEqual(bundle["overall_verdict"], "rollback_recommended")
        self.assertEqual(bundle["modules"]["checkpoint_tracking"]["verdict"], "rollback_batch")
        self.assertEqual(bundle["modules"]["recovery_attribution"]["verdict"], "backfire_detected")

    def test_data_gap_bundle_routes_to_manual_review(self) -> None:
        bundle = _build("data-gap-inconclusive")
        self.assertEqual(bundle["overall_verdict"], "manual_review_required")
        self.assertEqual(bundle["modules"]["recovery_attribution"]["verdict"], "data_gap")

    def test_bundle_is_json_serializable(self) -> None:
        bundle = _build("safe-rollout")
        json.dumps(bundle)


if __name__ == "__main__":
    unittest.main()
