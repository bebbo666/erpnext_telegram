import asyncio
import importlib
import json
from types import SimpleNamespace
from unittest.mock import patch, Mock, AsyncMock
from urllib.parse import urlparse, parse_qs

import frappe
from frappe.utils import add_to_date, now_datetime

BASE = "erpnext_telegram_integration"
DT = BASE + ".erpnext_telegram_integration.doctype"

ts = importlib.import_module(
    DT + ".telegram_settings.telegram_settings"
)
us = importlib.import_module(
    DT + ".telegram_user_settings.telegram_user_settings"
)
pdf = importlib.import_module(BASE + ".get_pdf")
guard = importlib.import_module(BASE + ".install_guard")

results = []


def test(name):
    def decorate(fn):
        try:
            fn()
            results.append({
                "test": name,
                "status": "PASS",
            })
            print("PASS:", name)
        except Exception as exc:
            results.append({
                "test": name,
                "status": "FAIL",
                "error": type(exc).__name__ + ": " + str(exc),
            })
            print("FAIL:", name, type(exc).__name__, str(exc))
        return fn
    return decorate


def denied(fn, exception=frappe.PermissionError):
    try:
        fn()
    except exception:
        return

    raise AssertionError("Expected rejection")


def recipient(**kwargs):
    values = {
        "party": "User",
        "telegram_user": "test@example.invalid",
        "is_group_chat": 0,
    }
    values.update(kwargs)
    values.setdefault("verified_user", values["telegram_user"])
    values.setdefault("verified_at", now_datetime())
    return frappe._dict(values)


def document():
    return frappe.get_doc({
        "doctype": "ToDo",
        "name": "TG-SECURITY-TEST",
        "description": "Synthetic security test",
        "status": "Open",
    })


def verification_doc(**kwargs):
    values = {
        "name": "TG-VERIFICATION-TEST",
        "party": "User",
        "telegram_user": "test@example.invalid",
        "telegram_settings": "TEST-BOT",
        "is_group_chat": 0,
        "verification_user": "test@example.invalid",
        "verification_candidate": "123",
        "verification_hash": us.hash_code("TEST-CODE"),
        "verification_expires_at": add_to_date(
            now_datetime(), minutes=10
        ),
    }
    values.update(kwargs)
    return frappe._dict(values)


def query(**kwargs):
    url = ts.get_url_for_telegram(
        "ToDo",
        "TG-SECURITY-TEST",
        **kwargs,
    )
    return parse_qs(urlparse(url).query)


@test("25 Active recipient with permission")
def _():
    doc = document()

    with patch.object(
        frappe.db, "get_value", return_value=1
    ), patch.object(
        frappe, "has_permission", return_value=True
    ) as permission:

        result = ts.check_recipient_permission(
            recipient(), doc
        )

        assert result == "test@example.invalid"

        assert permission.call_args.kwargs["user"] == result
        assert permission.call_args.kwargs["doc"] is doc


@test("26 Recipient without read permission")
def _():
    doc = document()

    with patch.object(
        frappe.db, "get_value", return_value=1
    ), patch.object(
        frappe, "has_permission", return_value=False
    ):
        denied(
            lambda: ts.check_recipient_permission(
                recipient(), doc
            )
        )


@test("27 Disabled recipient")
def _():
    with patch.object(
        frappe.db, "get_value", return_value=0
    ):
        denied(
            lambda: ts.resolve_recipient_user(
                recipient()
            )
        )


@test("28 Unmapped external recipient")
def _():
    denied(
        lambda: ts.resolve_recipient_user(
            recipient(party="Supplier")
        )
    )


@test("29 Group document delivery rejected")
def _():
    denied(
        lambda: ts.resolve_recipient_user(
            recipient(is_group_chat=1)
        )
    )


@test("30 Employee mapping")
def _():
    with patch.object(
        frappe.db,
        "get_value",
        side_effect=["employee@example.invalid", 1],
    ):
        assert ts.resolve_recipient_user(
            recipient(party="Employee")
        ) == "employee@example.invalid"


@test("31 Contact mapping")
def _():
    with patch.object(
        frappe.db,
        "get_value",
        side_effect=["contact@example.invalid", 1],
    ):
        assert ts.resolve_recipient_user(
            recipient(party="Contact")
        ) == "contact@example.invalid"


@test("32 Session user unchanged")
def _():
    before = frappe.session.user
    doc = document()

    with patch.object(
        frappe.db, "get_value", return_value=1
    ), patch.object(
        frappe, "has_permission", return_value=True
    ):
        ts.check_recipient_permission(
            recipient(), doc
        )

    assert frappe.session.user == before


@test("33 PDF print format URL")
def _():
    assert query(
        print_format="Test Format"
    )["format"] == ["Test Format"]


@test("34 PDF language URL")
def _():
    assert query(language="de")["language"] == ["de"]


@test("35 PDF letterhead URL")
def _():
    assert query(
        no_letterhead=1
    )["no_letterhead"] == ["1"]


@test("36 PDF mismatched print format")
def _():
    doc = Mock()
    fmt = SimpleNamespace(
        doc_type="Purchase Order",
        disabled=0,
    )

    with patch.object(
        frappe, "get_doc", side_effect=[doc, fmt]
    ), patch.object(pdf, "download_pdf") as download:

        denied(
            lambda: pdf.pdf(
                "ToDo", "TEST", format="Wrong Format"
            ),
            frappe.ValidationError,
        )

        download.assert_not_called()


@test("37 PDF disabled print format")
def _():
    doc = Mock()
    fmt = SimpleNamespace(
        doc_type="ToDo",
        disabled=1,
    )

    with patch.object(
        frappe, "get_doc", side_effect=[doc, fmt]
    ), patch.object(pdf, "download_pdf") as download:

        denied(
            lambda: pdf.pdf(
                "ToDo", "TEST", format="Disabled Format"
            ),
            frappe.ValidationError,
        )

        download.assert_not_called()


@test("38 PDF parameters forwarded")
def _():
    doc = Mock()

    with patch.object(
        frappe, "get_doc", return_value=doc
    ), patch.object(pdf, "download_pdf") as download:

        pdf.pdf(
            "ToDo",
            "TEST",
            format="Standard",
            language="de",
            no_letterhead=1,
        )

        doc.check_permission.assert_called_once_with("read")

        args = download.call_args.kwargs

        assert args["format"] == "Standard"
        assert args["language"] == "de"
        assert args["no_letterhead"] == 1
        assert args["doc"] is doc


@test("39 Random verification codes")
def _():
    codes = {us.new_code() for _ in range(100)}

    assert len(codes) == 100
    assert all(len(code) == 40 for code in codes)


@test("40 Verification hash")
def _():
    value = us.hash_code("TEST-CODE")

    assert len(value) == 64
    assert value == us.hash_code("TEST-CODE")
    assert value != us.hash_code("OTHER-CODE")


@test("41 Valid verification expiry")
def _():
    assert us.check_expiry(
        add_to_date(now_datetime(), minutes=5)
    )


@test("42 Expired verification")
def _():
    assert not us.check_expiry(
        add_to_date(now_datetime(), minutes=-5)
    )
    assert not us.check_expiry(None)


@test("43 Private chat matching")
def _():
    assert us.chat_type_matches("private", 0)
    assert not us.chat_type_matches("group", 0)


@test("44 Group chat matching")
def _():
    assert us.chat_type_matches("group", 1)
    assert us.chat_type_matches("supergroup", 1)
    assert not us.chat_type_matches("private", 1)


def find_chat(updates, candidate=None):
    from erpnext_telegram_integration import update_consumer as c
    row = verification_doc(verification_candidate=candidate)
    state = {"candidate": candidate}
    def save(dt, name, field, value, **kw):
        if field == "verification_candidate":
            state["candidate"] = value
            row.verification_candidate = value
    messages = [SimpleNamespace(update_id=i+1, message=SimpleNamespace(text=text, chat_id=chat, chat=SimpleNamespace(type=kind))) for i,(chat,text,kind) in enumerate(updates)]
    with patch.object(c.frappe, "get_doc", side_effect=lambda dt,*a,**kw: {"update_offset":0} if dt=="Telegram Settings" else row), patch.object(c.frappe,"get_all", side_effect=lambda dt,**kw: [row.name] if kw["filters"]["verification_hash"]==row.verification_hash else []), patch.object(c.frappe.db,"set_value",side_effect=save), patch.object(c,"bot_token",return_value="synthetic"), patch.object(c,"fetch",new_callable=AsyncMock,return_value=messages), patch.object(c,"resolve_recipient_user",return_value=row.telegram_user):
        c.consume("TEST-BOT")
    return state["candidate"]

@test("45 Unique matching Telegram chat")
def _():
    assert find_chat([(123,"WRONG-CODE","private")]) is None
    assert find_chat([(123,"WRONG-CODE","private"),(456,"TEST-CODE","private"),(456,"TEST-CODE","private")]) == "456"
    assert find_chat([(456,"TEST-CODE","private")], candidate="456") == "456"

@test("46 Wrong chat type rejected")
def _():
    assert find_chat([(123,"TEST-CODE","group")]) is None

@test("47 Ambiguous chat rejected")
def _():
    assert find_chat([(123,"TEST-CODE","private"),(456,"TEST-CODE","private"),(123,"TEST-CODE","private")]) == "AMBIGUOUS"
    assert find_chat([(456,"TEST-CODE","private")], candidate="123") == "AMBIGUOUS"
    assert find_chat([(123,"TEST-CODE","private")], candidate="AMBIGUOUS") == "AMBIGUOUS"


@test("48 Successful verification consumes code")
def _():
    doc = verification_doc()

    with patch.object(frappe.db, "get_value", return_value=1), patch.object(
        us, "get_recipient", return_value=doc
    ), patch.object(
        us, "lock_recipient", return_value=doc
    ), patch.object(
        frappe.db, "set_value"
    ) as save:

        assert us.get_chat_id_button(doc.name) == {
            "verified": True
        }

        values = save.call_args.args[2]

        assert values["telegram_chat_id"] == "123"
        assert values["verification_hash"] is None
        assert values["verification_expires_at"] is None
        assert values["telegram_token"] is None
        assert values["verified_at"]
        assert values["verified_user"] == doc.telegram_user
        assert values["verification_user"] is None


@test("49 Consumed or replaced code rejected")
def _():
    doc = verification_doc()
    consumed = verification_doc(
        verification_hash=None
    )

    with patch.object(frappe.db, "get_value", return_value=1), patch.object(
        us, "get_recipient", return_value=doc
    ), patch.object(
        us, "lock_recipient", return_value=consumed
    ), patch.object(
        frappe.db, "set_value"
    ) as save:

        denied(
            lambda: us.get_chat_id_button(doc.name),
            frappe.ValidationError,
        )

        save.assert_not_called()


@test("50 Unauthorized verification request")
def _():
    with patch.object(
        frappe,
        "only_for",
        side_effect=frappe.PermissionError,
    ), patch.object(frappe, "get_doc") as lookup:

        denied(
            lambda: us.get_recipient("TEST")
        )

        lookup.assert_not_called()


print("\n===== SECURITY REGRESSION SUMMARY =====")
print(json.dumps(results, indent=2))

passed = sum(r["status"] == "PASS" for r in results)
failed = len(results) - passed

print(
    f"TOTAL={len(results)} PASS={passed} FAIL={failed}"
)

if failed:
    raise AssertionError(
        f"{failed} security checks failed"
    )

print("TELEGRAM_SECURITY_REGRESSION_PASS")
