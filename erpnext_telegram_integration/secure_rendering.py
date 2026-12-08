"""Recipient-specific rendering for Telegram notifications."""

from contextlib import contextmanager
from copy import deepcopy
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import frappe

from jinja2 import StrictUndefined, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment


@contextmanager
def recipient_context(user):
    """Temporarily evaluate permissions as the recipient."""

    keys = (
        "cache",
        "role_permissions",
        "user_perms",
    )

    previous = {
        key: getattr(frappe.local, key, None)
        for key in keys
    }

    original_user = frappe.session.user

    try:
        frappe.session.user = user
        frappe.local.cache = {}
        frappe.local.role_permissions = {}
        frappe.local.user_perms = None

        yield

    finally:
        frappe.session.user = original_user

        for key, value in previous.items():
            setattr(frappe.local, key, value)


def plain_data(value):
    """Expose data only, never live Frappe objects."""

    if isinstance(value, dict):
        return {
            key: plain_data(item)
            for key, item in value.items()
            if isinstance(key, str)
            and not key.startswith("_")
        }

    if isinstance(value, (list, tuple)):
        return [plain_data(item) for item in value]

    if isinstance(value, (
        str, int, float, bool, Decimal,
        date, datetime, time, timedelta,
    )) or value is None:
        return value

    raise TypeError("Unsupported template data type")


def owner_aware_levels(doc, user, permission):
    """Use effective parent permissions and require ownership where configured."""
    roles = set(frappe.get_roles(user))
    return {
        int(rule.permlevel or 0)
        for rule in doc.get_permissions()
        if rule.role in roles
        and rule.get(permission)
        and (not rule.get("if_owner") or doc.owner == user)
    }


def enforce_owner_permissions(snapshot, user):
    if user == "Administrator":
        return
    from frappe.model.utils.mask import mask_field_value

    read_levels = owner_aware_levels(snapshot, user, "read")
    mask_levels = owner_aware_levels(snapshot, user, "mask")

    def visit(current):
        for field in current.meta.fields:
            key = field.fieldname
            if not key or key not in current.__dict__:
                continue
            level = int(field.permlevel or 0)
            if level and level not in read_levels:
                current.__dict__.pop(key, None)
                continue
            if field.get("mask") and level not in mask_levels:
                # Native masking may already have transformed this value.
                if key not in (current.flags.masked_fieldnames or set()):
                    current.set(key, mask_field_value(field, current.get(key)))
                continue
            if field.fieldtype in ("Table", "Table MultiSelect"):
                for row in current.get(key) or []:
                    visit(row)

    visit(snapshot)


def filtered_document(doc, user, *, for_decision=False):
    """Create an independent, permission-filtered snapshot."""

    with recipient_context(user):

        if not frappe.has_permission(
            doctype=doc.doctype,
            ptype="read",
            doc=doc,
            user=user,
        ):
            frappe.throw(
                "Recipient has no document read permission",
                frappe.PermissionError,
            )

        snapshot = frappe.get_doc(
            deepcopy(doc.as_dict())
        )

        snapshot.apply_fieldlevel_read_permissions()
        enforce_owner_permissions(snapshot, user)

        mask_levels = owner_aware_levels(snapshot, user, "mask")

        def extract(current):
            result = {}

            for key in (
                "name",
                "doctype",
                "owner",
                "creation",
                "modified",
                "modified_by",
                "docstatus",
                "idx",
            ):
                if key in current.__dict__:
                    result[key] = plain_data(
                        current.get(key)
                    )

            for field in current.meta.fields:
                key = field.fieldname

                if not key or key.startswith("_"):
                    continue

                if key not in current.__dict__:
                    continue

                if for_decision and user != "Administrator" and field.get("mask") and int(field.permlevel or 0) not in mask_levels:
                    continue

                if field.fieldtype == "Password":
                    continue

                if field.fieldtype in (
                    "Table",
                    "Table MultiSelect",
                ):
                    result[key] = [
                        extract(row)
                        for row in current.get(key) or []
                    ]
                else:
                    result[key] = plain_data(
                        current.get(key)
                    )

            return result

        return extract(snapshot)


class NotificationSandbox(ImmutableSandboxedEnvironment):

    def is_safe_callable(self, obj):
        return False

    def is_safe_attribute(self, obj, attr, value):
        return False

    def getattr(self, obj, attribute):
        """Prefer document data over Python attributes."""

        if isinstance(obj, dict):
            if attribute.startswith("_"):
                return self.unsafe_undefined(
                    obj, attribute
                )

            if attribute in obj:
                return obj[attribute]

            return self.undefined(
                obj=obj,
                name=attribute,
            )

        return super().getattr(obj, attribute)



ALLOWED_FILTERS = {
    "default",
    "escape",
    "e",
    "length",
    "lower",
    "upper",
    "capitalize",
    "title",
    "trim",
    "replace",
    "round",
    "int",
    "float",
    "string",
    "join",
    "first",
    "last",
    "abs",
}


def environment():
    env = NotificationSandbox(
        undefined=StrictUndefined,
        autoescape=False,
    )

    env.globals.clear()

    env.filters = {
        name: fn
        for name, fn in env.filters.items()
        if name in ALLOWED_FILTERS
    }

    env.tests = {
        name: fn
        for name, fn in env.tests.items()
        if name in {
            "defined",
            "undefined",
            "none",
            "boolean",
            "number",
            "string",
            "integer",
            "float",
            "equalto",
        }
    }

    return env


def render_template(template, context):
    env = environment()
    source = template or ""
    tree = env.parse(source)

    forbidden = (
        nodes.Call,
        nodes.Import,
        nodes.FromImport,
        nodes.Include,
        nodes.Extends,
        nodes.Macro,
        nodes.CallBlock,
    )

    for node in tree.find_all(nodes.Node):
        if isinstance(node, forbidden):
            frappe.throw(
                "Unsupported operation in Telegram template"
            )

    return env.from_string(source).render(
        plain_data(context)
    )


def render_notification(notification, doc, user):
    context = {
        "doc": filtered_document(doc, user),
    }

    subject = render_template(
        notification.subject,
        context,
    )

    message = render_template(
        notification.message,
        context,
    )

    return subject + "\n\n" + message
