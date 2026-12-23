import frappe

from types import SimpleNamespace
from unittest.mock import patch

from erpnext_telegram_integration.secure_rendering import (
    filtered_document,
    render_notification,
    render_template,
    recipient_context,
)

USER = "tg-test-manager@example.invalid"

BASE = (
    "erpnext_telegram_integration."
    "erpnext_telegram_integration.doctype."
)

frappe.init(
    site=__import__("os").environ["TG_TEST_SITE"],
    sites_path=".",
)

frappe.connect()

try:
    frappe.set_user("Administrator")

    print("===== CREATE TEMPORARY TEST DOCUMENT =====")

    with (
        patch(
            BASE + "telegram_notification."
            "telegram_notification.run_telegram_notifications"
        ),
        patch(
            BASE + "sms_notification."
            "sms_notification.run_sms_notifications"
        ),
    ):
        doc = frappe.get_doc({
            "doctype": "ToDo",
            "description": "TG-C2-SMOKE-TEMPORARY",
            "status": "Open",
            "priority": "Medium",
            "allocated_to": USER,
            "owner": USER,
        })

        doc.name = "TG-C2-" + __import__("os").environ["TG_TEST_RUN_ID"]
        doc.db_insert()

    test_name = doc.name

    rule = SimpleNamespace(
        subject="Telegram Security C2",
        message=(
            "Document: {{ doc.name }}\n"
            "Description: {{ doc.description }}\n"
            "Status: {{ doc.status }}"
        ),
    )

    original = doc.as_dict()
    original_user = frappe.session.user
    original_sid = frappe.session.sid

    print("===== DOCUMENT SNAPSHOT =====")

    snapshot = filtered_document(doc, USER)

    assert snapshot["name"] == doc.name
    assert snapshot["doctype"] == "ToDo"
    assert snapshot["status"] == "Open"

    print("PASS: Document identity preserved")
    print("PASS: Recipient document access")

    print("===== TEMPLATE RENDERING =====")

    message = render_notification(
        rule,
        doc,
        USER,
    )

    assert doc.name in message
    assert "TG-C2-SMOKE-TEMPORARY" in message
    assert "Open" in message

    print("PASS: Notification template")

    print("===== ORIGINAL DOCUMENT =====")

    assert doc.as_dict() == original

    print("PASS: Original document unchanged")

    print("===== USER CONTEXT =====")

    assert frappe.session.user == original_user
    assert frappe.session.sid == original_sid

    print("PASS: Original user restored")
    print("PASS: Session ID preserved")

    print("===== CONTEXT RESTORATION ON ERROR =====")

    try:
        with recipient_context(USER):
            assert frappe.session.user == USER
            raise RuntimeError("Synthetic test exception")
    except RuntimeError:
        pass

    assert frappe.session.user == original_user
    assert frappe.session.sid == original_sid

    print("PASS: Context restored after exception")

    print("===== TEMPLATE SANDBOX =====")

    forbidden = [
        '{{ frappe.get_doc("User", "Administrator") }}',
        '{{ frappe.db.get_value("User", "Administrator", "email") }}',
        '{{ doc.__class__ }}',
        '{{ doc.get("name") }}',
        '{{ doc.items() }}',
        '{{ cycler.__init__.__globals__ }}',
        '{% include "test.html" %}',
    ]

    for number, template in enumerate(forbidden, 1):
        try:
            render_template(
                template,
                {"doc": snapshot},
            )
        except Exception as exc:
            print(
                f"PASS: Forbidden operation {number}: "
                f"{type(exc).__name__}"
            )
        else:
            raise AssertionError(
                f"Unsafe template accepted: {number}"
            )

    print("===== SAFE TEMPLATE OPERATIONS =====")

    assert render_template(
        "{{ doc.name }}",
        {"doc": snapshot},
    ) == doc.name

    assert render_template(
        "{{ doc.status | upper }}",
        {"doc": snapshot},
    ) == "OPEN"

    assert render_template(
        "{% for item in doc.items %}"
        "{{ item.code }}"
        "{% endfor %}",
        {
            "doc": {
                "items": [
                    {"code": "A"},
                    {"code": "B"},
                ]
            }
        },
    ) == "AB"

    print("PASS: Field access")
    print("PASS: Allowed filters")
    print("PASS: Child table iteration")

    print("===== ROLLBACK =====")

    frappe.db.rollback()

    assert not frappe.db.exists(
        "ToDo",
        test_name,
    )

    print("PASS: Temporary document removed")

    print("===== SECURITY_C2_SMOKE_PASS =====")

finally:
    frappe.db.rollback()
    frappe.destroy()
