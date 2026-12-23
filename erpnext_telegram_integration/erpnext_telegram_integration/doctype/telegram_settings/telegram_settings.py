# Copyright (c) 2019, Youssef Restom and contributors
import asyncio
import frappe
import telegram
from frappe.model.document import Document
from frappe.utils import get_url_to_form, cint
from bs4 import BeautifulSoup
from urllib.parse import urlencode

class TelegramSettings(Document):
    def validate(self):
        previous = self.get_doc_before_save()
        token = self.get("telegram_token") or ""
        replacing = bool(token and any(c != "*" for c in token))
        if not previous:
            self.update_offset = None
        elif replacing and token != previous.get_password("telegram_token"):
            self.update_offset = None
        else:
            self.update_offset = previous.get("update_offset")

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

def resolve_recipient_user(recipient):
    if cint(recipient.is_group_chat):
        frappe.throw(
            "Document notifications to groups are disabled",
            frappe.PermissionError,
        )

    party = recipient.party
    name = recipient.telegram_user

    if party == "User":
        user = name
    elif party == "Employee":
        user = frappe.db.get_value(
            "Employee", name, "user_id"
        )
    elif party == "Contact":
        user = frappe.db.get_value(
            "Contact", name, "user"
        )
    else:
        user = None

    if (
        not user
        or user == "Guest"
        or not frappe.db.get_value("User", user, "enabled")
    ):
        frappe.throw(
            "Recipient has no active ERPNext user mapping",
            frappe.PermissionError,
        )

    return user


def require_verified_user(recipient):
    user = resolve_recipient_user(recipient)
    if not recipient.get("verified_at") or recipient.get("verified_user") != user:
        frappe.throw("Telegram identity requires verification", frappe.PermissionError)
    return user


def check_recipient_permission(recipient, doc):
    user = require_verified_user(recipient)

    if not frappe.has_permission(
        doctype=doc.doctype,
        ptype="read",
        doc=doc,
        user=user,
    ):
        frappe.throw(
            "Telegram recipient has no document read permission",
            frappe.PermissionError,
        )

    return user


def deliver(telegram_user, message, reference_doctype=None, reference_name=None, attachment=None):
    recipient = frappe.get_doc("Telegram User Settings", telegram_user)
    require_verified_user(recipient)
    if not recipient.telegram_chat_id:
        frappe.throw("Telegram chat ID missing")
    if bool(reference_doctype) != bool(reference_name):
        frappe.throw("Incomplete document reference")
    text = BeautifulSoup(str(message or ""), "html.parser").get_text("\n")
    if reference_doctype:
        doc = frappe.get_doc(reference_doctype, reference_name)
        doc.check_permission("read")
        check_recipient_permission(recipient, doc)
        text += "\n\n" + get_url_to_form(reference_doctype, reference_name)
        if isinstance(attachment, list) and attachment or not isinstance(attachment, list) and cint(attachment):
            options = attachment[0] if isinstance(attachment, list) else {}
            text += "\n\n" + get_url_for_telegram(
                reference_doctype,
                reference_name,
                print_format=options.get("print_format"),
                language=options.get("lang"),
                no_letterhead=(
                    int(not cint(options.get("print_letterhead")))
                    if "print_letterhead" in options else 0
                ),
            )
    if not text.strip():
        frappe.throw("Empty Telegram message")
    try:
        asyncio.run(_deliver(bot_token(recipient.telegram_settings), recipient.telegram_chat_id, text))
    except Exception:
        raise frappe.ValidationError("Telegram delivery failed; check bot configuration and connectivity") from None
    return {"sent": True}

def get_url_for_telegram(
    doctype,
    name,
    print_format=None,
    language=None,
    no_letterhead=0,
):
    params = {
        "doctype": doctype,
        "name": name,
        "no_letterhead": cint(no_letterhead),
    }

    if print_format:
        params["format"] = print_format

    if language:
        params["language"] = language

    return (
        frappe.utils.get_url()
        + "/api/method/erpnext_telegram_integration.get_pdf.pdf?"
        + urlencode(params)
    )
