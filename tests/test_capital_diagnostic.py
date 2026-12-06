import json
from copy import deepcopy

import pytest

from reliability_lab.capital_diagnostic import FIXTURE, historical, offer
from reliability_lab import session_preflight


def test_fixed_rpc_case_separates_tip_cap_and_observed_cash_flow():
    out = historical(json.loads(FIXTURE.read_bytes()), 250 * 10**18, 2)
    assert not out["automatic_purchase"]
    assert out["extrinsics"][0]["rpc_total_planck"] == "344967166065216874340"
    assert out["extrinsics"][0]["rpc_components"]["rpc_tip_planck"] is None
    assert out["extrinsics"][0]["withdrawal_event_planck"] == "345641166065216874340"
    assert out["extrinsics"][0]["return_credit_event_planck"] == "344955166065216874340"
    for row in out["extrinsics"]:
        assert row["signed_tip_matches_event"] is True
        assert row["fee_event_tip_planck"] == "674000000000000000"
        assert row["observed_charged_inclusion_planck"] == "12000000000000000"
        assert row["charged_inclusion_matches_metadata_cap"] is True
        assert row["system_weight_matches_declared_plus_base"] is True
        assert row["observed_principal_deposit_planck"] is None
        assert row["verified_minimum_admission_balance_planck"] is None
        assert row["reference"]["maximum_parallel_fee_reservations_at_hypothetical_balance"] == 0


def test_conflicting_or_ambiguous_receipt_suppresses_reserve():
    fixture = json.loads(FIXTURE.read_bytes())
    fixture["extrinsics"][0]["decoded_signed_tip_planck"] = "0"
    fixture["extrinsics"][1]["payer_balance_events"].append(fixture["extrinsics"][1]["payer_balance_events"][1])
    first, second = historical(fixture, 0, 2)["extrinsics"]
    assert first["status"] == "CONFLICTING_EVIDENCE"
    assert second["status"] == "INCOMPLETE_EVIDENCE"
    assert second["return_credit_event_planck"] is None
    assert all(row["reference"]["gross_fee_parallel_reserve_planck"] is None for row in (first, second))


def test_invalid_rpc_total_or_reversed_credit_are_conflicts():
    fixture = json.loads(FIXTURE.read_bytes())
    fixture["extrinsics"][0]["rpc_reported_total_planck"] = "1"
    fixture["extrinsics"][1]["payer_balance_events"][0]["event_index"] = 30
    assert all(row["status"] == "CONFLICTING_EVIDENCE" for row in historical(fixture)["extrinsics"])


def test_offer_missing_branch_stays_unknown_and_preserves_no_actuals():
    report = deepcopy(session_preflight.demo())
    report["reports"][1]["timeout"]["miner_fee_reserve"] = None
    result = offer(report, 3)
    assert result["reference"]["miner"]["status"] == "ESTIMATE_UNAVAILABLE"
    assert result["reference"]["miner"]["reference_shortfall_planck"] is None
    assert result["reference"]["agent"]["parallel_reference_planck"] == "1926000000000000000"
    assert result["actual_charged_planck"] is None and result["actual_refund_planck"] is None
    assert not result["automatic_purchase"] and not result["hard_all_in_cap_verified"]


def test_saved_reference_cannot_override_escrow_or_fees():
    report = deepcopy(session_preflight.demo())
    report["reports"][1]["timeout"]["agent_initial_liquidity"] = "0"
    with pytest.raises(ValueError, match="do not reconcile"):
        offer(report)
