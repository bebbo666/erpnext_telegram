"""Protect Telegram credentials during schema upgrades."""

import frappe


def before_migrate():
    doctype = "Telegram Settings"

    if not frappe.db.exists("DocType", doctype):
        return

    if not frappe.db.table_exists(doctype):
        return

    field = frappe.get_meta(
        doctype,
        cached=False,
    ).get_field("telegram_token")

    if not field:
        return

    if field.fieldtype != "Password":
        if frappe.db.count(
            doctype,
            filters={
                "telegram_token": ["is", "set"]
            },
        ):
            frappe.throw(
                "Legacy plaintext Telegram tokens found. "
                "Migrate credentials before upgrading."
            )

        return

    for name in frappe.get_all(
        doctype,
        pluck="name",
    ):
        doc = frappe.get_doc(doctype, name)

        try:
            token = doc.get_password(
                "telegram_token"
            )
        except Exception:
            raise frappe.ValidationError(
                "Telegram encrypted credential "
                "cannot be decrypted. Migration stopped."
            ) from None

        if not token:
            frappe.throw(
                "Telegram encrypted credential is empty. "
                "Migration stopped."
            )

        stored_value = frappe.db.get_value(
            doctype,
            name,
            "telegram_token",
        )

        if stored_value and any(
            char != "*" for char in str(stored_value)
        ):
            frappe.throw(
                "Unexpected plaintext value in Telegram "
                "Password field. Migration stopped."
            )
