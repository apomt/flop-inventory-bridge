"""Verify the inventory workflow with a disposable, loopback n8n CLI profile."""
from __future__ import annotations

import argparse
from contextlib import closing
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
from time import monotonic, sleep

from reliability_lab import benchmark_phase2 as bench
from reliability_lab.phase9_inventory import SCHEMA, decode, make_workflow, write_new


def run(args):
    work = args.scratch.resolve()
    work.mkdir(parents=True, exist_ok=False)
    samples = work/"inputs"
    samples.mkdir()
    profile = work/"profile"
    profile.mkdir()
    journal = work/"jobs.sqlite"
    root = args.image_root.resolve() if args.image_root else None

    def visible(path):
        return "/"+path.relative_to(root).as_posix() if root else str(path)

    if root:
        work.relative_to(root)
        os.chown(profile, 1000, 1000)
    pod = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "SystemRoot", "WINDIR", "COMSPEC", "PATHEXT", "USERPROFILE") if k in os.environ}
    pod.update({"N8N_USER_FOLDER":visible(profile), "N8N_DIAGNOSTICS_ENABLED":"false", "N8N_VERSION_NOTIFICATIONS_ENABLED":"false",
                "N8N_TEMPLATES_ENABLED":"false", "N8N_HOST":"127.0.0.1", "N8N_RESTRICT_FILE_ACCESS_TO":visible(samples),
                "N8N_LOG_LEVEL":"warn", "DB_TYPE":"sqlite", "TEMP":visible(profile), "TMP":visible(profile),
                "N8N_RUNNERS_ENABLED":"false"})
    node = ["chroot","--userspec=1000:1000",str(root),str(args.node),str(args.entry)] if root else [str(args.node),str(args.entry)]

    def cli(*values, allow_failure=False):
        result = subprocess.run([*node,*values], cwd=work, env=pod, capture_output=True, timeout=220)
        with (work/"n8n-cli.log").open("ab") as log:
            log.write(result.stdout + result.stderr)
        if not allow_failure:
            result.check_returncode()
        return result

    with socket.socket() as port_check:
        port_check.bind(("127.0.0.1",0))
        port = port_check.getsockname()[1]
    fixtures = Path(bench.__file__).with_name("fixtures")
    demo = decode((fixtures/"phase9-inventory-sample.json").read_bytes())
    cases = bench.cases()
    requests = [{k: case[k] for k in ("id","task","prompt","keys")} for case in bench.requests(cases)]
    jobs = (demo, {"schema":SCHEMA,"job_id":"phase9-ec-benchmark","mode":"local_benchmark","items":requests})
    version = cli("--version").stdout.decode().strip().splitlines()[-1]
    service = subprocess.Popen([sys.executable, "-m", "reliability_lab.phase9_inventory", "serve",
                                "--port",str(port),"--journal",str(journal),"--allow-benchmark"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        stop = monotonic()+10
        while True:
            try:
                with socket.create_connection(("127.0.0.1",port),timeout=1):
                    break
            except OSError:
                if monotonic() > stop or service.poll() is not None:
                    raise RuntimeError("loopback inventory bridge did not start") from None
                sleep(.15)
        for i, body in enumerate(jobs):
            filename = samples/f"job-{i}.json"
            write_new(filename,body)
            workflow = make_workflow(filename,port)
            workflow["id"] = f"FlopPhase9Review{i:02d}"
            wf_file = work/f"workflow-{i}.json"
            write_new(wf_file,workflow)
            if root:
                workflow["nodes"][1]["parameters"]["fileSelector"] = visible(filename)
                wf_file.write_text(json.dumps(workflow),encoding="utf-8")
            cli("import:workflow",f"--input={visible(wf_file)}")
            cli("execute",f"--id={workflow['id']}","--rawOutput")
        cli("execute","--id=FlopPhase9Review00","--rawOutput")
        # Reuse an existing ID with changed content: n8n must fail the HTTP node and the original receipt remains.
        conflict = {**demo,"items":[{**demo["items"][0],"description":"Nikon A100 中古カメラ。"}]}
        (samples/"job-0.json").write_text(json.dumps(conflict,ensure_ascii=False),encoding="utf-8")
        rejected = cli("execute","--id=FlopPhase9Review00","--rawOutput",allow_failure=True)
        if not rejected.returncode or b"409" not in rejected.stdout+rejected.stderr:
            raise ValueError("workflow did not visibly stop on the journal conflict")
        with closing(sqlite3.connect(journal)) as db:
            stored = dict(db.execute("SELECT id,result FROM inventory_job"))
        if set(stored) != {j["job_id"] for j in jobs}:
            raise ValueError("unexpected number of jobs reached the isolated worker")
        demo_result = decode(stored[demo["job_id"]])
        bench_result = decode(stored[jobs[1]["job_id"]])
        guesses = {r["id"]:r["prediction"] for r in bench_result["items"]}
        if len(demo_result["items"])!=2 or len(guesses)!=len(cases) or any(r["automatic_purchase"] for r in (demo_result,bench_result)):
            raise ValueError("n8n returned incomplete results or an unsafe payment mode")
        write_new(work/"inventory-result.json",demo_result)
        write_new(work/"benchmark-verification.json",{"n8n_version":version,"n8n_executions":4,
            "benchmark_cases":len(cases),"persisted_jobs":len(stored),"idempotent_repeat":True,"conflicting_job_http":409,
            "metrics":bench.grade(cases,guesses),"network_paid_inference_count":0,"wallet_loaded":False})
        print(json.dumps({"n8n_version":version,"benchmark_cases":len(cases),"persisted_jobs":len(stored),"conflict":409}))
    finally:
        service.terminate()
        try:
            service.wait(timeout=5)
        except subprocess.TimeoutExpired:
            service.kill()
            service.wait(timeout=10)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("node","entry","scratch"):
        parser.add_argument(arg,type=Path)
    parser.add_argument("--image-root",type=Path)
    run(parser.parse_args())
