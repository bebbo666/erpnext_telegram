"""Actual transactional API inserts, duplicate and conflict detection, mocked send."""
import os
from unittest.mock import patch, AsyncMock
import frappe
from erpnext_telegram_integration import outbox as o
from erpnext_telegram_integration.api import notify_user

user="tg-test-manager@example.invalid"
key="acceptance-"+os.environ["TG_TEST_RUN_ID"]
assert notify_user not in frappe.whitelisted
first=notify_user(user,"Synthetic status",idempotency_key=key)
assert len(first)==1
assert notify_user(user,"Synthetic status",idempotency_key=key)==first
try:
    notify_user(user,"Another message",idempotency_key=key)
except ValueError: pass
else: raise AssertionError("Idempotency conflict accepted")
frappe.db.rollback()
assert not frappe.db.exists(o.DT,first[0])
first=notify_user(user,"Synthetic status",idempotency_key=key)
frappe.db.commit()
try:
    with patch.object(o.settings,"bot_token",return_value="synthetic"), patch.object(o.settings,"_deliver",new_callable=AsyncMock) as send:
        o.process(first[0])
        o.process(first[0])
        assert send.await_count==1
    row=frappe.get_doc(o.DT,first[0])
    assert row.status=="Sent" and row.attempts==1 and not row.payload
    print("API_DATABASE_PASS")
finally:
    frappe.db.rollback()
    frappe.db.delete(o.DT,{"name":first[0]})
    frappe.db.commit()
