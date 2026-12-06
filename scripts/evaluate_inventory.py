"""Grade Phase 10 rules against a frozen independent set and the legacy corpus."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from reliability_lab import benchmark_phase2 as baseline
from reliability_lab.inventory_extract import benchmark_prediction, extract

FIELDS = ("brand", "model", "condition")
HOLDOUT = Path(baseline.__file__).with_name("fixtures") / "phase10-inventory-holdout.json"


def evaluate():
    raw = HOLDOUT.read_bytes()
    rows = json.loads(raw)
    result = {name:Counter() for name in ("phase9","phase10")}
    mismatches = []
    for key, text, *gold in rows:
        prediction, witnesses, _ = extract(text)
        for field, expected in zip(FIELDS, gold):
            witness = witnesses.get(field)
            if witness and text[witness["start"]:witness["end"]] != witness["text"]:
                raise ValueError("extraction evidence is not a source span")
            if prediction[field] not in (None, "unverified") and witness is None:
                raise ValueError("accepted field lacks source evidence")
            result["phase9"][field] += baseline.rule(text)[field] == expected
            result["phase10"][field] += prediction[field] == expected
            if prediction[field] != expected:
                mismatches.append([key, field])
    legacy = baseline.cases()
    modern = {r["id"]:benchmark_prediction(r) for r in legacy}
    comparison = {}
    for label, selected in (("phase9", {r["id"]:baseline.baseline(r) for r in legacy}), ("phase10", modern)):
        fields = Counter()
        for row in legacy:
            if row["split"] != "test":
                continue
            for field in FIELDS:
                if field in row["gold"]:
                    fields[field+"_n"] += 1
                    fields[field+"_correct"] += selected[row["id"]][field] == row["gold"][field]
        comparison[label] = {"legacy":baseline.grade(legacy, selected), "heldout_fields":dict(fields)}
    return {"provider":"deterministic_rules", "independent_fixture_sha256":sha256(raw).hexdigest(),
            "independent_cases":len(rows), "independent_fields_correct":result,
            "independent_phase10_mismatches":mismatches, "legacy":comparison,
            "paid_inference_calls":0, "actual_model_evaluation":False}


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2))
