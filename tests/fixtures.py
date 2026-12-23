"""Private acceptance fixture setup/cleanup. Do not use outside run_acceptance."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import frappe
from frappe.utils import now_datetime

MANAGER="tg-test-manager@example.invalid"
LIMITED="tg-test-limited@example.invalid"
BOT="TG-SYNTHETIC"
RECIPIENT="tg-test-recipient"
FIXED=(("User",MANAGER),("User",LIMITED),("Telegram Settings",BOT),("Telegram User Settings",RECIPIENT))
WATCH=("Telegram Settings","Telegram User Settings","Telegram Notification","Telegram Outbox","Email Queue","Extra Notification Log")

def snapshot():
    result={}
    for dt in WATCH:
        rows=frappe.get_all(dt, fields=["name","modified"], order_by="name")
        result[dt]={"count":len(rows),"hash":hashlib.sha256(json.dumps(rows,default=str,sort_keys=True).encode()).hexdigest()}
    return result

def insert(dt,name,**fields):
    d=frappe.get_doc(dict(doctype=dt,**fields))
    d.name=name
    d.db_insert()
    return d

def setup(manifest):
    for dt,name in FIXED:
        if frappe.db.exists(dt,name):
            raise RuntimeError("Reserved test fixture already exists; no changes made")
    if frappe.db.exists("Telegram Outbox",{"recipient":RECIPIENT}):
        raise RuntimeError("Reserved test outbox rows already exist")
    manifest.write_text(json.dumps(snapshot(),indent=2))
    for user,roles in ((MANAGER,("System Manager","Purchase Manager","Purchase User")), (LIMITED,("Purchase User",))):
        insert("User",user,email=user,first_name="Synthetic acceptance",enabled=1,user_type="System User",send_welcome_email=0)
        for i,role in enumerate(roles,1):
            insert("Has Role",frappe.generate_hash(length=16),parent=user,parentfield="roles",parenttype="User",idx=i,role=role)
    # No real bot token, no welcome mail, no hooks, no password.
    insert("Telegram Settings",BOT,settings_name=BOT,bot_name="synthetic_bot")
    insert("Telegram User Settings",RECIPIENT,party="User",telegram_user=MANAGER,telegram_settings=BOT,telegram_chat_id="123456",verified_user=MANAGER,verified_at=now_datetime(),is_group_chat=0)
    frappe.db.commit()
    print("SYNTHETIC_FIXTURES_READY",flush=True)

def cleanup(manifest,runid):
    if not manifest.exists():
        print("No fixture transaction started")
        return
    frappe.db.rollback()
    # Restrict cleanup to reserved identities or this exact random run prefix.
    frappe.db.delete("Telegram Outbox",{"recipient":RECIPIENT})
    for dt,prefix in (("Telegram Outbox","TG-TEST-"),("Telegram User Settings","TG-C3-TEST-")):
        frappe.db.delete(dt,{"name":["like",prefix+runid+"-%"]})
    frappe.db.delete("Telegram Notification",{"name":"TG-RULE-"+runid})
    frappe.db.delete("ToDo",{"name":"TG-C2-"+runid})
    frappe.db.delete("ToDo",{"name":"TG-RULE-"+runid})
    for dt,name in reversed(FIXED):
        if dt=="User":
            frappe.db.delete("Has Role",{"parent":name,"parenttype":"User"})
        frappe.db.delete(dt,{"name":name})
    frappe.db.commit()
    for user in (MANAGER,LIMITED):
        frappe.clear_cache(user=user)
    baseline=json.loads(manifest.read_text())
    after=snapshot()
    assert baseline==after, "Non-fixture table changed during acceptance (see table names in baseline)"
    for dt,name in FIXED:
        assert not frappe.db.exists(dt,name)
    print("FIXTURES_REMOVED_AND_PRODUCTION_SNAPSHOT_UNCHANGED",flush=True)

def main():
    mode,manifest,runid=sys.argv[1:]
    assert re.fullmatch(r"[a-f0-9]{32}",runid)
    assert os.environ.get("TG_TEST_GUARD_ACTIVE")=="1"
    frappe.init(site=os.environ["TG_TEST_SITE"],sites_path=".")
    try:
        assert frappe.conf.maintenance_mode and frappe.conf.pause_scheduler
        frappe.connect()
        frappe.set_user("Administrator")
        frappe.flags.in_patch=True
        if mode=="setup": setup(Path(manifest))
        elif mode=="cleanup": cleanup(Path(manifest),runid)
        else: raise ValueError("Invalid fixture operation")
    finally:
        if frappe.db: frappe.db.rollback()
        frappe.destroy()

if __name__=="__main__": main()
