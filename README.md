# PFT - Validator Reliability Evidence Handoff Adapter

This repository publishes a small public Python adapter that converts prior-tool-style validator reliability outputs into one normalized evidence bundle for downstream scoring or operator review. It stays scoped to interchange format and evidence packaging rather than replay, telemetry collection, or mitigation analysis.

## What the Adapter Produces

The adapter emits:

- one consolidated JSON bundle per scenario
- one append-only JSONL handoff log entry per adapter run

The consolidated bundle normalizes four upstream evidence classes:

1. restart planning
2. checkpoint tracking
3. recovery attribution
4. threshold calibration

## Input Contract

Each run expects four JSON inputs that follow the style of the existing public tools:

- `restart_plan.json`
  - source module, plan or window metadata, batch verdict counts, batch-level reason codes, estimated quorum exposure
- `checkpoint_decision.json`
  - checkpoint id, batch position, verdict, projected live health metrics, reason codes
- `recovery_attribution.json`
  - recovery verdict, incident or attribution metadata, reliability deltas, action efficacy, confidence, reason codes
- `threshold_calibration.json`
  - replay or window metadata, recommended profile, chosen action, confidence, threshold change summary

## Output Contract

The normalized handoff contract is documented in [schemas/reliability_evidence_bundle.schema.json](schemas/reliability_evidence_bundle.schema.json). The top-level fields are:

- `bundle_schema_version`: contract version for downstream readers
- `bundle_id`: deterministic handoff artifact id per scenario and run
- `generated_at`: adapter generation time
- `scenario_id`: fixture or scenario label
- `overall_verdict`: one of `safe_to_score`, `caution_pause`, `rollback_recommended`, `manual_review_required`
- `overall_confidence`: aggregate confidence derived from upstream evidence
- `recommended_next_action`: downstream handoff action
- `reason_codes`: union of upstream reason codes
- `handoff_sequence`: ordered explanation of how each upstream module feeds the next consumer
- `modules`: normalized per-module envelopes with source provenance, run metadata, verdict, reason codes, confidence, evidence references, summary, and recommended next action
- `evidence_index`: compact per-module index so scoring or manual review does not need to open every raw file first
- `consumer_guidance`: short instructions for scoring or operator queues

Each normalized module entry includes:

- `source_module`
- `input_path`
- `source_schema_family`
- `source_schema_version`
- `run_metadata`
- `verdict`
- `reason_codes`
- `confidence`
- `recommended_next_action`
- `evidence_refs`
- `summary`

## Handoff Sequence

1. Restart planning establishes the proposed restart order, batch risk, and whether rollout should proceed, defer, or pause.
2. Checkpoint tracking confirms whether the active batch actually recovered well enough to continue, pause, or roll back.
3. Recovery attribution converts observed post-action evidence into an efficacy verdict and confidence signal.
4. Threshold calibration packages the threshold posture that should gate scoring or operator review without reopening every replay artifact.

Downstream consumers should first read the generated bundle's `overall_verdict`, `overall_confidence`, `recommended_next_action`, and each module `summary`. Raw upstream artifacts only need to be reopened when the bundle requests rollback or manual review, or when a specific evidence reference must be audited in detail.

## Repository Layout

- `src/`: adapter package and CLI
- `fixtures/`: three synthetic prior-tool-style fixture sets
- `outputs/bundles/`: generated consolidated evidence bundles
- `outputs/logs/`: append-only JSONL handoff logs
- `schemas/`: normalized JSON contract schema
- `tests/`: basic contract and verdict coverage

## Fixture Sets

- `fixtures/safe-rollout/`: clean rollout that can be handed directly to scoring
- `fixtures/rollback-backfire/`: rollback or backfire path that should stop automated scoring
- `fixtures/data-gap-inconclusive/`: incomplete evidence path that routes to manual review

## CLI Usage

Install locally:

```bash
python -m pip install -e .
```

Run one handoff:

```bash
pft-validator-handoff ^
  --scenario-id safe-rollout ^
  --restart-plan fixtures/safe-rollout/restart_plan.json ^
  --checkpoint fixtures/safe-rollout/checkpoint_decision.json ^
  --recovery fixtures/safe-rollout/recovery_attribution.json ^
  --threshold fixtures/safe-rollout/threshold_calibration.json ^
  --bundle-out outputs/bundles/safe-rollout_bundle.json ^
  --log-out outputs/logs/handoff_log.jsonl
```

## Generated Artifacts

Generated consolidated bundles:

- [outputs/bundles/safe-rollout_bundle.json](outputs/bundles/safe-rollout_bundle.json)
- [outputs/bundles/rollback-backfire_bundle.json](outputs/bundles/rollback-backfire_bundle.json)
- [outputs/bundles/data-gap-inconclusive_bundle.json](outputs/bundles/data-gap-inconclusive_bundle.json)

Append-only handoff logs:

- [outputs/logs/handoff_log.jsonl](outputs/logs/handoff_log.jsonl)
- [outputs/logs/replay_handoff_log.jsonl](outputs/logs/replay_handoff_log.jsonl)

## Verification

The included verification run used:

```bash
python -m unittest discover -s tests -v
```
