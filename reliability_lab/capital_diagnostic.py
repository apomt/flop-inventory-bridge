"""Read-only FLOP capital diagnosis from archived evidence or Session Preflight."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re

from . import session_preflight as preflight
from .phase8_connector import amount


FIXTURE = Path(__file__).with_name("fixtures") / "capital-h879317.json"
QUOTE_FIELDS = {"base_fee_planck", "length_fee_planck", "adjusted_weight_fee_planck", "rpc_tip_planck"}


def optional(value):
    return None if value is None else amount(value)


def render(value):
    return None if value is None else str(value)


def sum_known(*values):
    return None if None in values else sum(values)


def gap(needed, funds):
    return None if needed is None or funds is None else max(0, needed - funds)


def comparable_weight(value):
    if value is None:
        return None
    return tuple(amount(str(value.get(snake, value.get(camel)))) for snake, camel in
                 (("ref_time", "refTime"), ("proof_size", "proofSize")))


def numeric_weight(value):
    pair = comparable_weight(value)
    return dict(zip(("ref_time", "proof_size"), map(str, pair), strict=True)) if pair is not None else None


def token(value, pattern):
    if value is None:
        return None
    if type(value) is not str or not re.fullmatch(pattern, value, re.ASCII):
        raise ValueError("unexpected evidence text")
    return value


def hash_token(value):
    return token(value, r"0x[0-9a-f]{64}")


def snapshot(value):
    if value is None:
        return None
    free = optional(value.get("free_planck"))
    frozen = optional(value.get("frozen_planck"))
    return {key: render(optional(value.get(key))) for key in
            ("free_planck", "reserved_planck", "frozen_planck")} | {
                "free_less_frozen_boundary_proxy_planck": render(gap(free, frozen)),
                "availability_basis": "BLOCK_BOUNDARY_PROXY_ED_AND_PRE_DISPATCH_STATE_UNRESOLVED",
            }


def historic_case(row, wallet, concurrent):
    if type(row["height"]) is not int or row["height"] < 0 or type(row["index"]) is not int or row["index"] < 0:
        raise ValueError("invalid extrinsic position")
    if type(row["runtime"]) is not int or row["runtime"] <= 0:
        raise ValueError("invalid runtime")
    components = row.get("parent_rpc_quote")
    parts = None
    if components is not None:
        if set(components) != QUOTE_FIELDS:
            raise ValueError("unrecognized RPC fee components")
        parts = {key: optional(value) for key, value in components.items()}
    inclusion = sum_known(parts["base_fee_planck"], parts["length_fee_planck"],
                          parts["adjusted_weight_fee_planck"]) if parts else None
    component_total = sum_known(inclusion, parts["rpc_tip_planck"]) if parts else None
    reported_total = optional(row.get("rpc_reported_total_planck"))
    quoted = reported_total if reported_total is not None else component_total
    event = row.get("fee_event")
    charged = optional(event["actual_fee_planck"]) if event else None
    event_tip = optional(event["tip_planck"]) if event else None
    signed_tip = optional(row.get("decoded_signed_tip_planck"))
    tip_ok = signed_tip == event_tip if signed_tip is not None and event_tip is not None else None
    paid_inclusion = charged - event_tip if charged is not None and event_tip is not None else None
    if paid_inclusion is not None and paid_inclusion < 0:
        raise ValueError("event tip exceeds total charged")
    payer_events = row.get("payer_balance_events") or []
    positions = [item.get("event_index") for item in payer_events]
    invalid_positions = (any(type(i) is not int or i < 0 for i in positions) or len(set(positions)) != len(positions))
    withdrawals = [item for item in payer_events if item["method"] == "Withdraw"]
    deposits = [item for item in payer_events if item["method"] == "Deposit"]
    withdrawn = amount(withdrawals[0]["amount_planck"]) if len(withdrawals) == 1 else None
    returned = amount(deposits[0]["amount_planck"]) if len(deposits) == 1 else None
    reconciled = withdrawn - returned == charged if None not in (withdrawn, returned, charged) else None
    ordered_credit = not invalid_positions and len(withdrawals) == len(deposits) == 1 and (
        withdrawals[0]["event_index"] < deposits[0]["event_index"])
    expected_gross = sum_known(inclusion, event_tip)
    tip_explains = withdrawn == expected_gross if None not in (withdrawn, expected_gross) else None
    if (tip_ok is False or reconciled is False or (reconciled is True and not ordered_credit) or
            (reported_total is not None and (
                (component_total is not None and component_total != reported_total) or
                (inclusion is not None and reported_total < inclusion)))):
        status = "CONFLICTING_EVIDENCE"
    elif reconciled:
        status = "SAME_DISPATCH_BALANCES_RECONCILED"
    else:
        status = "INCOMPLETE_EVIDENCE"
    # Same-dispatch balance events bound a historical cash-flow scenario only
    # when their net matches the payment event and independent observations agree.
    cash_reference = withdrawn if reconciled and status != "CONFLICTING_EVIDENCE" else None
    principal = optional(row.get("observed_principal_deposit_planck"))
    inclusion_cap = optional(row.get("runtime_metadata_inclusion_cap_planck"))
    declared, emitted, base = (comparable_weight(row.get(name)) for name in
                               ("declared_weight", "system_dispatch_event_weight", "runtime_metadata_normal_base_weight"))
    if cash_reference is None:
        capacity_with_wallet = None
    else:
        capacity_with_wallet = wallet // cash_reference if wallet is not None and cash_reference else None
    return {
        "height": row["height"], "index": row["index"], "block_hash": hash_token(row.get("block_hash")),
        "parent_hash": hash_token(row.get("parent_hash")), "extrinsic_hash": hash_token(row.get("extrinsic_hash")),
        "runtime": row["runtime"], "call": token(row.get("call"),r"[A-Za-z0-9_.]{1,120}"), "status": status,
        "parent_multiplier_raw": render(optional(row.get("parent_multiplier_raw"))),
        "declared_weight": numeric_weight(row.get("declared_weight")),
        "system_dispatch_event_weight": numeric_weight(row.get("system_dispatch_event_weight")),
        "runtime_metadata_normal_base_weight": numeric_weight(row.get("runtime_metadata_normal_base_weight")),
        "system_weight_matches_declared_plus_base": tuple(a+b for a,b in zip(declared,base,strict=True)) == emitted
        if None not in (declared, emitted, base) else None,
        "rpc_components": {key: render(value) for key, value in parts.items()} if parts else None,
        "rpc_inclusion_planck": render(inclusion), "rpc_total_planck": render(quoted),
        "fee_event_tip_planck": render(event_tip), "decoded_signed_tip_planck": render(signed_tip),
        "signed_tip_matches_event": tip_ok,
        "withdrawal_event_planck": render(withdrawn), "return_credit_event_planck": render(returned),
        "same_dispatch_delta_matches_fee_event": reconciled,
        "observed_charged_fee_planck": render(charged), "observed_charged_inclusion_planck": render(paid_inclusion),
        "runtime_metadata_inclusion_cap_planck": render(inclusion_cap),
        "charged_inclusion_matches_metadata_cap": paid_inclusion == inclusion_cap if None not in (paid_inclusion, inclusion_cap) else None,
        "observed_principal_deposit_planck": render(principal),
        "gross_difference_explained_by_inclusion_quote_plus_event_tip": tip_explains,
        "parent_account": snapshot(row.get("parent_account")), "post_block_account": snapshot(row.get("post_block_account")),
        "verified_minimum_admission_balance_planck": None,
        "reference": {
            "basis": "OBSERVED_GROSS_FEE_ONLY_AS_AN_EXCLUSIVE_RESERVE",
            "hypothetical_wallet_planck": render(wallet),
            "gross_fee_shortfall_at_hypothetical_balance_planck": render(gap(cash_reference, wallet)),
            "gross_fee_parallel_reserve_planck": render(cash_reference * concurrent if cash_reference is not None else None),
            "parallel_sessions": concurrent,
            "complete_parallel_session_funding_planck": None,
            "maximum_parallel_fee_reservations_at_hypothetical_balance": capacity_with_wallet,
        },
    }


def historical(data, wallet=None, concurrent=1):
    if data.get("schema") != "flop-capital-history-v1" or not isinstance(data.get("extrinsics"), list) or not data["extrinsics"]:
        raise ValueError("expected versioned historical evidence")
    if type(concurrent) is not int or not 1 <= concurrent <= 1000:
        raise ValueError("invalid concurrency")
    anchor = data.get("anchor") or {}
    return {"mode": "HISTORICAL_EVIDENCE", "genesis": hash_token(data.get("genesis")),
            "anchor": {"block_hash":hash_token(anchor.get("block_hash")),
                       "metadata_sha256":token(anchor.get("metadata_sha256"), r"[0-9a-f]{64}")},
            "verification_scope": "ARITHMETIC_AND_CONSISTENCY_OF_SUPPLIED_EVIDENCE",
            "automatic_purchase": False, "hard_all_in_cap_verified": False,
            "extrinsics": [historic_case(row, wallet, concurrent) for row in data["extrinsics"]]}


def offer(report, concurrent=1):
    if type(concurrent) is not int or not 1 <= concurrent <= 1000:
        raise ValueError("invalid concurrency")
    baseline = [entry for entry in report["reports"] if entry["relative_multiplier_ppm"] == 1000000]
    if len(baseline) != 1:
        raise ValueError("requires one unscaled reference report")
    entry = baseline[0]
    fee_references = {}
    for leg in preflight.FEE_FIELDS:
        item = (entry.get("fee_provenance") or {}).get(leg)
        if item is None:
            fee_references[leg] = None
            continue
        preflight.fee_estimate(item, 1000000)
        fee_references[leg] = {key:(render(optional(value)) if key.endswith("_planck") else value)
                              for key,value in item.items()}
    escrow = amount(entry["escrow_locked_planck"])
    spend = amount(entry["proposed_spend_planck"])
    balances = {party:optional(entry.get(f"{party}_actual_budget_planck")) for party in ("agent", "miner")}
    recalculated = preflight.estimate(escrow, spend, fee_references, balances["agent"], balances["miner"])

    def checked_reference(branch, key):
        reported = optional(entry[branch][key])
        reproduced = optional(recalculated[branch][key])
        if None in (reported, reproduced):
            return None
        if reported != reproduced:
            raise ValueError("saved fee references do not reconcile")
        return reproduced

    reference = {}
    for party, key in (("agent", "agent_initial_liquidity"), ("miner", "miner_fee_reserve")):
        ok = checked_reference("success", key)
        fail = checked_reference("timeout", key)
        envelope = None if None in (ok, fail) else max(ok, fail)
        balance = balances[party]
        reference[party] = {
            "success_reference_planck": render(ok), "timeout_reference_planck": render(fail),
            "balance_from_snapshot_or_assumption_planck": render(balance),
            "reference_liquidity_planck": render(envelope),
            "reference_shortfall_planck": render(gap(envelope, balance)),
            "parallel_reference_planck": render(envelope * concurrent if envelope is not None else None),
            "status": "ESTIMATE_UNAVAILABLE" if envelope is None else "REFERENCE_ONLY",
        }
    runtime = report.get("runtime")
    head = report.get("finalized_height")
    return {"mode": "OFFER_REFERENCE", "input_source": token(report.get("source"),r"[A-Z0-9_]{1,100}"),
            "runtime": amount(str(runtime)) if runtime is not None else None,
            "finalized_height": render(optional(str(head))) if head is not None else None,
            "genesis": hash_token(report.get("genesis")),
            "proposed_spend_planck": render(spend), "modeled_escrow_planck": render(escrow),
            "fee_references": fee_references,
            "actual_withdrawal_planck": None, "actual_charged_planck": None, "actual_refund_planck": None,
            "verified_minimum_admission_balance_planck": None, "parallel_sessions": concurrent,
            "reference": reference, "automatic_purchase": False, "hard_all_in_cap_verified": False}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    history = sub.add_parser("historical", help="verify a normalized finalized evidence file")
    history.add_argument("--input", type=Path, default=FIXTURE)
    history.add_argument("--wallet-planck")
    estimate = sub.add_parser("offer", help="explain the estimates in a saved preflight report")
    estimate.add_argument("--input", type=Path)
    live = sub.add_parser("offer-live", help="read official signed offers and chain references")
    for flag in ("request", "node", "node-project", "official-cli"):
        live.add_argument("--" + flag, type=Path, required=True)
    live.add_argument("--spend-planck", required=True)
    for command in (history, estimate, live):
        command.add_argument("--sessions", type=int, default=1)
    args = cli.parse_args()
    try:
        if args.command == "historical":
            result = historical(json.loads(args.input.read_bytes()), optional(args.wallet_planck), args.sessions)
        elif args.command == "offer-live":
            result = offer(preflight.live(args), args.sessions)
        else:
            result = offer(json.loads(args.input.read_bytes()) if args.input else preflight.demo(), args.sessions)
        print(json.dumps(result, indent=2))
    except (ValueError, KeyError, TypeError, OSError, AttributeError) as error:
        cli.exit(2, f"Capital diagnostic could not read the supplied input ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
