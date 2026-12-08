import frappe
from frappe.utils.print_format import download_pdf

@frappe.whitelist()
def pdf(doctype, name, key=None):
    frappe.get_doc(doctype, name).check_permission("read")
    return download_pdf(doctype, name, format=None, doc=None, no_letterhead=0)
