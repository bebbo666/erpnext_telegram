"""Actual rule outbox enqueue/dispatch with synthetic documents and mocked transport."""
import os
from unittest.mock import patch, AsyncMock
import frappe
from erpnext_telegram_integration import outbox as o

name="TG-RULE-"+os.environ["TG_TEST_RUN_ID"]
recipient="tg-test-recipient"
def insert(dt,**fields):
    d=frappe.get_doc(dict(doctype=dt,**fields))
    d.name=name
    d.db_insert()
    return frappe.get_doc(dt,name)

def main():
    doc=insert("ToDo",description="Synthetic rule message",status="Open",priority="Medium",
               allocated_to="tg-test-manager@example.invalid")
    rule=insert("Telegram Notification",document_type="ToDo",event="New",channel="Telegram",
                enabled=1,subject="Test",message="{{ doc.description }}",telegram_user=recipient,
                attach_print=0,dynamic_recipients=0,is_standard=0)
    assert rule.send_a_telegram_msg(doc,{})==1
    assert rule.send_a_telegram_msg(doc,{})==1
    rows=frappe.get_all(o.DT,filters={"recipient":recipient},pluck="name")
    assert len(rows)==1
    frappe.db.commit()
    with patch.object(o.settings,"bot_token",return_value="synthetic"), patch.object(o.settings,"_deliver",new_callable=AsyncMock) as send, patch.object(o,"record_rule_success") as success:
        o.process(rows[0])
        assert send.await_count==1
        assert "Synthetic rule message" in send.await_args.args[2]
        success.assert_called_once()
    assert frappe.db.get_value(o.DT,rows[0],"status")=="Sent"
    print("RULE_DATABASE_PASS")

try:
    main()
finally:
    frappe.db.rollback()
    frappe.db.delete(o.DT,{"recipient":recipient})
    frappe.db.delete("Telegram Notification",{"name":name})
    frappe.db.delete("ToDo",{"name":name})
    frappe.db.commit()
