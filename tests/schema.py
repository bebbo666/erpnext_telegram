import os
import socket
import frappe
from erpnext_telegram_integration.acceptance import run
from erpnext_telegram_integration import outbox, update_consumer
assert os.environ.get("TG_TEST_GUARD_ACTIVE")=="1"
try:
    socket.getaddrinfo("api.telegram.org",443)
except PermissionError: pass
else: raise AssertionError("External DNS guard failed")
run()
assert not frappe.get_meta("Telegram Outbox").get_field("payload").in_list_view
assert frappe.get_meta("Telegram Outbox").get_field("payload").permlevel==1
jobs=frappe.get_hooks("scheduler_events").get("cron",{}).get("* * * * *",[])
assert "erpnext_telegram_integration.outbox.dispatch" in jobs
assert "erpnext_telegram_integration.update_consumer.poll" in jobs
assert outbox.process not in frappe.whitelisted
assert update_consumer.poll not in frappe.whitelisted
print("SCHEMA_NETWORK_GUARD_PASS")
