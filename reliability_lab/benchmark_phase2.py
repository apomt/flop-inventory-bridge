"""Grouped bilingual EC benchmark. Prompts and gold are exported separately."""
from __future__ import annotations

import argparse
import csv
import json
import re
import time
import unicodedata
from collections import Counter, defaultdict
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

from .archive import canonical, digest

FIXTURES = Path(__file__).with_name("fixtures")
FIELDS = ("brand", "model", "category", "material", "size_mm", "condition", "defect")
MATERIAL = {"nylon": ("ナイロン", "nylon"), "leather": ("革", "leather"), "polyester": ("ポリエステル", "polyester"),
            "canvas": ("キャンバス", "canvas"), "steel": ("鋼|ステンレス", "steel"), "cotton": ("綿", "cotton"),
            "linen": ("リネン", "linen"), "ceramic": ("陶器", "ceramic"), "aluminum": ("アルミニウム", "aluminum"),
            "cast_iron": ("鋳鉄", "cast-iron"), "glass": ("ガラス", "glass"), "plastic": ("樹脂", "plastic"),
            "resin": ("樹脂ケース", "resin")}
DEFECT = {"scratch": ("傷", "scratch"), "dent": ("へこみ", "dent"), "stain": ("汚れ", "stain"),
          "tear": ("破れ", "torn"), "missing": ("欠品", "missing"), "chip": ("欠け", "chip")}
NOUN = {"camera": "カメラ|カメ|ボディ|IXY|COOLPIX|GR III|TG-6|camera", "bag": "バッグ|鞄|パック|ショルダー|bag|daypack",
        "shoes": "靴|スニーカー|shoes|sneakers", "audio": "ヘッドホン|スピーカー|headphones|speaker",
        "tool": "ドライバー|ドリル|ラチェット|ペンチ|工具|220USB|tool|driver|drill|ratchet|pliers",
        "apparel": "シャツ|ジャケット|ジーンズ|スカート|トップ|shirt|jacket|jeans|skirt|top",
        "cookware": "ドリッパー|容器|フライパン|鍋|ボトル|器|dripper|container|pan|pot|bottle|bowl",
        "computer": "マウス|キーボード|ノートPC|モニター|ルーター|mouse|keyboard|laptop|monitor|router",
        "watch": "時計|watch"}
GROUP_SPLITS = {"a": "train", "b": "train", "c": "dev", "d": "dev", "e": "test", "f": "test"}
TASKS = {"brand": "ブランド名 / Brand", "model": "型番 / Model", "category": "カテゴリ / Category",
         "material": "主素材 / Main material", "size_mm": "明示された寸法をmmで / Stated size in mm",
         "condition": "使用状態 / Condition", "defect": "欠点の種類 / Defect type", "structured": "全項目の構造化 / Full schema",
         "conflict": "矛盾の種類 / Conflict", "grounded_draft": "下書きの根拠欄 / Claims for a cautious listing draft",
         "translation_facts": "翻訳で保持すべき事実 / Preserve these facts in translation",
         "compare": "2件の比較 / Compare two listings", "technical": "指定された結果 / Requested result"}
OUTPUTS = {
    "brand": ["brand"], "model": ["model"], "category": ["category"], "material": ["material"], "size_mm": ["size_mm"],
    "condition": ["condition"], "defect": ["defect"], "structured": list(FIELDS), "conflict": ["conflict"],
    "grounded_draft": ["condition", "defect", "needs_review"], "translation_facts": ["category", "condition", "defect"],
    "compare": ["same_category", "same_condition"], "technical": ["answer"],
}
METRIC = re.compile(r"(?<![0-9.-])(\d+(?:\.\d+)?)\s*(mm|cm|m)(?![A-Za-z])", re.I)


def sizes(text):
    units = {"mm": 1, "cm": 10, "m": 1000}
    return [str(Decimal(number) * units[unit.lower()]).split(".")[0]
            if (Decimal(number) * units[unit.lower()]) % 1 == 0
            else format(Decimal(number) * units[unit.lower()], "f")
            for number, unit in METRIC.findall(text)]


def fixtures():
    with (FIXTURES / "ec-source.tsv").open(encoding="utf8", newline="") as stream:
        raw = list(csv.DictReader(stream, delimiter="\t"))
    seen = set()
    for row in raw:
        if set(row) != {"id", *FIELDS, "conflict", "ja", "en"} or any(not v for v in row.values()):
            raise ValueError("incomplete manually authored scenario")
        for text in (row["ja"], row["en"]):
            tag = unicodedata.normalize("NFKC", text).casefold().strip()
            if tag in seen:
                raise ValueError("duplicate listing")
            seen.add(tag)
        yield row


def independent_evidence_checks(row):
    """Check each hand-authored label against two different source texts."""
    for lang in ("ja", "en"):
        text = row[lang]
        for name in ("brand", "model"):
            value = row[name]
            if value != "-" and value.casefold() not in text.casefold():
                raise ValueError(f"{row['id']} {name} evidence missing ({lang})")
        for name, choices in (("material", MATERIAL), ("defect", DEFECT)):
            value = row[name]
            if value in choices and not re.search(choices[value][lang == "en"], text, re.I):
                raise ValueError(f"{row['id']} {name} evidence missing ({lang})")
        # A separate rational-number check verifies the annotated magnitude;
        # the baseline uses its own Decimal parser and rendering.
        measured = re.findall(r"(\d+(?:\.\d+)?)\s*(mm|cm|m)(?![A-Za-z])", text, re.I)
        mm = {Fraction(n) * {"mm": 1, "cm": 10, "m": 1000}[unit.lower()] for n, unit in measured}
        if row["conflict"] == "size" and len(mm) < 2:
            raise ValueError("size contradiction did not survive translation")
        if row["size_mm"] != "-" and Fraction(row["size_mm"]) not in mm:
            raise ValueError("authored measurement and converted source disagree")
        if not re.search(NOUN[row["category"]], text, re.I):
            if row["id"] not in {"camera-b", "camera-c", "camera-d"}:
                raise ValueError(f"{row['id']} missing category evidence")


def cases():
    rows = list(fixtures())
    groups = defaultdict(list)
    output = []
    def case(task, source_id, grouping, split, difficulty, lang, prompt, gold):
        return {"id": f"{source_id}-{task}", "group": grouping, "split": split, "difficulty": difficulty,
                "task": task, "language": lang, "prompt": prompt, "keys": OUTPUTS[task], "gold": gold}
    for index, row in enumerate(rows):
        independent_evidence_checks(row)
        prefix, suffix = row["id"].rsplit("-", 1)
        split = GROUP_SPLITS[suffix]
        group = prefix + "-" + split
        groups[group].append(row)
        facts = {k: (None if row[k] == "-" else row[k]) for k in FIELDS}
        conflict = row["conflict"]
        if conflict == "identity":
            facts["model"] = None
        elif conflict == "size":
            facts["size_mm"] = None
        difficulty = "hard" if conflict != "none" or facts["condition"] == "unverified" else (
            "medium" if any(value is None for value in facts.values()) else "basic")
        for j, task in enumerate([*FIELDS, "structured", "conflict", "grounded_draft", "translation_facts"]):
            language = ("ja", "en")[(index + j) % 2]
            if task == "conflict":
                gold = {"conflict": conflict}
            else:
                gold = {key: facts[key] for key in OUTPUTS[task] if key in facts}
                if task == "grounded_draft":
                    gold["needs_review"] = conflict != "none" or facts["condition"] == "unverified"
            output.append(case(task, row["id"], group, split, difficulty, language, row[language], gold))
    for grouping, (first, second) in sorted(groups.items()):
        output.append(case("compare", grouping, grouping, grouping.rsplit("-", 1)[1], "hard", "ja",
                           first["ja"] + "\n---\n" + second["ja"], {"same_category": True,
                           "same_condition": first["condition"] == second["condition"]}))
    # Cross-category pairs stay in the same split and prevent a constant
    # same_category response from succeeding on every comparison.
    for split in ("train", "dev", "test"):
        pairs = [value[0] for key, value in sorted(groups.items()) if key.endswith("-" + split)]
        for index, (first, second) in enumerate(zip(pairs, pairs[1:])):
            output.append(case("compare", f"{split}-cross-{index}", f"cross-{split}", split, "hard", "en",
                               first["en"] + "\n---\n" + second["en"], {"same_category": False,
                               "same_condition": first["condition"] == second["condition"]}))
    technical = json.loads((FIXTURES / "technical-cases.json").read_text(encoding="utf8"))
    partitions = {"rpc": "test", "units": "dev", "control-code": "train", "mapping-code": "test"}
    for item in technical:
        output.append(case("technical", item["id"], item["family"], partitions[item["family"]],
                           "hard", item["lang"], item["text"], {"answer": item["gold"]}))
    ids = [item["id"] for item in output]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate case ID")
    return output


def rule(text):
    def match(table):
        return next((k for k, patterns in table.items() if re.search("|".join(patterns), text, re.I)), None)
    category = next((k for k, expr in NOUN.items() if re.search(expr, text, re.I)), None)
    mm = sorted(set(sizes(text)))
    used = bool(re.search(r"中古|使用済み|\bused\b", text, re.I))
    new = bool(re.search(r"未使用|新品|\bnew\b|\bunused\b", text, re.I))
    codes = re.findall(r"\b(?=[A-Z0-9-]*[A-Z])(?=[A-Z0-9-]*\d)[A-Z0-9][A-Z0-9-]{2,}\b", text)
    conflict = "size" if len(mm) > 1 else "condition" if used and new else (
        "identity" if re.search("同じ品|同じ製品|same item|same unit", text, re.I) and len(codes) > 1 else "none")
    brand = re.search(r"^(?!Used\b|Unused\b|New\b)([A-Z][A-Za-z'-]+)(?=\s+[A-Z0-9])", text)
    return {"brand": brand[1] if brand else None, "model": codes[0] if len(codes) == 1 else None,
            "category": category, "material": match(MATERIAL), "size_mm": mm[0] if len(mm) == 1 else None,
            "condition": "used" if used and not new else "new" if new and not used else "unverified",
            "defect": match(DEFECT) or "none", "conflict": conflict}


def baseline(case):
    if case["task"] == "technical":
        return None  # No interpreter / model in the deterministic listing baseline.
    if case["task"] == "compare":
        a, b = map(rule, case["prompt"].split("\n---\n"))
        return {"same_category": a["category"] == b["category"], "same_condition": a["condition"] == b["condition"]}
    fields = rule(case["prompt"])
    fields["needs_review"] = fields["conflict"] != "none" or fields["condition"] == "unverified"
    return {key: fields[key] for key in case["keys"]}


def requests(items):
    return [{k: v for k, v in row.items() if k != "gold"} | {"instruction": TASKS[row["task"]]} for row in items]


def grade(items, predictions=None):
    results = defaultdict(Counter)
    for case in items:
        guess = baseline(case) if predictions is None else predictions.get(case["id"])
        gold = case["gold"]
        shape = isinstance(guess, dict) and set(guess) == set(gold)
        correct = sum(type(guess[k]) is type(v) and guess[k] == v for k, v in gold.items()) if shape else 0
        by = ("all", "split:" + case["split"], "task:" + case["task"], "language:" + case["language"],
              "difficulty:" + case["difficulty"])
        for key in by:
            item = results[key]
            item.update(cases=1, structured=int(shape), exact=int(shape and correct == len(gold)), fields=len(gold),
                        correct_fields=correct,
                        missing=int(guess is None))
    return {key: dict(value) for key, value in sorted(results.items())}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--predictions", type=Path)
    opts = parser.parse_args()
    start = time.perf_counter()
    items = cases()
    opts.output.mkdir(parents=True, exist_ok=True)
    digests = {}
    for split in ("train", "dev", "test"):
        selected = [row for row in items if row["split"] == split]
        for kind, content in (("inputs", requests(selected)), ("gold", {row["id"]: row["gold"] for row in selected})):
            payload = canonical(content) + b"\n"
            name = f"{split}-{kind}.json"
            (opts.output / name).write_bytes(payload)
            digests[name] = digest(payload)
    metrics = grade(items, json.loads(opts.predictions.read_text()) if opts.predictions else None)
    report = {"schema": 1, "fixture_authorship": "original descriptive texts; real product identifiers used as factual examples",
              "authoring_units": {"bilingual_listing_pairs": len(list(fixtures())), "technical_cases": 12},
              "correlated_probe_policy": "views of a listing and paired comparisons share one group and split",
              "validation": "bilingual evidence checks; no independent human annotator; translation/draft claims only",
              "metrics": metrics, "artifacts": digests, "runtime_seconds_local": round(time.perf_counter() - start, 5),
              "live_model_runs": 0 if not opts.predictions else None}
    (opts.output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
