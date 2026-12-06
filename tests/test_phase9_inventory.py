import sqlite3

import pytest

from reliability_lab.phase9_inventory import SCHEMA, JobConflict, make_workflow, run_job


def batch(description="Nikon A100 中古カメラ。傷があります。"):
    return {"schema":SCHEMA,"job_id":"batch-01","mode":"inventory",
            "items":[{"id":"one","description":description,"local_processing_approved":True}]}


def test_inventory_job_is_atomic_and_idempotent(tmp_path):
    db = tmp_path/"ledger.sqlite"
    result = run_job(db, batch())
    assert result["items"][0]["structured"]["model"] == "A100"
    assert "Used" in result["items"][0]["english_facts_draft"]
    assert run_job(db,batch()) == result
    with pytest.raises(JobConflict):
        run_job(db,batch("Nikon A100 中古カメラ。"))
    with pytest.raises(ValueError,match="contact"):
        run_job(db,{**batch("test@example.com"),"job_id":"bad"})
    with sqlite3.connect(db) as reader:
        assert reader.execute("SELECT count(*) FROM inventory_job").fetchone()[0] == 1


def test_workflow_has_only_a_literal_local_target(tmp_path):
    p=tmp_path/"inventory.json"
    p.write_text("{}")
    flow=make_workflow(p,8765)
    assert not flow["active"]
    assert [n["parameters"]["url"] for n in flow["nodes"] if "url" in n["parameters"]] == ["http://127.0.0.1:8765/v1/jobs"]
