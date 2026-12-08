import frappe
from frappe.utils import cint
from frappe.utils.print_format import download_pdf


@frappe.whitelist()
def pdf(
    doctype,
    name,
    key=None,
    format=None,
    language=None,
    no_letterhead=0,
):
    doc = frappe.get_doc(doctype, name)
    doc.check_permission("read")

    if format and format != "Standard":
        print_format = frappe.get_doc("Print Format", format)

        if print_format.doc_type != doctype:
            frappe.throw(
                "Print Format does not match document type"
            )

        if print_format.disabled:
            frappe.throw("Print Format is disabled")

    return download_pdf(
        doctype,
        name,
        format=format,
        doc=doc,
        no_letterhead=cint(no_letterhead),
        language=language,
    )
