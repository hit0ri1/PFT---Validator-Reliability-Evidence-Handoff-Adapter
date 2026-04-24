from __future__ import annotations

import argparse
import json
from pathlib import Path

from .adapter import append_handoff_log, build_bundle


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Consolidate validator reliability outputs into one evidence handoff bundle."
    )
    parser.add_argument("--scenario-id", required=True)
    parser.add_argument("--restart-plan", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--recovery", type=Path, required=True)
    parser.add_argument("--threshold", type=Path, required=True)
    parser.add_argument("--bundle-out", type=Path, required=True)
    parser.add_argument("--log-out", type=Path, required=True)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()

    bundle = build_bundle(
        scenario_id=args.scenario_id,
        restart_plan_path=args.restart_plan,
        checkpoint_path=args.checkpoint,
        recovery_path=args.recovery,
        threshold_path=args.threshold,
    )

    args.bundle_out.parent.mkdir(parents=True, exist_ok=True)
    args.bundle_out.write_text(json.dumps(bundle, indent=2) + "\n", encoding="utf-8")
    append_handoff_log(args.log_out, bundle)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
