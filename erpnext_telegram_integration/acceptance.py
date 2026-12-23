"""Run via bench execute; no external messages unless explicitly requested."""
from frappe.model.base_document import get_controller
import importlib
import frappe

def run():
    from erpnext_telegram_integration import __version__
    from erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_settings import telegram_settings as ts
    assert __version__ == '16.1.0'
    assert frappe.get_meta('Telegram Settings').get_field('telegram_token').fieldtype == 'Password'
    assert not frappe.get_meta('Telegram Settings').get_field('telegram_token').in_list_view
    for name in ('Telegram User Settings','Telegram Notification','SMS Notification','Date Notification','Extra Notification Log','Telegram Outbox'):
        frappe.get_meta(name)
        get_controller(name)
    legacy = importlib.import_module(ts.__package__ + '.send')
    assert legacy.send not in frappe.whitelisted
    assert ts.deliver not in frappe.whitelisted
    assert ts.send_to_telegram in frappe.whitelisted
    print('SCHEMA_AND_IMPORT_CHECKS_PASS (no live delivery)')

def live(recipient):
    from erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_settings.telegram_settings import deliver
    return deliver(recipient, 'ERPNext Telegram 16.1.0: acceptance test')
