import frappe

from erpnext_telegram_integration.secure_rendering import (
    render_template,
)

frappe.init(
    site=__import__("os").environ["TG_TEST_SITE"],
    sites_path=".",
)

frappe.connect()

try:
    frappe.set_user("Administrator")

    passed = 0

    for field in (
        "items",
        "keys",
        "values",
        "get",
        "update",
        "copy",
        "clear",
        "pop",
        "setdefault",
    ):
        assert render_template(
            "{{ doc." + field + " }}",
            {"doc": {field: "SAFE_FIELD"}},
        ) == "SAFE_FIELD"

        passed += 1
        print("PASS:", field)

    context = {
        "doc": {
            "items": [
                {"item_code": "A", "qty": 2},
                {"item_code": "B", "qty": 3},
            ]
        }
    }

    assert render_template(
        "{% for row in doc.items %}"
        "{{ row.item_code }}:{{ row.qty }};"
        "{% endfor %}",
        context,
    ) == "A:2;B:3;"

    passed += 1
    print("PASS: Child table iteration")

    assert render_template(
        "{{ doc['items'][0].item_code }}",
        context,
    ) == "A"

    passed += 1
    print("PASS: Dictionary index access")

    forbidden = [
        "{{ doc.items() }}",
        "{{ doc.keys() }}",
        "{{ doc.get('items') }}",
        "{{ doc.update({}) }}",
        "{{ doc.__class__ }}",
        "{{ doc.__dict__ }}",
        "{{ doc['__class__'] }}",
        "{{ doc.items.__class__ }}",
        "{{ doc.items.append('X') }}",
        "{{ frappe.get_doc('User', 'Administrator') }}",
        "{{ doc.keys }}",
    ]

    for number, template in enumerate(forbidden, 1):
        try:
            render_template(template, context)
        except Exception as exc:
            passed += 1
            print(
                f"PASS: Blocked operation {number}: "
                f"{type(exc).__name__}"
            )
        else:
            raise AssertionError(
                f"Unsafe operation accepted: {number}"
            )

    assert passed == 22

    print(f"TOTAL=22 PASS={passed} FAIL=0")
    print("SANDBOX_FIELD_REGRESSION_22_OF_22_PASS")

finally:
    frappe.db.rollback()
    frappe.destroy()
