# Legacy test endpoint intentionally retired; no public forwarding API.
import frappe

def send(*args, **kwargs):
    frappe.throw("Legacy endpoint disabled", frappe.PermissionError)
