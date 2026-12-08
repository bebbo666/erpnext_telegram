import frappe

def before_migrate():
    if frappe.db.table_exists("Telegram Settings"):
        if frappe.db.sql("SELECT name FROM `tabTelegram Settings` WHERE telegram_token IS NOT NULL AND telegram_token NOT IN ('', '********') LIMIT 1"):
            frappe.throw("Legacy plaintext Telegram tokens found. Stop and migrate credentials separately before upgrading.")
