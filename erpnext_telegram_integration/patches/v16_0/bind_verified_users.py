"""Migrate previously verified direct Telegram user identities."""

import frappe
from frappe.utils import cint


def execute():
    doctype = "Telegram User Settings"

    for name in frappe.get_all(doctype, pluck="name"):
        doc = frappe.get_doc(
            doctype,
            name,
            for_update=True,
        )

        changes = {}

        if (
            doc.verification_hash
            or doc.verification_expires_at
            or doc.verification_user
            or doc.telegram_token
        ):
            changes.update({
                "verification_hash": None,
                "verification_expires_at": None,
                "verification_user": None,
                "telegram_token": None,
            })

        eligible = (
            doc.party == "User"
            and not cint(doc.is_group_chat)
            and bool(doc.telegram_chat_id)
            and bool(doc.verified_at)
            and bool(doc.telegram_user)
            and doc.telegram_user != "Guest"
            and bool(
                frappe.db.get_value(
                    "User",
                    doc.telegram_user,
                    "enabled",
                )
            )
        )

        if eligible and not doc.verified_user:
            changes["verified_user"] = doc.telegram_user

        if changes:
            frappe.db.set_value(
                doctype,
                name,
                changes,
                update_modified=False,
            )
