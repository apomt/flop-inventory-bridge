"""Run reviewed bilingual listing tasks through the isolated Demand Bridge fixture."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import benchmark_phase2 as benchmark, bridge

TASKS = {"listing-structure": "structured", "condition-review": "grounded_draft",
         "translation-check": "translation_facts", "model-extract": "model"}


def packet(item_id, workload):
    task = TASKS[workload]
    case = next((r for r in benchmark.requests(benchmark.cases()) if r["id"] == item_id + "-" + task), None)
    if case is None:
        raise ValueError("only bundled and reviewed original listing fixtures are admitted")
    required = case["keys"]
    prediction = benchmark.baseline(case)
    if set(prediction) != set(required):
        raise ValueError("local response shape mismatch")
    return {"workload_id": "ec-" + workload, "input": {"language": case["language"], "text": case["prompt"]},
            "expected_output_schema": {"type": "object", "required": required, "additionalProperties": False},
            "human_review_required": True, "offline_output": {"fields": prediction, "human_review_required": True,
                             "status": "LOCAL_RULE_BASELINE", "limitation": "not a live inference result"}}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--item", required=True)
    cli.add_argument("--task", choices=TASKS, required=True)
    cli.add_argument("--journal", required=True, type=Path)
    cli.add_argument("--operation", required=True)
    cli.add_argument("--scenario", choices=("success", "timeout", "unfinalized", "payer-mismatch"), default="success")
    args = cli.parse_args()
    selection = packet(args.item, args.task)
    result = bridge._simulate_packet(selection, bridge.Journal(args.journal), "testnet", "wallet",
                                     "600000000000000000", args.operation, args.scenario)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
