# Copyright (c) 2019, Youssef Restom and contributors
import asyncio
import frappe
import telegram
from frappe.model.document import Document
from frappe.utils import get_url_to_form, cint
from bs4 import BeautifulSoup
from urllib.parse import urlencode

class TelegramSettings(Document):
    pass

def bot_token(settings):
    return frappe.get_doc("Telegram Settings", settings).get_password("telegram_token")

async def _deliver(token, chat_id, message):
    async with telegram.Bot(token=token) as bot:
        for start in range(0, len(message), 2000):
            await bot.send_message(chat_id=chat_id, text=message[start:start+2000])

@frappe.whitelist(methods=["POST"])
def send_to_telegram(telegram_user, message, reference_doctype=None, reference_name=None, attachment=None):
    frappe.only_for("System Manager")
    return deliver(telegram_user, message, reference_doctype, reference_name, attachment)

def deliver(telegram_user, message, reference_doctype=None, reference_name=None, attachment=None):
    recipient = frappe.get_doc("Telegram User Settings", telegram_user)
    if not recipient.telegram_chat_id:
        frappe.throw("Telegram chat ID missing")
    if bool(reference_doctype) != bool(reference_name):
        frappe.throw("Incomplete document reference")
    text = BeautifulSoup(str(message or ""), "html.parser").get_text("\n")
    if reference_doctype:
        frappe.get_doc(reference_doctype, reference_name).check_permission("read")
        text += "\n\n" + get_url_to_form(reference_doctype, reference_name)
        if isinstance(attachment, list) and attachment or not isinstance(attachment, list) and cint(attachment):
            text += "\n\n" + get_url_for_telegram(reference_doctype, reference_name)
    if not text.strip():
        frappe.throw("Empty Telegram message")
    try:
        asyncio.run(_deliver(bot_token(recipient.telegram_settings), recipient.telegram_chat_id, text))
    except Exception:
        raise frappe.ValidationError("Telegram delivery failed; check bot configuration and connectivity") from None
    return {"sent": True}

def get_url_for_telegram(doctype, name):
    return frappe.utils.get_url() + "/api/method/erpnext_telegram_integration.get_pdf.pdf?" + urlencode({"doctype": doctype, "name": name})
