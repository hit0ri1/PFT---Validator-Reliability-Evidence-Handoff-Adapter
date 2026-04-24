from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


BUNDLE_SCHEMA_VERSION = "1.0.0"
LOG_SCHEMA_VERSION = "1.0.0"


@dataclass(frozen=True)
class NormalizedModule:
    module_key: str
    source_module: str
    input_path: str
    source_schema_family: str
    source_schema_version: str | None
    run_id: str | None
    generated_at: str | None
    network: str | None
    source_object_id: str | None
    verdict: str
    reason_codes: list[str]
    confidence: float | None
    recommended_next_action: str
    evidence_refs: list[dict[str, Any]]
    summary: dict[str, Any]

    def as_dict(self) -> dict[str, Any]:
        return {
            "module_key": self.module_key,
            "source_module": self.source_module,
            "input_path": self.input_path,
            "source_schema_family": self.source_schema_family,
            "source_schema_version": self.source_schema_version,
            "run_metadata": {
                "run_id": self.run_id,
                "generated_at": self.generated_at,
                "network": self.network,
                "source_object_id": self.source_object_id,
            },
            "verdict": self.verdict,
            "reason_codes": self.reason_codes,
            "confidence": self.confidence,
            "recommended_next_action": self.recommended_next_action,
            "evidence_refs": self.evidence_refs,
            "summary": self.summary,
        }


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat()


def _reason_text_refs(payload: dict[str, Any]) -> list[dict[str, Any]]:
    refs: list[dict[str, Any]] = []
    reason_text = payload.get("reason_text", {})
    for code, detail in reason_text.items():
        refs.append({"type": "reason_text", "id": code, "detail": detail})
    return refs


def _normalize_restart(path: Path, payload: dict[str, Any]) -> NormalizedModule:
    verdict_counts = payload.get("verdict_counts", {})
    if verdict_counts.get("pause", 0) > 0:
        verdict = "pause"
        next_action = "hold_restart_and_review_risk"
    elif verdict_counts.get("defer", 0) > 0:
        verdict = "defer"
        next_action = "resequence_or_wait_for_capacity"
    else:
        verdict = "proceed"
        next_action = "advance_to_checkpoint_tracking"

    batches = payload.get("ordered_restart_batches", [])
    evidence_refs = [
        {
            "type": "restart_batch",
            "id": f"batch-{index + 1}",
            "verdict": batch.get("verdict"),
            "validator_ids": batch.get("validator_ids", []),
            "reason_codes": batch.get("reason_codes", []),
        }
        for index, batch in enumerate(batches)
    ]
    evidence_refs.extend(_reason_text_refs(payload))
    proceed_share = (verdict_counts.get("proceed", 0) / len(batches)) if batches else None

    return NormalizedModule(
        module_key="restart_planning",
        source_module="restart_batch_planner",
        input_path=path.as_posix(),
        source_schema_family=payload.get("schema_family", ""),
        source_schema_version=payload.get("restart_batch_plan_schema_version"),
        run_id=payload.get("run_id"),
        generated_at=payload.get("generated_at"),
        network=payload.get("network"),
        source_object_id=payload.get("plan_id"),
        verdict=verdict,
        reason_codes=sorted({code for batch in batches for code in batch.get("reason_codes", [])}),
        confidence=proceed_share,
        recommended_next_action=next_action,
        evidence_refs=evidence_refs,
        summary={
            "plan_id": payload.get("plan_id"),
            "window_id": payload.get("window_id"),
            "batch_count": len(batches),
            "max_estimated_quorum_exposure": payload.get("max_estimated_quorum_exposure"),
            "verdict_counts": verdict_counts,
        },
    )


def _normalize_checkpoint(path: Path, payload: dict[str, Any]) -> NormalizedModule:
    verdict = payload.get("verdict", "unknown")
    next_action_map = {
        "continue_batch": "advance_to_next_batch",
        "pause_batch": "pause_rollout_and_review_signals",
        "rollback_batch": "trigger_operator_rollback_review",
    }
    metrics = payload.get("metrics", {})
    confidence = min(
        [
            value
            for value in (
                metrics.get("projected_live_voting_share"),
                metrics.get("projected_live_sync_share"),
                metrics.get("projected_live_peer_ratio"),
            )
            if isinstance(value, (int, float))
        ],
        default=None,
    )
    evidence_refs = _reason_text_refs(payload)
    evidence_refs.append(
        {
            "type": "checkpoint_metrics",
            "id": payload.get("checkpoint_id"),
            "detail": metrics,
        }
    )
    return NormalizedModule(
        module_key="checkpoint_tracking",
        source_module="rolling_restart_checkpoint_tracker",
        input_path=path.as_posix(),
        source_schema_family=payload.get("schema_family", ""),
        source_schema_version=payload.get("checkpoint_tracker_schema_version"),
        run_id=payload.get("run_id"),
        generated_at=payload.get("generated_at"),
        network=payload.get("network"),
        source_object_id=payload.get("checkpoint_id"),
        verdict=verdict,
        reason_codes=payload.get("reason_codes", []),
        confidence=confidence,
        recommended_next_action=next_action_map.get(verdict, "manual_review"),
        evidence_refs=evidence_refs,
        summary={
            "checkpoint_id": payload.get("checkpoint_id"),
            "current_batch": payload.get("current_batch"),
            "next_batch": payload.get("next_batch"),
            "metrics": metrics,
        },
    )


def _normalize_recovery(path: Path, payload: dict[str, Any]) -> NormalizedModule:
    verdict = payload.get("recovery_verdict", "unknown")
    next_action_map = {
        "recovery_success": "use_bundle_for_scoring",
        "backfire_detected": "rollback_or_containment_review",
        "partial_improvement": "score_with_caution",
        "data_gap": "manual_review_for_missing_evidence",
        "not_comparable": "manual_review_for_missing_evidence",
    }
    action_refs = [
        {
            "type": "action_efficacy",
            "id": action.get("action_id"),
            "detail": action,
        }
        for action in payload.get("action_efficacy", [])
    ]
    threshold_refs = [
        {
            "type": "runbook_threshold_recommendation",
            "id": recommendation.get("recommendation_id"),
            "detail": recommendation,
        }
        for recommendation in payload.get("runbook_threshold_recommendations", [])
    ]
    evidence_refs = _reason_text_refs(payload) + action_refs + threshold_refs
    return NormalizedModule(
        module_key="recovery_attribution",
        source_module="validator_recovery_outcome_attribution",
        input_path=path.as_posix(),
        source_schema_family=payload.get("schema_family", ""),
        source_schema_version=payload.get("recovery_attribution_schema_version"),
        run_id=payload.get("run_id"),
        generated_at=payload.get("generated_at"),
        network=payload.get("network"),
        source_object_id=payload.get("attribution_id"),
        verdict=verdict,
        reason_codes=payload.get("reason_codes", []),
        confidence=payload.get("confidence"),
        recommended_next_action=next_action_map.get(verdict, "manual_review"),
        evidence_refs=evidence_refs,
        summary={
            "incident_id": payload.get("incident_id"),
            "attribution_id": payload.get("attribution_id"),
            "reliability_deltas": payload.get("reliability_deltas", {}),
            "evidence_summary": payload.get("evidence_summary", {}),
        },
    )


def _normalize_threshold(path: Path, payload: dict[str, Any]) -> NormalizedModule:
    recommendation = payload.get("calibration_recommendation", {})
    profile_id = recommendation.get("recommended_profile_id")
    profiles = {profile.get("profile_id"): profile for profile in payload.get("profiles", [])}
    selected_profile = profiles.get(profile_id, {})
    selected_verdict = selected_profile.get("calibration_verdict", {})
    chosen_action = selected_verdict.get("chosen_action", "unknown")

    if chosen_action == "rollback":
        verdict = "rollback"
        next_action = "tighten_thresholds_before_next_rollout"
    elif chosen_action == "pause":
        verdict = "pause"
        next_action = "adopt_profile_and_gate_next_step"
    elif recommendation.get("threshold_change_summary"):
        verdict = "change_recommended"
        next_action = "review_threshold_changes"
    else:
        verdict = "maintain"
        next_action = "keep_current_threshold_profile"

    evidence_refs = [
        {
            "type": "recommended_profile",
            "id": profile_id,
            "detail": selected_verdict,
        }
    ]
    evidence_refs.extend(
        {
            "type": "threshold_change_summary",
            "id": str(index),
            "detail": change,
        }
        for index, change in enumerate(recommendation.get("threshold_change_summary", []), start=1)
    )
    return NormalizedModule(
        module_key="threshold_calibration",
        source_module="validator_runbook_threshold_calibration",
        input_path=path.as_posix(),
        source_schema_family=payload.get("schema_family", ""),
        source_schema_version=payload.get("schema_version"),
        run_id=payload.get("run_id"),
        generated_at=payload.get("generated_at"),
        network=payload.get("network"),
        source_object_id=payload.get("replay_id"),
        verdict=verdict,
        reason_codes=recommendation.get("reason_codes", []),
        confidence=recommendation.get("confidence"),
        recommended_next_action=next_action,
        evidence_refs=evidence_refs,
        summary={
            "replay_id": payload.get("replay_id"),
            "window_id": payload.get("window_id"),
            "recommended_profile_id": profile_id,
            "recommended_profile_label": recommendation.get("recommended_profile_label"),
            "chosen_action": chosen_action,
        },
    )


def _aggregate_bundle(modules: dict[str, NormalizedModule]) -> tuple[str, float | None, list[str], str]:
    recovery = modules["recovery_attribution"]
    checkpoint = modules["checkpoint_tracking"]
    restart = modules["restart_planning"]
    threshold = modules["threshold_calibration"]

    reason_codes = sorted(
        {
            code
            for module in modules.values()
            for code in module.reason_codes
        }
    )

    if recovery.verdict in {"data_gap", "not_comparable"}:
        return (
            "manual_review_required",
            recovery.confidence,
            reason_codes,
            "route_to_operator_review_for_missing_or_non_comparable_evidence",
        )
    if recovery.verdict == "backfire_detected" or checkpoint.verdict == "rollback_batch" or threshold.verdict == "rollback":
        confidence = max(
            [
                value
                for value in (recovery.confidence, checkpoint.confidence, threshold.confidence)
                if isinstance(value, (int, float))
            ],
            default=None,
        )
        return (
            "rollback_recommended",
            confidence,
            reason_codes,
            "stop_scoring_and_open_rollback_handoff",
        )
    if checkpoint.verdict == "pause_batch" or restart.verdict in {"pause", "defer"} or threshold.verdict in {"pause", "change_recommended"}:
        confidence = min(
            [
                value
                for value in (checkpoint.confidence, recovery.confidence, threshold.confidence, restart.confidence)
                if isinstance(value, (int, float))
            ],
            default=None,
        )
        return (
            "caution_pause",
            confidence,
            reason_codes,
            "pause_automation_and_review_consolidated_evidence",
        )

    confidence = min(
        [
            value
            for value in (checkpoint.confidence, recovery.confidence, threshold.confidence, restart.confidence)
            if isinstance(value, (int, float))
        ],
        default=None,
    )
    return (
        "safe_to_score",
        confidence,
        reason_codes,
        "deliver_bundle_to_scoring_or_operator_queue",
    )


def build_bundle(
    *,
    scenario_id: str,
    restart_plan_path: Path,
    checkpoint_path: Path,
    recovery_path: Path,
    threshold_path: Path,
) -> dict[str, Any]:
    restart_payload = _read_json(restart_plan_path)
    checkpoint_payload = _read_json(checkpoint_path)
    recovery_payload = _read_json(recovery_path)
    threshold_payload = _read_json(threshold_path)

    modules = {
        "restart_planning": _normalize_restart(restart_plan_path, restart_payload),
        "checkpoint_tracking": _normalize_checkpoint(checkpoint_path, checkpoint_payload),
        "recovery_attribution": _normalize_recovery(recovery_path, recovery_payload),
        "threshold_calibration": _normalize_threshold(threshold_path, threshold_payload),
    }
    overall_verdict, overall_confidence, reason_codes, next_action = _aggregate_bundle(modules)

    handoff_sequence = [
        {
            "step": 1,
            "module_key": "restart_planning",
            "consumer": "checkpoint_tracking",
            "purpose": "Use rehearsal plan risk and batch ordering as the rollout baseline.",
        },
        {
            "step": 2,
            "module_key": "checkpoint_tracking",
            "consumer": "recovery_attribution",
            "purpose": "Confirm whether the active batch stayed healthy before evaluating mitigation efficacy.",
        },
        {
            "step": 3,
            "module_key": "recovery_attribution",
            "consumer": "threshold_calibration",
            "purpose": "Tie mitigation outcome deltas to threshold recommendations and confidence.",
        },
        {
            "step": 4,
            "module_key": "threshold_calibration",
            "consumer": "downstream_scoring_or_operator_review",
            "purpose": "Apply threshold posture without rereading every raw upstream artifact.",
        },
    ]

    return {
        "bundle_schema_version": BUNDLE_SCHEMA_VERSION,
        "bundle_id": f"{scenario_id}-{modules['recovery_attribution'].run_id or 'run'}-handoff",
        "generated_at": _now_iso(),
        "scenario_id": scenario_id,
        "overall_verdict": overall_verdict,
        "overall_confidence": overall_confidence,
        "recommended_next_action": next_action,
        "reason_codes": reason_codes,
        "handoff_sequence": handoff_sequence,
        "module_order": list(modules.keys()),
        "modules": {module_key: module.as_dict() for module_key, module in modules.items()},
        "evidence_index": [
            {
                "module_key": module.module_key,
                "input_path": module.input_path,
                "verdict": module.verdict,
                "recommended_next_action": module.recommended_next_action,
            }
            for module in modules.values()
        ],
        "consumer_guidance": {
            "scoring_workflow": "Trust overall_verdict, overall_confidence, recommended_next_action, and per-module summaries before opening raw inputs.",
            "manual_review_workflow": "Open raw inputs only when overall_verdict is manual_review_required or rollback_recommended, or when a module summary omits evidence needed for adjudication.",
        },
    }


def append_handoff_log(log_path: Path, bundle: dict[str, Any]) -> dict[str, Any]:
    log_entry = {
        "log_schema_version": LOG_SCHEMA_VERSION,
        "logged_at": _now_iso(),
        "bundle_id": bundle["bundle_id"],
        "scenario_id": bundle["scenario_id"],
        "overall_verdict": bundle["overall_verdict"],
        "overall_confidence": bundle["overall_confidence"],
        "recommended_next_action": bundle["recommended_next_action"],
        "reason_codes": bundle["reason_codes"],
    }
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(log_entry, sort_keys=True) + "\n")
    return log_entry
