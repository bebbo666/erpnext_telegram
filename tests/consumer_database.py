"""Transactional consumer: candidate and offset advance together, rollback restores both."""
from types import SimpleNamespace as NS
from unittest.mock import patch, AsyncMock
import frappe
from frappe.utils import now_datetime, add_to_date
from erpnext_telegram_integration import update_consumer as c

recipient="tg-test-recipient"
bot="TG-SYNTHETIC"
code="synthetic-code-only"
try:
    frappe.db.set_value(c.verification.DOCTYPE,recipient,{
        "verification_hash":c.verification.hash_code(code),
        "verification_expires_at":add_to_date(now_datetime(),minutes=10),
        "verification_user":"tg-test-manager@example.invalid",
    })
    update=NS(update_id=100,message=NS(text=code,chat=NS(type="private"),chat_id=123456))
    with patch.object(c,"bot_token",return_value="synthetic"), patch.object(c,"fetch",new_callable=AsyncMock,return_value=[update]):
        assert c.consume(bot)==1
    assert frappe.db.get_value("Telegram Settings",bot,"update_offset")=="101"
    assert frappe.db.get_value(c.verification.DOCTYPE,recipient,"verification_candidate")=="123456"
finally:
    frappe.db.rollback()
assert not frappe.db.get_value("Telegram Settings",bot,"update_offset")
assert not frappe.db.get_value(c.verification.DOCTYPE,recipient,"verification_candidate")
print("CONSUMER_DATABASE_PASS")
