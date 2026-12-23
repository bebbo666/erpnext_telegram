#!/usr/bin/env python3
"""Continue after suite failures; independent processes, timeouts, JSON/JUnit and cleanup."""
import argparse
import json
import os
from pathlib import Path
import runpy
import signal
import subprocess
import sys
import time
import uuid
from xml.etree.ElementTree import Element, SubElement, ElementTree

OWN=Path(__file__).resolve().parent
LEGACY=["regression_v1601","security_v1601","security_c2_smoke","security_sandbox_fields","security_final_transactions","security_final_fields","security_c3_1","security_c3_2","security_c3_integration","security_c3_final"]
OWN_SUITES=["schema","outbox_smoke","outbox_unit","update_consumer_unit","outbox_database","api_database","rule_database","consumer_database"]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bench",required=True)
    p.add_argument("--site",required=True)
    p.add_argument("--output",required=True)
    p.add_argument("--maintenance-confirmed",action="store_true")
    p.add_argument("--child")
    p.add_argument("--timeout",type=int,default=300)
    a=p.parse_args()
    bench=Path(a.bench).resolve()
    site_dir=bench/"sites"/a.site
    if not a.maintenance_confirmed or not site_dir.is_dir() or "/" in a.site:
        p.error("Use a real site in confirmed maintenance, with web and workers stopped")
    conf=json.loads((site_dir/"site_config.json").read_text())
    if any(conf.get(k) not in (True,1,"1") for k in ("maintenance_mode","pause_scheduler")):
        p.error("Maintenance mode and pause_scheduler must both be active")
    if a.child:
        if os.environ.get("TG_TEST_GUARD_ACTIVE")!="1":
            raise RuntimeError("Network guard not active")
        import frappe
        frappe.init(site=a.site,sites_path=".")
        try:
            frappe.connect()
            frappe.set_user("Administrator")
            runpy.run_path(a.child,run_name="__main__")
        finally:
            if frappe.db: frappe.db.rollback()
            frappe.destroy()
        return 0
    out=Path(a.output).resolve()
    out.mkdir(parents=True,exist_ok=False)
    os.chmod(out,0o700)
    runid=uuid.uuid4().hex
    env=dict(os.environ,TG_TEST_SITE=a.site,TG_TEST_RUN_ID=runid,TG_TEST_NETWORK_GUARD="1",
             PYTHONPATH=str(OWN/"network_guard")+os.pathsep+str(OWN/"legacy")+os.pathsep+os.environ.get("PYTHONPATH",""))
    env.pop("TG_TEST_GUARD_ACTIVE",None)
    results=[]
    xml=Element("testsuite",name="telegram")
    manifest=out/"fixture-baseline.json"
    interrupted=False
    def report():
        (out/"results.json").write_text(json.dumps(results,indent=2))
        summary={k:sum(r["status"]==k for r in results) for k in ("PASS","FAIL","ERROR","TIMEOUT","BLOCKED")}
        xml.set("tests",str(len(results)))
        xml.set("failures",str(summary["FAIL"]))
        xml.set("errors",str(summary["ERROR"]+summary["TIMEOUT"]))
        xml.set("skipped",str(summary["BLOCKED"]))
        ElementTree(xml).write(out/"junit.xml",encoding="utf-8",xml_declaration=True)
        (out/"summary.json").write_text(json.dumps(summary,indent=2))
        return summary
    def record(name,status,elapsed,code):
        results.append(dict(suite=name,status=status,exit_code=code,seconds=round(elapsed,3)))
        case=SubElement(xml,"testcase",name=name,time=str(round(elapsed,3)))
        if status=="BLOCKED": SubElement(case,"skipped",message=status)
        elif status!="PASS": SubElement(case,"failure" if status=="FAIL" else "error",message=status)
        report()
        print(name,status,flush=True)
    def run(name,cmd):
        nonlocal interrupted
        start=time.monotonic(); status="ERROR"; code=None; proc=None
        with (out/(name+".log")).open("w") as log:
            try:
                proc=subprocess.Popen(cmd,cwd=bench/"sites",env=env,stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
                code=proc.wait(timeout=a.timeout)
                status="PASS" if code==0 else "FAIL"
            except subprocess.TimeoutExpired:
                status="TIMEOUT"
            except KeyboardInterrupt:
                interrupted=True
                print("Interrupted",file=log)
            except Exception as exc:
                print(type(exc).__name__,str(exc),file=log)
            finally:
                # A failed suite may have left descendant processes behind.
                if proc is not None:
                    try: os.killpg(proc.pid,signal.SIGKILL)
                    except ProcessLookupError: pass
                    proc.wait()
        record(name,status,time.monotonic()-start,code)
        return status=="PASS"
    def fixture(mode):
        return run("fixtures_"+mode,[sys.executable,str(OWN/"fixtures.py"),mode,str(manifest),runid])
    def command(path,context):
        return [sys.executable,str(OWN/"run_acceptance.py"),"--bench",str(bench),"--site",a.site,"--output",a.output,
                "--maintenance-confirmed","--child",str(path)] if context else [sys.executable,str(path)]
    suites=[(OWN/"legacy"/(n+".py"),n in LEGACY[:2]) for n in LEGACY]+[(OWN/(n+".py"),True) for n in OWN_SUITES]
    try:
        ready=fixture("setup")
        for path,context in suites:
            if ready and not interrupted: run(path.stem,command(path,context))
            else: record(path.stem,"BLOCKED",0,None)
    finally:
        fixture("cleanup")
    summary=report()
    complete=not interrupted and all(r["status"]=="PASS" for r in results) and len(results)==len(suites)+2
    (out/"verdict.json").write_text(json.dumps({"passed":complete,"run_id":runid,"suites":len(suites),"summary":summary},indent=2))
    print("REPORT:",out,flush=True)
    print("TELEGRAM_V1610_ACCEPTANCE_PASS" if complete else "TELEGRAM_V1610_ACCEPTANCE_REVIEW_REQUIRED",flush=True)
    return 0 if complete else 1

if __name__=="__main__": sys.exit(main())
