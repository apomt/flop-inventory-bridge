"""Evidence-bearing, deterministic extraction from approved listing text."""
from __future__ import annotations

import re
import unicodedata

from . import benchmark_phase2 as benchmark

BRAND = r"ブランド(?:名)?|メーカー(?:名)?|製造元|brand|manufacturer|maker"
MODEL = r"型番|型式|品番|製品番号|モデル番号|model(?:\s*(?:number|no\.?))?|part number|mpn"
CODE = re.compile(r"[A-Z0-9]+(?:[-/][A-Z0-9]+)*", re.I)
UNKNOWN = re.compile(r"不明|未確認|確認中|なし|\b(?:unknown|unverified|pending|none|n/a)\b", re.I)
UNCERTAIN = re.compile(r"かどうか|と聞|確認できません|状態(?:不明|未確認)|使用歴不明|\b(?:may be|possibly|unclear|unverified|usage unknown|untested)\b", re.I)
NEW = re.compile(r"新品(?!同様|では|でない)|未使用|\b(?:unused|new)\b(?<!like new)", re.I)
USED = re.compile(r"中古|使用済み|(?:前所有者|本品)が?使用|(?<!un)\bused\b", re.I)
COMPARISON = re.compile(r"対応|互換|管理番号|同じ(?:品|製品)|\b(?:compatible|fits|SKU|same (?:item|unit)|for parts)\b", re.I)
SEPARATOR = r"(?:^|[。；;|\n]|\.\s+|\s[/／]\s)"
NEGATIVE = re.compile(r"(?:no\s+(?:signs?\s+of\s+)?|without\s+|[\sはがの]?\s*(?:なし|無し|ありません|見当たら|認められず|未確認))", re.I)


def normalized(text):
    return unicodedata.normalize("NFKC", text).translate(str.maketrans("−–—‐‑", "-----"))


def evidence(text, match, group=0):
    start, end = match.span(group)
    return {"text": text[start:end], "start": start, "end": end}


def labels(text, expression):
    pattern = SEPARATOR + r"\s*(?:(?:現品|本品)の)?(?:" + expression + r")\s*[:：]\s*(?P<value>[^。；;|\n]+)"
    results = []
    for match in re.finditer(pattern, text, re.I):
        raw = match["value"]
        end_at = re.search(r"\.\s+|\s[/／]\s(?=\S[^：:]{0,24}[:：])|\.$", raw)
        end = match.start("value") + (end_at.start() if end_at else len(raw))
        value = text[match.start("value"):end].rstrip()
        results.append((normalized(value), {"text": value, "start": match.start("value"), "end": match.start("value")+len(value)}))
    return results


def pick(rows, valid):
    accepted = {value: witness for value, witness in rows if valid(value)}
    if len(accepted) == 1 and len(accepted) == len({value for value, _ in rows}):
        return next(iter(accepted.items()))
    return None, None


def defect_evidence(text):
    for defect, terms in benchmark.DEFECT.items():
        for match in re.finditer("|".join(terms), text, re.I):
            before = text[max(0, match.start()-32):match.start()]
            after = text[match.end():match.end()+15]
            if re.search(r"(?:\bno\s+(?:signs?\s+of\s+)?|\bwithout\s+)$", before, re.I) or NEGATIVE.match(after):
                continue
            return defect, evidence(text, match)
    return "none", None


def extract(text):
    facts = benchmark.rule(text)
    witnesses = {}
    reasons = []
    brands, models = labels(text, BRAND), labels(text, MODEL)
    brand, src = pick(brands, lambda value: 1 < len(value) <= 70 and not UNKNOWN.search(value))
    if src:
        witnesses["brand"] = src
    model, src = pick(models, lambda value: bool(CODE.fullmatch(value) and re.search(r"\d", value)))
    if src:
        witnesses["model"] = src
    # An unlabeled token is only accepted as part of a compact catalog header.
    # Elsewhere it could describe the title, color, inventory ID or compatible products.
    header = re.match(
        r"^(?:(?:Used|Unused|New)\s+)?(?P<brand>[A-Z][A-Za-z'-]{1,35})\s+"
        r"(?P<model>(?:[A-Z]{1,5}\s+)?[A-Z0-9][A-Z0-9/-]{2,})(?![A-Za-z0-9/-])", text)
    if header and re.search(r"\d", header["model"]) and not COMPARISON.search(text):
        if not brands and header["brand"].lower() not in {"new", "unused", "used", "condition", "item"}:
            brand = header["brand"]
            witnesses["brand"] = evidence(text, header, "brand")
        if not models and brand:
            model = header["model"]
            witnesses["model"] = evidence(text, header, "model")
    if brand is None:
        reasons.append("brand_unconfirmed")
    if model is None:
        reasons.append("model_unconfirmed")
    condition = "unverified"
    used, new = USED.search(text), NEW.search(text)
    if not UNCERTAIN.search(text) and bool(used) != bool(new):
        condition = "used" if used else "new"
        witnesses["condition"] = evidence(text, used or new)
    else:
        reasons.append("condition_unconfirmed")
    if (len({value for value, _ in brands}) > 1 or len({value for value, _ in models}) > 1
            or any(re.search(r"\s(?:or|/)\s|、|または", value) for value, _ in models)):
        facts["conflict"] = "identity"
    if facts["conflict"] != "none":
        reasons.append(facts["conflict"] + "_conflict")
    defect, src = defect_evidence(text)
    if src:
        witnesses["defect"] = src
    facts.update(brand=brand, model=model, condition=condition, defect=defect)
    return facts, witnesses, reasons


def benchmark_prediction(case):
    if case["task"] in {"technical", "compare"}:
        return benchmark.baseline(case)
    facts, _, _ = extract(case["prompt"])
    facts["needs_review"] = facts["conflict"] != "none" or facts["condition"] == "unverified"
    return {key: facts[key] for key in case["keys"]}
