"""Read-only two-sided FLOP session funding estimate. Contains no transaction sender."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import phase8_connector as official

UNIT = 10**18
FEE_FIELDS = ("agent_open", "agent_cooperative", "agent_timeout", "miner_evidence",
              "miner_cooperative", "miner_failed_path")


def fee_estimate(reference, multiplier_ppm):
    """Scale the explicitly variable component only. Unknown components stay unknown."""
    if reference is None:
        return None
    if not isinstance(reference, dict) or set(reference) not in ({"fixed_planck","variable_planck","basis"},
            {"total_planck","basis"}):
        raise ValueError("a fee requires an all-in reference or a documented component split")
    if reference["basis"] not in {"OFFICIAL_RPC_REFERENCE", "FINALIZED_PAYMENT", "ASSUMPTION"}:
        raise ValueError("unknown fee provenance")
    if "total_planck" in reference:
        return official.amount(reference["total_planck"]) if multiplier_ppm == 1000000 else None
    return official.amount(reference["fixed_planck"]) + (
        official.amount(reference["variable_planck"]) * multiplier_ppm + 999999) // 1000000


def estimate(escrow, spend, fees, agent, miner, multiplier_ppm=1000000, *, voucher_conditions=None):
    if not isinstance(multiplier_ppm, int) or not 0 < multiplier_ppm <= 100000000:
        raise ValueError("invalid relative multiplier in ppm")
    if spend > escrow or spend < 0 or escrow <= 0 or set(fees) != set(FEE_FIELDS):
        raise ValueError("inconsistent principal or fee legs")
    def add(*legs, principal=0):
        nums = [fee_estimate(fees[leg], multiplier_ppm) for leg in legs]
        return str(principal + sum(nums)) if None not in nums else None

    successful = {
        "agent_initial_liquidity":add("agent_open", "agent_cooperative", principal=escrow),
        "agent_outlay":add("agent_open", "agent_cooperative", principal=spend),
        "miner_fee_reserve":add("miner_evidence", "miner_cooperative"),
    }
    recovery = {
        "agent_initial_liquidity":add("agent_open", "agent_timeout", principal=escrow),
        "agent_network_fees_excluding_principal":add("agent_open", "agent_timeout"),
        "miner_fee_reserve":add("miner_evidence", "miner_failed_path"),
        "refund_requires_finalized_receipt":True,
    }
    def budget(balance, *amounts):
        if balance is None or None in amounts:
            return "UNKNOWN"
        return "ESTIMATE_FITS" if balance >= max(map(int, amounts)) else "ESTIMATE_EXCEEDS_BALANCE"

    conditions = voucher_conditions or {}
    return {"relative_multiplier_ppm":multiplier_ppm, "escrow_locked_planck":str(escrow),
            "proposed_spend_planck":str(spend), "success":successful, "timeout":recovery,
            "agent_budget":budget(agent, successful["agent_initial_liquidity"], recovery["agent_initial_liquidity"]),
            "miner_budget":budget(miner, successful["miner_fee_reserve"], recovery["miner_fee_reserve"]),
            "agent_actual_budget_planck":str(agent) if agent is not None else None,
            "miner_actual_budget_planck":str(miner) if miner is not None else None,
            "voucher_conditions":conditions | {"settled_extrinsic_and_matching_voucher_receipt_required":True,
              "refill_amount_threshold_met_in_scenario":spend >= UNIT//2, "voucher_earned":False},
            "fee_provenance":fees, "hard_all_in_cap_verified":False, "automatic_purchase":False,
            "status":"READ_ONLY_ESTIMATE_MANUAL_REVIEW"}


def demo():
    fees = {leg:{"fixed_planck":"1000000000000000","variable_planck":"70000000000000000","basis":"ASSUMPTION"}
            for leg in FEE_FIELDS}
    return {"source":"OFFLINE_ASSUMPTIONS_NO_SIGNED_OFFER", "reports":[
        estimate(UNIT//2, UNIT//2, fees, UNIT, UNIT//4, m) for m in (500000,1000000,5000000)]}


def live(args):
    request = official.checked_request(official.read_json(args.request))
    offers = official.read_offers(args.node, args.official_cli, request)
    head = official.call_chain(args.node, args.node_project, request, "snapshot",
                               offer_height=offers["finalizedBlock"], quote_reference_fees=True)
    validated = official.preflight(request, head, offers)
    if not validated["verified_signed_candidate_offers"]:
        raise official.Refused("no_matching_verified_offer")
    legs = {key:None for key in FEE_FIELDS}
    for key, leg in (("agent_open","open"), ("agent_timeout","timeout"), ("agent_cooperative","settle")):
        legs[key] = {"total_planck":head["reference_fee_quotes"][leg]["quoted_network_fee_planck"],
                     "basis":"OFFICIAL_RPC_REFERENCE"}
    available = official.amount(validated["wallet_spendable_upper_planck"])
    miner_available = official.amount(head["miner_spendable_planck"]) if head.get("miner_spendable_planck") else None
    escrow = official.amount(request["escrow_planck"])
    return {"source":"PINNED_CLI_OFFER_AND_FINALIZED_CHAIN", "finalized_height":head["height"],
            "genesis":head["genesis"], "runtime":head["runtime"], "fee_multiplier_raw":head.get("fee_multiplier_raw"),
            "offers":validated["verified_signed_candidate_offers"], "admission_checked":False,
            "reports":[estimate(escrow, official.amount(args.spend_planck), legs, available, miner_available, m,
                voucher_conditions={"wallet_differs_from_miner":head["wallet_key"] != head["miner_key"],
                                    "economic_independence":"UNVERIFIED",
                                    "after_scoring_start":official.amount(head["height"])>=448897})
                for m in (500000,1000000,2000000)]}


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("demo")
    command = commands.add_parser("live")
    for flag in ("request", "node", "node-project", "official-cli"):
        command.add_argument("--"+flag, type=Path, required=True)
    command.add_argument("--spend-planck", required=True)
    args = cli.parse_args()
    try:
        print(json.dumps(demo() if args.command == "demo" else live(args), indent=2))
    except (ValueError, KeyError, OSError) as error:
        cli.exit(2, f"Read-only preflight could not verify its inputs ({type(error).__name__}).\n")


if __name__ == "__main__":
    main()
