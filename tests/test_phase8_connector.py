from pathlib import Path
import json

import pytest

from reliability_lab import phase8_connector as connector


@pytest.fixture()
def local_request():
    item = connector.read_json(Path("reliability_lab/fixtures/phase8-connector-item.json"))
    return connector.make_request(item, "local-1", "5" * 48, "6" * 48, "0x" + "a" * 64,
                                  2, "500000000000000000", "1000000000000000000")


def test_reviewed_request_rejects_pii_and_packet_changes(local_request):
    assert connector.checked_request(local_request) == local_request
    with pytest.raises(connector.Refused, match="fingerprint"):
        connector.checked_request({**local_request, "prompt": "changed"})
    original = local_request["listing"]
    with pytest.raises(connector.Refused, match="privacy"):
        connector.make_request({**original, "public_listing": "foo@example.com"}, "local-1", "5" * 48, "6" * 48,
                               "0x" + "a" * 64, 2, "500000000000000000", "1000000000000000000")


def test_signed_offer_headroom_is_not_a_transaction_fee_bound(local_request):
    offer = {"miner": local_request["miner"], "modelHash": local_request["model_hash"], "precision": 2,
             "minEscrow": "500000000000000000", "expiry": "190", "nonce": "4000", "maxDuration": "900"}
    seen = {"finalizedHash": "0x" + "b" * 64, "finalizedBlock": "100", "indexerUrl": connector.MAILBOX,
            "offers": [{"offer": offer}]}
    head = {"genesis": connector.GENESIS, "runtime": connector.RUNTIME, "height": "104",
            "offer_block_hash": seen["finalizedHash"], "wallet_key": "wallet", "miner_key": "miner",
            "free_planck": "2200000000000000000", "frozen_planck": "1000000000000000000",
            "minimum_balance_planck": "1000000000000000"}
    value = connector.preflight(local_request, head, seen)
    assert value["verified_signed_candidate_offers"][0]["nonce"] == "4000"
    assert value["available_fee_headroom_planck"] == "500000000000000000"
    assert value["ready_to_pay"] is False and value["automatic_spend_enabled"] is False
    with pytest.raises(connector.Refused, match="stale"):
        connector.preflight(local_request, {**head, "height": "131"}, seen)
    with pytest.raises(connector.Refused, match="runtime"):
        connector.preflight(local_request, {**head, "runtime": connector.RUNTIME + 1}, seen)


def test_finalized_proof_and_output_are_required_independently(local_request):
    proof = {"genesis": connector.GENESIS, "runtime": connector.RUNTIME, "source": connector.RPC,
             "canonical_finalized": True, "offer_only": True, "model_hash": local_request["model_hash"],
             "escrow_planck": local_request["escrow_planck"], "owner_open_fee_planck": "12300000000000000",
             "owner_terminal_fee_planck": "10000000000000000", "channel": "ch", "terminal_tx": "tx", "kind": "SETTLED"}
    model_json = {"model_number": "EX-10", "condition": "動作確認済み", "defects": "小さな擦り傷あり"}
    cli = {"channel": "ch", "settle_tx": "tx", "reply": json.dumps(model_json), "verified_turns": 1, "finish_reason": "stop"}
    output = connector.reconcile_result(local_request, proof, cli)
    assert output["listing_draft"] == model_json and output["posthoc_cap_breached"] is False
    assert connector.reconcile_result(local_request, {**proof, "owner_open_fee_planck": "500000000000000001"}, cli)["posthoc_cap_breached"]
    assert connector.reconcile_result(local_request, proof, {**cli, "finish_reason": "length"})["listing_draft"] is None
    assert connector.reconcile_result(local_request, proof, {**cli, "reply": json.dumps({**model_json, "condition": "新品"})})["listing_draft"] is None
    assert connector.reconcile_result(local_request, {**proof, "kind": "TIMED_OUT"}, None)["status"] == "FINALIZED_TIMEOUT_REFUND"
    with pytest.raises(connector.Refused, match="verified_finalized"):
        connector.reconcile_result(local_request, {**proof, "canonical_finalized": False}, cli)
    with pytest.raises(connector.Refused, match="match_chain_receipt"):
        connector.reconcile_result(local_request, proof, {**cli, "settle_tx": "wrong"})


def test_reject_unpinned_cli_before_spawn(tmp_path, local_request):
    entry = tmp_path / "cli.js"
    entry.write_text("unreviewed local executable", encoding="utf8")
    with pytest.raises(connector.Refused, match="artifact_hash"):
        connector.read_offers(tmp_path / "nonexistent-node", entry, local_request)
