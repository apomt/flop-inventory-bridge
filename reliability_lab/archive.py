"""Append-only observation store with compressed content deduplication."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

SCHEMA_VERSION = 1
MAX_BODY = 1_500_000
MAX_DATABASE = 256 * 1024**2
MIN_FREE_SPACE = 1024**3
HASH = re.compile(r"0x[0-9a-f]{64}\Z")
PUBLIC_KINDS = frozenset({"chain.head", "chain.metadata", "chain.fee_multiplier", "chain.reference_fees",
                          "chain.observed_fees", "faucet.status", "market.models", "market.offer_summary",
                          "voucher.supply", "settlement.sample", "registry.sample", "official.release",
                          "official.docs", "official.issue"})
DDL = """
CREATE TABLE IF NOT EXISTS payload (
    sha256 TEXT PRIMARY KEY, byte_length INTEGER NOT NULL, gzip BLOB NOT NULL
);
CREATE TABLE IF NOT EXISTS observation (
    id INTEGER PRIMARY KEY, kind TEXT NOT NULL, source TEXT NOT NULL, observed_at TEXT NOT NULL,
    slot TEXT NOT NULL, height INTEGER, block_hash TEXT, runtime INTEGER, integrity TEXT NOT NULL,
    finalized INTEGER, http_status INTEGER, raw_sha256 TEXT, normalized_sha256 TEXT,
    raw_retained INTEGER NOT NULL, schema_version INTEGER NOT NULL,
    FOREIGN KEY(normalized_sha256) REFERENCES payload(sha256),
    UNIQUE (kind, source, slot)
);
CREATE INDEX IF NOT EXISTS observation_kind_time ON observation(kind, observed_at);
CREATE TABLE IF NOT EXISTS cache (
    source TEXT PRIMARY KEY, etag TEXT, last_modified TEXT, next_at TEXT
);
"""


def iso(value: datetime) -> str:
    if value.tzinfo is None:
        raise ValueError("timestamp must have a timezone")
    return value.astimezone(UTC).isoformat(timespec="microseconds")


def from_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(obj: object) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()


def seal_payload(db: sqlite3.Connection, raw: bytes) -> str:
    if len(raw) > MAX_BODY:
        raise ValueError("payload exceeds archive limit")
    checksum = digest(raw)
    db.execute("INSERT OR IGNORE INTO payload VALUES (?, ?, ?)",
               (checksum, len(raw), gzip.compress(raw, compresslevel=5, mtime=0)))
    return checksum


def open_archive(path: Path, *, readonly: bool = False) -> sqlite3.Connection:
    if not readonly:
        path.parent.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(path.parent).free < MIN_FREE_SPACE:
            raise OSError("archive disk reserve reached")
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True) if readonly else sqlite3.connect(path, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version not in ((SCHEMA_VERSION,) if readonly else (0, SCHEMA_VERSION)):
            raise ValueError(f"unsupported archive schema {version}")
        db.execute("PRAGMA foreign_keys=ON")
        if not readonly:
            max_pages = MAX_DATABASE // db.execute("PRAGMA page_size").fetchone()[0]
            if db.execute("PRAGMA page_count").fetchone()[0] > max_pages:
                raise OSError("archive capacity ceiling reached")
            db.execute(f"PRAGMA max_page_count={max_pages}")
            if version == 0:
                db.executescript(DDL + f"PRAGMA user_version={SCHEMA_VERSION};")
        return db
    except BaseException:
        db.close()
        raise


def record(db: sqlite3.Connection, *, kind: str, source: str, when: datetime, slot: str, body: dict,
           integrity: str, raw: bytes | None = None, raw_sha: str | None = None, keep_raw: bool = False,
           height: int | None = None, head: str | None = None, runtime: int | None = None,
           finalized: bool | None = None, http: int | None = None) -> bool:
    if finalized and (type(height) is not int or height < 0 or not HASH.fullmatch(head or "")
                      or (runtime is not None and type(runtime) is not int)):
        raise ValueError("finalized observations require an explicit anchor")
    if keep_raw and raw is None:
        raise ValueError("raw retention requires bytes")
    if raw is not None and raw_sha is not None:
        raise ValueError("raw bytes and precomputed digest are mutually exclusive")
    with db:
        prior = db.execute("SELECT normalized_sha256 FROM observation WHERE kind=? AND source=? AND slot=?",
                           (kind, source, slot)).fetchone()
        normalized = canonical(body)
        if prior:
            if slot.startswith("backfill:") and prior[0] != digest(normalized):
                raise ValueError("historical observation changed")
            return False
        checksum = seal_payload(db, normalized)
        if raw is not None:
            raw_sha = seal_payload(db, raw) if keep_raw else digest(raw)
        if raw_sha is not None and not re.fullmatch(r"[0-9a-f]{64}", raw_sha):
            raise ValueError("invalid raw digest")
        db.execute("""INSERT INTO observation
            (kind, source, observed_at, slot, height, block_hash, runtime, integrity, finalized, http_status,
             raw_sha256, normalized_sha256, raw_retained, schema_version)
             VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                   (kind, source, iso(when), slot, height, head, runtime, integrity, finalized, http,
                    raw_sha, checksum, keep_raw, SCHEMA_VERSION))
    return True


def validate(db: sqlite3.Connection) -> dict:
    if [r[0] for r in db.execute("PRAGMA quick_check")] != ["ok"] or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("archive integrity failure")
    for row in db.execute("SELECT sha256, byte_length, gzip FROM payload"):
        raw = gzip.decompress(row["gzip"])
        if len(raw) != row["byte_length"] or digest(raw) != row["sha256"]:
            raise ValueError("payload digest mismatch")
    if db.execute("""SELECT 1 FROM observation LEFT JOIN payload ON payload.sha256=observation.raw_sha256
                     WHERE raw_retained=1 AND payload.sha256 IS NULL LIMIT 1""").fetchone():
        raise ValueError("missing raw payload")
    return summary(db)


def summary(db: sqlite3.Connection) -> dict:
    rows = db.execute("""SELECT kind, integrity, COUNT(*) AS n, MIN(observed_at) AS first_at,
                          MAX(observed_at) AS last_at, MIN(height) AS first_height, MAX(height) AS last_height
                          FROM observation GROUP BY kind, integrity ORDER BY kind, integrity""")
    return {"schema_version": SCHEMA_VERSION,
            "observations": [dict(row) for row in rows],
            "unique_payloads": db.execute("SELECT COUNT(*) FROM payload").fetchone()[0]}


def public_export(db: sqlite3.Connection, target: Path) -> None:
    """Emit counts and exact, selected series only. Raw bodies and account rows stay internal."""
    target.mkdir(parents=True, exist_ok=True)
    rows = []
    for row in db.execute("""SELECT o.*, p.gzip FROM observation o JOIN payload p
                              ON p.sha256=o.normalized_sha256 ORDER BY observed_at,id"""):
        if row["kind"] not in PUBLIC_KINDS:
            continue
        if not re.fullmatch(r"https://(?:testnet\.flop\.network|faucet\.flop\.network|gateway\.testnet\.flop\.network|mailbox\.testnet\.flop\.network|"
                            r"api\.github\.com|flop\.network|flop\.finance|docs\.flop\.network|testnet\.flopscan\.io)"
                            r"/[a-zA-Z0-9_./?=&-]*", row["source"]):
            continue
        if not re.fullmatch(r"[A-Z0-9_]+", row["integrity"]):
            continue
        values = json.loads(gzip.decompress(row["gzip"]))
        # Strict selection, including type. Never propagate arbitrary upstream strings.
        metrics = {key: str(values[key]) for key in ("accounts", "supply_planck", "multiplier_raw", "pending_grants",
                   "models_count", "verified_offers", "sample_count", "median_fee_planck", "ordinary_remaining_planck")
                   if re.fullmatch(r"[0-9]{1,45}", str(values.get(key, "")))}
        if row["kind"] == "voucher.supply" and values.get("instrument") in {"Agent", "MinerBlockReward", "MinerInferenceFee"}:
            metrics["instrument"] = values["instrument"]
        if row["kind"] == "registry.sample" and values.get("metric") in {
            "miner_registered_count", "miner_busy_count", "registered_model_count", "current_session_validator_count"
        }:
            metrics["metric"] = values["metric"]
        if row["kind"] == "chain.reference_fees" and values.get("shape") in {"ChannelOpened", "Settled", "TimeoutRefund"}:
            metrics["shape"] = values["shape"]
            if re.fullmatch(r"[0-9]{1,45}", str(values.get("reference_fee_planck", ""))):
                metrics["reference_fee_planck"] = values["reference_fee_planck"]
        visible = {k: row[k] for k in ("kind", "source", "observed_at", "height", "block_hash", "runtime", "integrity",
                                      "finalized", "http_status", "raw_sha256")}
        visible["observed_at"] = iso(from_iso(visible["observed_at"]))
        if visible["block_hash"] and not HASH.fullmatch(visible["block_hash"]):
            raise ValueError("invalid exported block anchor")
        rows.append(visible | metrics)
    (target / "observations.json").write_bytes(canonical({"schema_version": SCHEMA_VERSION, "rows": rows}) + b"\n")
    keys = list(dict.fromkeys(key for row in rows for key in row))
    with (target / "observations.csv").open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        if keys:
            writer.writeheader()
            writer.writerows(rows)


def backup(db: sqlite3.Connection, target: Path) -> dict:
    if target.exists():
        raise FileExistsError("backup destination already exists")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = target.with_name(target.name + ".partial")
    if staging.exists():
        raise FileExistsError("partial backup already exists")
    with closing(sqlite3.connect(staging)) as copy:
        db.backup(copy)
    with closing(open_archive(staging, readonly=True)) as copy:
        report = validate(copy)
    # Use a non-replacing hard link to prevent a concurrent backup from being overwritten.
    os.link(staging, target)
    staging.unlink()
    with target.open("rb") as stream:
        report["backup_sha256"] = hashlib.file_digest(stream, "sha256").hexdigest()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("command", choices=["summary", "verify", "collect", "export", "backup"])
    parser.add_argument("destination", type=Path, nargs="?")
    args = parser.parse_args()
    if args.command in {"export", "backup"} and args.destination is None:
        parser.error("a destination is required")
    with closing(open_archive(args.db, readonly=args.command != "collect")) as db:
        if args.command == "collect":
            from .collector import collect
            result = collect(db)
        elif args.command == "verify":
            result = validate(db)
        elif args.command == "backup":
            result = backup(db, args.destination)
        else:
            if args.command == "export":
                public_export(db, args.destination)
            result = summary(db)
        print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
