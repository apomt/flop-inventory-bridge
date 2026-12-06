from reliability_lab.inventory_extract import extract
from reliability_lab.session_preflight import FEE_FIELDS, UNIT, estimate, fee_estimate
from scripts.evaluate_inventory import evaluate


def test_frozen_independent_cases_and_source_evidence():
    report = evaluate()
    assert report["independent_cases"] == 34
    for field in ("brand", "condition", "model"):
        assert report["independent_fields_correct"]["phase10"][field] > report["independent_fields_correct"]["phase9"][field]
    facts, evidence, reasons = extract("品名：ケース。対応機種：KP-31。使用歴不明。")
    assert facts["model"] is None and facts["brand"] is None and facts["condition"] == "unverified"
    assert not evidence and "model_unconfirmed" in reasons


def test_preflight_distinguishes_liquidity_and_unverified_recovery():
    fees = {key:{"total_planck":str(UNIT//10), "basis":"ASSUMPTION"} for key in FEE_FIELDS}
    fees["miner_failed_path"] = None
    result = estimate(UNIT, UNIT//2, fees, 2*UNIT, UNIT)
    assert result["success"]["agent_initial_liquidity"] == "1200000000000000000"
    assert result["success"]["agent_outlay"] == "700000000000000000"
    assert result["miner_budget"] == "UNKNOWN"
    assert result["automatic_purchase"] is False and result["hard_all_in_cap_verified"] is False
    assert result["voucher_conditions"]["voucher_earned"] is False
    assert fee_estimate(fees["agent_open"], 2000000) is None


def test_negative_defect_is_not_emitted_as_a_listed_defect():
    for source in ("中古です。傷はありません。", "Used tray with no dents.", "使用済みです。汚れなし。"):
        facts, witnesses, _ = extract(source)
        assert facts["defect"] == "none" and "defect" not in witnesses
    facts, witnesses, _ = extract("傷なし。側面に汚れあり。")
    assert facts["defect"] == "stain" and witnesses["defect"]["text"] == "汚れ"
