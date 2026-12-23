import frappe

from contextlib import contextmanager
from unittest.mock import patch

SITE = __import__("os").environ["TG_TEST_SITE"]

USER = "tg-test-limited@example.invalid"

PUBLIC = "TG-PUBLIC-ACCEPTANCE"
SECRET = "TG-SECRET-ACCEPTANCE"
CHILD_SECRET = "TG-CHILD-SECRET-ACCEPTANCE"


@contextmanager
def temporary_fields(*changes):
    previous = []

    try:
        for field, attribute, value in changes:
            previous.append(
                (field, attribute, field.get(attribute))
            )

            field.set(attribute, value)

        yield

    finally:
        for field, attribute, value in reversed(previous):
            field.set(attribute, value)


def make_document():
    return frappe.get_doc({
        "doctype": "Purchase Order",
        "name": "TG-SECURITY-SYNTHETIC",
        "owner": USER,
        "supplier": PUBLIC,
        "supplier_name": SECRET,
        "ignore_pricing_rule": 1,
        "docstatus": 0,
        "items": [
            {
                "doctype": "Purchase Order Item",
                "item_code": "TG-ITEM-A",
                "item_name": CHILD_SECRET,
                "qty": 2,
                "rate": 100,
            },
            {
                "doctype": "Purchase Order Item",
                "item_code": "TG-ITEM-B",
                "item_name": CHILD_SECRET,
                "qty": 3,
                "rate": 200,
            },
        ],
    })


def main():
    frappe.init(site=SITE, sites_path=".")
    frappe.connect()

    try:
        frappe.set_user("Administrator")

        from erpnext_telegram_integration.secure_rendering import (
            filtered_document,
            render_template,
            recipient_context,
        )

        meta = frappe.get_meta("Purchase Order")
        child_meta = frappe.get_meta("Purchase Order Item")

        parent_field = meta.get_field("supplier_name")
        child_field = child_meta.get_field("item_name")

        assert parent_field
        assert child_field

        original_user = frappe.session.user
        original_sid = frappe.session.sid

        doc = make_document()
        original = doc.as_dict()

        print("===== SYNTHETIC DOCUMENT =====")

        assert not frappe.db.exists(
            doc.doctype,
            doc.name,
        )

        print("PASS: No persistent test document")

        original_roles = frappe.get_roles

        def limited_roles(user=None, *args, **kwargs):
            effective_user = user or frappe.session.user

            if effective_user == USER:
                return [
                    "All",
                    "Desk User",
                    "Purchase User",
                ]

            return original_roles(
                user,
                *args,
                **kwargs,
            )

        print("===== 61 FIELD PERMISSIONS =====")

        with temporary_fields(
            (parent_field, "permlevel", 1),
        ):
            with patch.object(
                frappe,
                "get_roles",
                side_effect=limited_roles,
            ):
                with recipient_context(USER):
                    levels = doc.get_permlevel_access(
                        "read"
                    )

                    assert 1 not in levels, (
                        "Restricted role simulation ineffective",
                        levels,
                    )

                restricted = filtered_document(
                    doc,
                    USER,
                )

            assert restricted.get("supplier") == PUBLIC

            assert SECRET not in str(
                restricted.get("supplier_name")
            )

            assert not restricted.get(
                "ignore_pricing_rule"
            )

            privileged = filtered_document(
                doc,
                "Administrator",
            )

            assert privileged["supplier_name"] == SECRET
            assert privileged["ignore_pricing_rule"] == 1

        print("PASS: Public field retained")
        print("PASS: Restricted field removed")
        print("PASS: Privileged field retained")
        print("PASS: 61 Field permissions")

        print("===== 62 FIELD MASKING =====")

        original_cache_get = frappe.cache.get_value
        original_cache_set = frappe.cache.set_value

        def isolated_cache_get(key, *args, **kwargs):
            if str(key).startswith("masked_fields::"):
                return None

            return original_cache_get(
                key,
                *args,
                **kwargs,
            )

        def isolated_cache_set(key, *args, **kwargs):
            if str(key).startswith("masked_fields::"):
                return None

            return original_cache_set(
                key,
                *args,
                **kwargs,
            )

        with (
            temporary_fields(
                (parent_field, "permlevel", 0),
                (parent_field, "mask", 1),
            ),
            patch.object(
                frappe.cache,
                "get_value",
                side_effect=isolated_cache_get,
            ),
            patch.object(
                frappe.cache,
                "set_value",
                side_effect=isolated_cache_set,
            ),
            patch.object(
                frappe,
                "get_roles",
                side_effect=limited_roles,
            ),
        ):
            with recipient_context(USER):
                masked_fields = meta.get_masked_fields()

                assert any(
                    field.fieldname == "supplier_name"
                    for field in masked_fields
                ), "Masking fixture ineffective"

            masked = filtered_document(
                doc,
                USER,
            )

            value = masked.get("supplier_name")

            assert value, "Masked field unexpectedly missing"
            assert value != SECRET
            assert SECRET not in str(value)

            privileged = filtered_document(
                doc,
                "Administrator",
            )

            assert privileged["supplier_name"] == SECRET

        print("PASS: Native Frappe masking active")
        print("PASS: Original value not exposed")
        print("PASS: Administrator retains original value")
        print("PASS: 62 Field masking")

        print("===== 63 CHILD TABLE PERMISSIONS =====")

        with (
            temporary_fields(
                (child_field, "permlevel", 1),
            ),
            patch.object(
                frappe,
                "get_roles",
                side_effect=limited_roles,
            ),
        ):
            restricted = filtered_document(
                doc,
                USER,
            )

            assert len(restricted["items"]) == 2

            for row in restricted["items"]:
                assert row.get("item_code")
                assert CHILD_SECRET not in str(row)

            rendered = render_template(
                "{% for item in doc.items %}"
                "{{ item.item_code }}:"
                "{{ item.qty }};"
                "{% endfor %}",
                {"doc": restricted},
            )

            assert "TG-ITEM-A" in rendered
            assert "TG-ITEM-B" in rendered
            assert CHILD_SECRET not in rendered

            privileged = filtered_document(
                doc,
                "Administrator",
            )

            for row in privileged["items"]:
                assert row["item_name"] == CHILD_SECRET

        print("PASS: Child rows retained")
        print("PASS: Restricted child fields removed")
        print("PASS: Child table rendering")
        print("PASS: 63 Child table permissions")

        print("===== 65 RECIPIENT ISOLATION =====")

        with (
            temporary_fields(
                (parent_field, "permlevel", 1),
            ),
            patch.object(
                frappe,
                "get_roles",
                side_effect=limited_roles,
            ),
        ):
            for iteration in range(3):
                privileged = filtered_document(
                    doc,
                    "Administrator",
                )

                restricted = filtered_document(
                    doc,
                    USER,
                )

                assert privileged["supplier_name"] == SECRET

                assert SECRET not in str(
                    restricted.get("supplier_name")
                )

                assert restricted["supplier"] == PUBLIC

                assert frappe.session.user == original_user
                assert frappe.session.sid == original_sid

                print(
                    "PASS: Recipient isolation",
                    iteration + 1,
                )

        print("PASS: 65 Recipient isolation")

        print("===== FINAL STATE =====")

        assert doc.as_dict() == original
        assert frappe.session.user == original_user
        assert frappe.session.sid == original_sid

        assert not frappe.db.exists(
            doc.doctype,
            doc.name,
        )

        print("PASS: Original document unchanged")
        print("PASS: Session preserved")
        print("PASS: No persistent test data")
        print("SECURITY_FINAL_FIELDS_PASS")

    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    main()
