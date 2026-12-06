"""Local inventory batch processing and a portable n8n workflow. No purchase API."""
from __future__ import annotations

import argparse
from contextlib import closing
from hashlib import sha256
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import sqlite3

from . import benchmark_phase2 as bench
from .inventory_extract import benchmark_prediction, extract

SCHEMA = "flop-inventory-batch/v1"
IDENTIFIER = re.compile(r"[a-zA-Z0-9._-]{1,80}\Z")
MAX_BODY = 2_000_000
LISTING_FIELDS = {"id", "description", "local_processing_approved"}
RISKY_SOURCE = re.compile(r"https?://|[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}|(?:\+81[- ]?|0\d{1,3}[- ])\d{2,4}[- ]\d{4}", re.I)


class JobConflict(ValueError):
    pass


def encoded(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def decode(raw):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result

    return json.loads(raw, object_pairs_hook=unique)


def listing_result(item):
    if not isinstance(item, dict) or set(item) != LISTING_FIELDS or item["local_processing_approved"] is not True:
        raise ValueError("each listing needs the documented fields and local approval")
    description = item["description"]
    if not isinstance(description, str) or not 1 <= len(description.strip()) <= 4000 or RISKY_SOURCE.search(description):
        raise ValueError("listing is empty, too long or includes a contact/link pattern")
    facts, evidence, review_reasons = extract(description)
    label = " ".join(str(facts.get(k) or "") for k in ("brand", "model", "category")).strip()
    condition_en = {"used": "Used", "new": "Unused", "unverified": "Condition unverified"}
    condition_ja = {"used": "中古", "new": "未使用", "unverified": "状態未確認"}
    defect = facts["defect"] if facts["defect"] != "none" else None
    titles_ja = {"camera":"カメラ","bag":"バッグ","shoes":"靴","watch":"時計","apparel":"衣類",
                 "audio":"オーディオ","tool":"工具","cookware":"調理用品","computer":"PC関連"}
    defects_ja = {"scratch":"傷","dent":"へこみ","stain":"汚れ","tear":"破れ","missing":"欠品","chip":"欠け"}
    describe = [facts["brand"], facts["model"], titles_ja.get(facts["category"], facts["category"])]
    jp = " ".join(x for x in describe if x) or "商品情報を確認中"
    observed_ja = f"記載のある欠点は{defects_ja[defect]}です。" if defect else ""
    return {"id": item["id"], "structured": facts, "evidence": evidence, "review_reasons": review_reasons,
            "english_facts_draft": ". ".join(x for x in (label, condition_en[facts["condition"]],
                f"Reported defect: {defect}" if defect else None) if x) + ".",
            "japanese_listing_draft": f"{jp}。{condition_ja[facts['condition']]}。{observed_ja}詳細は商品説明をご確認ください。",
            "human_review_required": True, "publish": False}


def benchmark_result(case):
    if set(case) != {"id", "task", "prompt", "keys"} or case["task"] not in bench.OUTPUTS:
        raise ValueError("benchmark input must omit gold and use a known task")
    if not isinstance(case["prompt"], str) or not 1 <= len(case["prompt"]) <= 16000 or case["keys"] != bench.OUTPUTS[case["task"]]:
        raise ValueError("benchmark task shape disagrees with the public contract")
    return {"id": case["id"], "prediction": benchmark_prediction(case)}


def validate_job(job, *, allow_benchmark=False):
    if not isinstance(job, dict) or set(job) != {"schema", "job_id", "mode", "items"} or job["schema"] != SCHEMA:
        raise ValueError("unknown batch schema")
    mode = job["mode"]
    if mode != "inventory" and (mode != "local_benchmark" or not allow_benchmark):
        raise ValueError("mode is not enabled")
    items = job["items"]
    if not isinstance(job["job_id"], str) or not IDENTIFIER.fullmatch(job["job_id"]) or not isinstance(items, list):
        raise ValueError("bad job identifier or item list")
    if not 1 <= len(items) <= (700 if mode == "local_benchmark" else 100):
        raise ValueError("batch exceeds the configured item range")
    ids = [r.get("id") if isinstance(r, dict) else None for r in items]
    if not all(isinstance(i, str) and IDENTIFIER.fullmatch(i) for i in ids) or len(set(ids)) != len(items):
        raise ValueError("invalid or duplicate item identifier")
    return mode, items


def run_job(journal, job, *, allow_benchmark=False):
    mode, items = validate_job(job, allow_benchmark=allow_benchmark)
    body = encoded(job)
    if len(body) > MAX_BODY:
        raise ValueError("batch exceeds the byte limit")
    digest = sha256(body).hexdigest()
    with closing(sqlite3.connect(journal, timeout=15)) as db:
        db.execute("CREATE TABLE IF NOT EXISTS inventory_job (id TEXT PRIMARY KEY, request_sha TEXT NOT NULL, result BLOB NOT NULL)")
        with db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT request_sha,result FROM inventory_job WHERE id=?", (job["job_id"],)).fetchone()
            if current:
                if current[0] != digest:
                    raise JobConflict("job id is already committed for different input")
                return decode(current[1])
            worker = listing_result if mode == "inventory" else benchmark_result
            result = {"schema": SCHEMA, "job_id": job["job_id"], "request_sha256": digest,
                      "mode": mode, "status": "LOCAL_DRAFTS_READY", "provider": "local_rule_baseline",
                      "human_review_required": True, "automatic_purchase": False, "new_onchain_spend_planck": "0",
                      "items": [worker(row) for row in items]}
            db.execute("INSERT INTO inventory_job VALUES(?,?,?)", (job["job_id"], digest, encoded(result)))
            return result


def make_workflow(source, port):
    source = source.resolve()
    if any(c in str(source) for c in "*?[{") or not source.is_file():
        raise ValueError("use one existing ordinary JSON file, without glob characters")
    nodes = [
        ("Start batch review", "manualTrigger", 1, {}),
        ("Read approved batch", "readWriteFile", 1, {"operation": "read", "fileSelector": source.as_posix(), "options": {}}),
        ("Decode batch JSON", "extractFromFile", 1, {"operation": "fromJson", "destinationKey": "packet", "options": {}}),
        ("Process local batch", "httpRequest", 4.2, {"method": "POST", "url": f"http://127.0.0.1:{port}/v1/jobs",
            "sendHeaders": True, "headerParameters": {"parameters": [{"name": "X-FLOP-Workflow", "value": "inventory-v1"}]},
            "sendBody": True, "specifyBody": "json", "jsonBody": "={{ JSON.stringify($json.packet) }}",
            "options": {"timeout": 20000}}),
    ]
    names = [row[0] for row in nodes]
    return {"id": "FlopInventoryV1X1", "name": "FLOP inventory batch review", "active": False,
            "settings": {"executionOrder": "v1", "saveManualExecutions": False},
            "nodes": [{"id": f"flop-inventory-{i}", "name": name, "type": "n8n-nodes-base."+kind,
                       "typeVersion": version, "position": [240*i, 0], "parameters": params}
                      for i, (name, kind, version, params) in enumerate(nodes)],
            "connections": {left: {"main": [[{"node": right, "type": "main", "index": 0}]]}
                            for left, right in zip(names, names[1:])}}


def serve(journal, port, allow_benchmark):
    class Handler(BaseHTTPRequestHandler):
        timeout = 25

        def log_message(self, *_args):
            return

        def do_POST(self):
            code = 200
            try:
                if (self.path != "/v1/jobs" or self.headers.get("Host") != f"127.0.0.1:{port}"
                        or self.headers.get("Origin") or self.headers.get("X-FLOP-Workflow") != "inventory-v1"
                        or self.headers.get_content_type() != "application/json"):
                    raise ValueError("only the local n8n JSON batch endpoint is accepted")
                length = int(self.headers.get("Content-Length", "0"))
                if not 1 <= length <= MAX_BODY:
                    raise ValueError("invalid batch body length")
                response = run_job(journal, decode(self.rfile.read(length)), allow_benchmark=allow_benchmark)
            except JobConflict as error:
                code, response = 409, {"status": "JOB_CONFLICT", "reason": str(error)}
            except (ValueError, TypeError, KeyError, OverflowError) as error:
                code, response = 400, {"status": "REFUSED", "reason": str(error)}
            except sqlite3.Error:
                code, response = 503, {"status": "JOURNAL_UNAVAILABLE"}
            out = encoded(response)
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        server.serve_forever()


def write_new(path, item):
    with path.open("xb") as f:
        f.write(encoded(item)+b"\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="action", required=True)
    http = subs.add_parser("serve")
    http.add_argument("--journal", required=True, type=Path)
    http.add_argument("--port", type=int, default=8765)
    http.add_argument("--allow-benchmark", action="store_true")
    plan = subs.add_parser("workflow")
    plan.add_argument("input", type=Path)
    plan.add_argument("output", type=Path)
    plan.add_argument("--port", type=int, default=8765)
    packet = subs.add_parser("benchmark-input")
    packet.add_argument("output", type=Path)
    grade = subs.add_parser("benchmark-grade")
    grade.add_argument("result", type=Path)
    grade.add_argument("output", type=Path)
    opts = parser.parse_args()
    if opts.action == "serve":
        serve(opts.journal, opts.port, opts.allow_benchmark)
    elif opts.action == "workflow":
        write_new(opts.output, make_workflow(opts.input, opts.port))
    elif opts.action == "benchmark-input":
        cases = [{k: v for k, v in c.items() if k in {"id", "task", "prompt", "keys"}} for c in bench.requests(bench.cases())]
        write_new(opts.output, {"schema": SCHEMA, "job_id": "phase9-ec-benchmark", "mode": "local_benchmark", "items": cases})
    else:
        result = decode(opts.result.read_bytes())
        guesses = {row["id"]: row["prediction"] for row in result["items"]}
        cases = bench.cases()
        if len(guesses) != len(result["items"]) or guesses.keys() != {c["id"] for c in cases}:
            parser.error("returned benchmark items are missing, duplicated or unexpected")
        write_new(opts.output, {"provider": result["provider"], "metrics": bench.grade(cases, predictions=guesses),
                                "interpretation": "Structured facts and translation evidence, not fluent translation or live model quality."})


if __name__ == "__main__":
    main()
