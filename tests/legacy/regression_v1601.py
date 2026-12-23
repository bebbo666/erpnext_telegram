import importlib
import json
from unittest.mock import patch, Mock
from types import SimpleNamespace

import frappe

BASE = "erpnext_telegram_integration"
DT = BASE + ".erpnext_telegram_integration.doctype"
EX = BASE + ".extra_notifications.doctype"

tn = importlib.import_module(
    DT + ".telegram_notification.telegram_notification"
)
sn = importlib.import_module(
    DT + ".sms_notification.sms_notification"
)
ts = importlib.import_module(
    DT + ".telegram_settings.telegram_settings"
)
dn = importlib.import_module(
    EX + ".date_notification.date_notification"
)
en = importlib.import_module(
    EX + ".extra_notification_log.extra_notification_log"
)
pdf = importlib.import_module(BASE + ".get_pdf")

results = []
recipient = "tg-test-recipient"


def test(name):
    def decorate(fn):
        try:
            fn()
            results.append({"test": name, "status": "PASS"})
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


def document():
    return frappe.get_doc({
        "doctype": "ToDo",
        "name": "TG-ACCEPTANCE-ONLY",
        "description": "Telegram regression test",
        "status": "Open",
        "priority": "Medium",
    })


def telegram_alert(**kwargs):
    values = {
        "doctype": "Telegram Notification",
        "name": "TG-ACCEPTANCE",
        "subject": "Test {{ doc.name }}",
        "message": "{{ doc.description }}",
        "document_type": "ToDo",
        "channel": "Telegram",
        "event": "New",
        "enabled": 1,
        "telegram_user": recipient,
        "attach_print": 0,
        "dynamic_recipients": 0,
        "is_standard": 0,
    }
    values.update(kwargs)
    return frappe.get_doc(values)


def sms_alert(**kwargs):
    values = {
        "doctype": "SMS Notification",
        "name": "SMS-ACCEPTANCE",
        "subject": "Test {{ doc.name }}",
        "message": "{{ doc.description }}",
        "document_type": "ToDo",
        "channel": "SMS",
        "event": "New",
        "enabled": 1,
        "dynamic_recipients": 0,
        "is_standard": 0,
    }
    values.update(kwargs)
    return frappe.get_doc(values)


@test("01 Configured recipient")
def _():
    assert frappe.db.exists("Telegram User Settings", recipient)
    assert frappe.db.get_value(
        "Telegram User Settings", recipient, "telegram_chat_id"
    )


@test("02 Telegram template rendering")
def _():
    alert = telegram_alert()
    with patch("erpnext_telegram_integration.outbox.queue_rule") as send, \
         patch.object(tn, "creat_extra_notification_log"):
        alert.send(document())
        send.assert_called_once()
        message = send.call_args.args[3]
        assert "TG-ACCEPTANCE-ONLY" in message
        assert "Telegram regression test" in message


@test("03 Telegram document reference")
def _():
    with patch("erpnext_telegram_integration.outbox.queue_rule") as send, \
         patch.object(tn, "creat_extra_notification_log"):
        telegram_alert().send(document())
        assert send.call_args.args[1].doctype == "ToDo"
        assert send.call_args.args[1].name == "TG-ACCEPTANCE-ONLY"


@test("04 Telegram false condition")
def _():
    alert = telegram_alert(condition="doc.status == 'Closed'")
    with patch("erpnext_telegram_integration.outbox.queue_rule") as send, \
         patch.object(tn, "creat_extra_notification_log") as log:
        alert.send(document())
        send.assert_not_called()
        log.assert_not_called()


@test("05 Telegram true condition")
def _():
    alert = telegram_alert(condition="doc.status == 'Open'")
    with patch("erpnext_telegram_integration.outbox.queue_rule") as send, \
         patch.object(tn, "creat_extra_notification_log"):
        alert.send(document())
        send.assert_called_once()


@test("06 Telegram dynamic recipients disabled")
def _():
    assert telegram_alert().get_dynamic_recipients(document()) == []


@test("07 Telegram duplicate recipient protection")
def _():
    alert = telegram_alert(dynamic_recipients=1)
    with patch.object(
        tn.TelegramNotification,
        "get_dynamic_recipients",
        return_value=[recipient, recipient],
    ), patch("erpnext_telegram_integration.outbox.queue_rule") as send, \
         patch.object(tn, "creat_extra_notification_log"):
        alert.send(document())
        assert send.call_count == 1, (
            f"Expected one delivery, got {send.call_count}"
        )


@test("08 Telegram attachment disabled")
def _():
    assert telegram_alert().get_attachment(document()) is None


@test("09 Telegram attachment metadata")
def _():
    alert = telegram_alert(attach_print=1)
    doc = document()
    with patch.object(frappe, "get_doc", return_value=SimpleNamespace(
        allow_print_for_draft=1,
        allow_print_for_cancelled=1,
        with_letterhead=1,
    )):
        attachment = alert.get_attachment(doc)
        assert attachment[0]["doctype"] == "ToDo"
        assert attachment[0]["name"] == "TG-ACCEPTANCE-ONLY"


@test("10 Telegram PDF URL")
def _():
    url = ts.get_url_for_telegram("ToDo", "TG-ACCEPTANCE-ONLY")
    assert "erpnext_telegram_integration.get_pdf.pdf" in url
    assert "doctype=ToDo" in url
    assert "name=TG-ACCEPTANCE-ONLY" in url


@test("11 PDF anonymous access disabled")
def _():
    assert pdf.pdf in frappe.whitelisted
    assert pdf.pdf not in frappe.guest_methods


@test("12 PDF permission check")
def _():
    doc = Mock()
    doc.check_permission.side_effect = frappe.PermissionError
    with patch.object(frappe, "get_doc", return_value=doc), \
         patch.object(pdf, "download_pdf") as download:
        try:
            pdf.pdf("ToDo", "TG-ACCEPTANCE-ONLY")
        except frappe.PermissionError:
            pass
        else:
            raise AssertionError("Permission error expected")
        download.assert_not_called()


@test("13 Internal delivery not whitelisted")
def _():
    assert ts.deliver not in frappe.whitelisted


@test("14 Manual delivery role restriction")
def _():
    with patch.object(frappe, "only_for") as role, \
         patch.object(ts, "deliver") as send:
        ts.send_to_telegram(recipient, "Test")
        role.assert_called_once_with("System Manager")
        send.assert_called_once()


@test("15 SMS rendering without external delivery")
def _():
    alert = sms_alert()
    with patch.object(sn, "validate_sms_settings", return_value=True), \
         patch.object(sn.SMSNotification, "get_recipients_no_list",
                      return_value=["TEST-NUMBER"]), \
         patch.object(sn, "send_sms") as send:
        alert.send(document())
        send.assert_called_once()
        assert "Telegram regression test" in send.call_args.kwargs["msg"]


@test("16 SMS disabled gateway")
def _():
    with patch.object(sn, "validate_sms_settings", return_value=False), \
         patch.object(sn, "send_sms") as send:
        sms_alert().send(document())
        send.assert_not_called()


@test("17 Date notification disabled")
def _():
    alert = frappe.get_doc({
        "doctype": "Date Notification",
        "doctype_name": "ToDo",
        "enable": 0,
    })
    assert alert.get_documents_for_today() == []


@test("18 Date field discovery")
def _():
    fields = dn.get_date_fields("ToDo")
    assert isinstance(fields, list)
    assert any(f["fieldname"] == "date" for f in fields)


@test("19 Date condition false")
def _():
    alert = frappe.get_doc({
        "doctype": "Date Notification",
        "doctype_name": "ToDo",
        "condition": "doc.status == 'Closed'",
    })
    with patch.object(dn.DateNotification,
                      "creat_extra_notification_log") as log:
        dn.evaluate_alert(document(), alert)
        log.assert_not_called()


@test("20 Date condition true")
def _():
    alert = frappe.get_doc({
        "doctype": "Date Notification",
        "doctype_name": "ToDo",
        "condition": "doc.status == 'Open'",
    })
    with patch.object(dn.DateNotification,
                      "creat_extra_notification_log") as log:
        dn.evaluate_alert(document(), alert)
        log.assert_called_once()


@test("21 Telegram notification log")
def _():
    doc = document()
    doc.message_notification = "Test"
    doc.from_user = "Administrator"
    doc.party_type = "User"
    doc.to_party = "Administrator"

    log = Mock()
    with patch.object(frappe, "new_doc", return_value=log):
        tn.creat_extra_notification_log(doc)
        assert log.type == "Telegram"
        assert log.status == "Closed"
        log.insert.assert_called_once_with(ignore_permissions=True)


@test("22 Scheduler hooks registered")
def _():
    hooks = frappe.get_hooks("scheduler_events")
    daily = hooks.get("daily", [])
    for module in (tn, sn, dn):
        assert module.__name__ + ".trigger_daily_alerts" in daily



@test("23 Telegram distinct recipients preserved")
def _():
    from copy import copy
    from unittest.mock import patch

    original_get_doc = frappe.get_doc

    def mock_recipient_lookup(*args, **kwargs):
        if (
            len(args) >= 2
            and args[0] == "Telegram User Settings"
            and args[1] == "SECOND-TEST-RECIPIENT"
        ):
            original = original_get_doc(
                "Telegram User Settings",
                "tg-test-recipient",
            )

            simulated = copy(original)
            simulated.name = "SECOND-TEST-RECIPIENT"
            return simulated

        return original_get_doc(*args, **kwargs)

    with patch.object(
        frappe, "get_doc",
        side_effect=mock_recipient_lookup,
    ):
        alert = telegram_alert(dynamic_recipients=1)
        with patch.object(
            tn.TelegramNotification,
            "get_dynamic_recipients",
            return_value=["SECOND-TEST-RECIPIENT", recipient],
        ), patch("erpnext_telegram_integration.outbox.queue_rule") as send, \
             patch.object(tn, "creat_extra_notification_log"):
            doc = document()
            doc.allocated_to = frappe.db.get_value(
                "Telegram User Settings", recipient, "telegram_user"
            )
            with patch.object(tn, "get_doc_fields", return_value=[
                {"fieldname": "allocated_to", "field_options": "User"}
            ]):
                alert.send(doc)
            assert send.call_count == 2
            recipients = [
                call.args[2].name
                for call in send.call_args_list
            ]
            assert recipients == [
                recipient, "SECOND-TEST-RECIPIENT"
            ]


@test("24 Dynamic recipient search continues")
def _():
    alert = telegram_alert(dynamic_recipients=1)
    fields = [
        {
            "fieldname": "invalid_reference",
            "field_get_value": "invalid_type",
        },
        {
            "fieldname": "allocated_to",
            "field_options": "User",
        },
    ]

    doc = document()
    doc.allocated_to = "Administrator"

    with patch.object(
        tn, "get_doc_fields", return_value=fields
    ), patch.object(
        frappe, "get_all",
        return_value=[frappe._dict(name=recipient)]
    ) as lookup:
        result = alert.get_dynamic_recipients(doc)
        assert result == [recipient]
        lookup.assert_called_once()
        assert lookup.call_args.kwargs["filters"] == {
            "party": "User",
            "telegram_user": "Administrator",
        }


passed = sum(r["status"] == "PASS" for r in results)
failed = len(results) - passed

print("\n===== REGRESSION SUMMARY =====")
print(json.dumps(results, indent=2))
print(f"TOTAL={len(results)} PASS={passed} FAIL={failed}")

frappe.db.rollback()

if failed:
    raise AssertionError(f"{failed} regression checks failed")

print("TELEGRAM_REGRESSION_PASS")
