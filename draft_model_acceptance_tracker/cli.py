"""CLI entrypoint for draft-model-acceptance-tracker."""
import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from .core import SpeculativeError, analyze_steps_payload


def _demo_payload() -> Dict[str, Any]:
    return {
        "draft_to_target_cost_ratio": 0.12,
        "steps": [
            {"token": "):", "drafted": 6, "accepted": 6},
            {"token": "{", "drafted": 6, "accepted": 5},
            {"token": "    ", "drafted": 6, "accepted": 6},
            {"token": "kv_cache_blocks", "drafted": 6, "accepted": 5},
            {"token": "scheduler_cfg", "drafted": 6, "accepted": 4},
            {"token": "Meanwhile", "drafted": 6, "accepted": 2},
            {"token": "creative", "drafted": 6, "accepted": 1},
        ],
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="draft-model-acceptance-tracker",
        description="Analyze speculative decoding acceptance histograms and recommend adaptive gamma.",
    )
    parser.add_argument("--demo", action="store_true", help="Run built-in speculative acceptance demo")
    parser.add_argument("--input", type=str, help="Path to JSON file {draft_to_target_cost_ratio?, steps}")
    args = parser.parse_args(argv)

    if args.demo:
        rep = analyze_steps_payload(_demo_payload())
        print(json.dumps({"demo": True, "report": rep.to_dict()}, indent=2))
        return 0

    if not args.input:
        parser.error("Provide --input <file.json> or --demo")

    try:
        raw = json.loads(Path(args.input).read_text(encoding="utf-8"))
        rep = analyze_steps_payload(raw)
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError, SpeculativeError) as exc:
        print(json.dumps({"error": str(exc)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps(rep.to_dict(), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
