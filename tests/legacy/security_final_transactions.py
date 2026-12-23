import os
import sys
import time
import select
import subprocess
import importlib

from unittest.mock import patch

import frappe

SITE = __import__("os").environ["TG_TEST_SITE"]
RECIPIENT = "tg-test-recipient"

MODULE = (
    "erpnext_telegram_integration."
    "erpnext_telegram_integration.doctype."
    "telegram_user_settings.telegram_user_settings"
)


def initialize():
    frappe.init(site=SITE, sites_path=".")
    frappe.connect()
    frappe.set_user("Administrator")


def worker():
    initialize()

    try:
        us = importlib.import_module(MODULE)

        frappe.db.sql(
            "SET SESSION innodb_lock_wait_timeout = 10"
        )

        print("WORKER_READY", flush=True)

        started = time.monotonic()

        doc = us.lock_recipient(RECIPIENT)

        elapsed = time.monotonic() - started

        assert doc.name == RECIPIENT

        print(
            f"WORKER_LOCK_ACQUIRED {elapsed:.3f}",
            flush=True,
        )

    finally:
        frappe.db.rollback()
        frappe.destroy()


def read_line(process, timeout=15):
    ready, _, _ = select.select(
        [process.stdout],
        [],
        [],
        timeout,
    )

    if not ready:
        raise TimeoutError("Worker response timeout")

    line = process.stdout.readline().strip()

    if not line:
        raise RuntimeError("Worker exited unexpectedly")

    return line


def test_parallel_lock(us):
    print("===== 58 CONCURRENT TRANSACTIONS =====")

    process = None

    try:
        frappe.db.rollback()

        doc = us.lock_recipient(RECIPIENT)

        assert doc.telegram_chat_id
        assert doc.verified_at
        assert not doc.verification_hash

        process = subprocess.Popen(
            [
                sys.executable,
                os.path.abspath(__file__),
                "--worker",
            ],
            stdout=subprocess.PIPE,
            stderr=None,
            text=True,
            bufsize=1,
        )

        line = read_line(process)

        assert line == "WORKER_READY", line

        ready, _, _ = select.select(
            [process.stdout],
            [],
            [],
            2,
        )

        assert not ready, (
            "Second transaction did not wait for lock"
        )

        assert process.poll() is None

        print("PASS: Concurrent transaction blocked")

        frappe.db.rollback()

        line = read_line(process)

        assert line.startswith(
            "WORKER_LOCK_ACQUIRED "
        ), line

        elapsed = float(line.split()[-1])

        assert elapsed >= 1.5, elapsed

        assert process.wait(timeout=15) == 0

        print("PASS: Lock released after rollback")
        print("PASS: Independent database connection")
        print("PASS: 58 Concurrent database locking")

    finally:
        frappe.db.rollback()

        if process and process.poll() is None:
            process.kill()
            process.wait()


def make_snapshot(us):
    original = frappe.get_doc(
        us.DOCTYPE,
        RECIPIENT,
    )

    previous = frappe.get_doc(
        original.as_dict()
    )

    current = frappe.get_doc(
        original.as_dict()
    )

    previous.verification_hash = "SYNTHETIC_HASH"

    previous.verification_expires_at = (
        frappe.utils.add_to_date(
            frappe.utils.now_datetime(),
            minutes=15,
        )
    )

    current.verification_hash = (
        previous.verification_hash
    )

    current.verification_expires_at = (
        previous.verification_expires_at
    )

    return previous, current


def test_identity_invalidation(us):
    print("===== 59 IDENTITY INVALIDATION =====")

    changes = {
        "party": "Employee",
        "telegram_user": "SYNTHETIC-OTHER-USER",
        "telegram_settings": "SYNTHETIC-OTHER-BOT",
        "is_group_chat": 1,
    }

    for field, value in changes.items():
        previous, current = make_snapshot(us)

        current.set(field, value)

        with patch.object(
            current,
            "get_doc_before_save",
            return_value=previous,
        ):
            current.validate()

        for protected in us.PROTECTED_FIELDS:
            assert not current.get(protected), (
                field,
                protected,
            )

        assert not current.telegram_token

        print("PASS: Identity change:", field)

    print("PASS: 59 Identity invalidation")


def test_protected_fields(us):
    print("===== 60 PROTECTED FIELDS =====")

    previous, current = make_snapshot(us)

    current.telegram_chat_id = "999999999"
    current.verification_hash = "MANIPULATED"
    current.verification_expires_at = None
    current.verified_at = None
    current.telegram_token = "UNAUTHORIZED"

    with patch.object(
        current,
        "get_doc_before_save",
        return_value=previous,
    ):
        current.validate()

    for field in us.PROTECTED_FIELDS:
        assert current.get(field) == previous.get(field)

        print("PASS: Protected field:", field)

    assert not current.telegram_token

    print("PASS: Legacy token rejected")

    previous, current = make_snapshot(us)

    with patch.object(
        current,
        "get_doc_before_save",
        return_value=None,
    ):
        current.validate()

    for field in us.PROTECTED_FIELDS:
        assert not current.get(field)

    print("PASS: New recipient cannot inject chat ID")
    print("PASS: 60 Protected field validation")


def main():
    initialize()

    try:
        us = importlib.import_module(MODULE)

        test_parallel_lock(us)
        test_identity_invalidation(us)
        test_protected_fields(us)

        print("===== FINAL STATE =====")

        doc = frappe.get_doc(
            us.DOCTYPE,
            RECIPIENT,
        )

        assert doc.telegram_chat_id
        assert doc.verified_at
        assert not doc.verification_hash

        print("PASS: Existing recipient preserved")
        print("SECURITY_FINAL_TRANSACTIONS_PASS")

    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    if "--worker" in sys.argv:
        worker()
    else:
        main()
