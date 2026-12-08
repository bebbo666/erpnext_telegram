# Copyright (c) 2019, Youssef Restom and contributors
import asyncio
import hashlib
import hmac
import secrets

import frappe
import telegram

from frappe import _
from frappe.model.document import Document
from frappe.utils import add_to_date, cint, get_datetime, now_datetime

from ..telegram_settings.telegram_settings import bot_token, resolve_recipient_user


DOCTYPE = "Telegram User Settings"
VERIFICATION_MINUTES = 15

IDENTITY_FIELDS = (
    "party",
    "telegram_user",
    "telegram_settings",
    "is_group_chat",
)

PROTECTED_FIELDS = (
    "telegram_chat_id",
    "verification_hash",
    "verification_expires_at",
    "verified_at",
    "verified_user",
    "verification_user",
)


class TelegramUserSettings(Document):
    def validate(self):
        previous = self.get_doc_before_save()

        self.telegram_token = None

        if not previous:
            for field in PROTECTED_FIELDS:
                self.set(field, None)
            return

        changed = any(
            str(self.get(field) or "")
            != str(previous.get(field) or "")
            for field in IDENTITY_FIELDS
        )

        if changed:
            for field in PROTECTED_FIELDS:
                self.set(field, None)
        else:
            for field in PROTECTED_FIELDS:
                self.set(field, previous.get(field))


def hash_code(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def new_code(is_group_chat=False):
    code = secrets.token_hex(20)
    return "/" + code if is_group_chat else code


def check_expiry(expires_at):
    return bool(
        expires_at
        and get_datetime(expires_at) > now_datetime()
    )


def chat_type_matches(chat_type, is_group_chat):
    if cint(is_group_chat):
        return chat_type in ("group", "supergroup")
    return chat_type == "private"


def get_recipient(name):
    frappe.only_for("System Manager")

    doc = frappe.get_doc(DOCTYPE, name)
    doc.check_permission("write")

    return doc


def lock_recipient(name):
    """Load the current recipient under a database write lock."""
    frappe.only_for("System Manager")

    doc = frappe.get_doc(
        DOCTYPE,
        name,
        for_update=True,
    )

    doc.check_permission("write")

    return doc


@frappe.whitelist(methods=["POST"])
def generate_telegram_token(name):
    doc = lock_recipient(name)

    user = resolve_recipient_user(doc)
    code = new_code(cint(doc.is_group_chat))

    frappe.db.set_value(
        DOCTYPE,
        doc.name,
        {
            "telegram_token": None,
            "verification_hash": hash_code(code),
            "verification_user": user,
            "verification_expires_at": add_to_date(
                now_datetime(),
                minutes=VERIFICATION_MINUTES,
            ),
        },
    )

    return {
        "code": code,
        "valid_minutes": VERIFICATION_MINUTES,
        "bot_name": frappe.db.get_value(
            "Telegram Settings",
            doc.telegram_settings,
            "bot_name",
        ),
    }


async def find_verified_chat(
    token,
    expected_hash,
    is_group_chat,
):
    async with telegram.Bot(token=token) as bot:
        updates = await bot.get_updates(
            limit=100,
            timeout=0,
            allowed_updates=["message"],
        )

        matches = set()

        for update in updates:
            message = update.message

            if not message or not message.text:
                continue

            if not chat_type_matches(
                message.chat.type,
                is_group_chat,
            ):
                continue

            actual_hash = hash_code(message.text.strip())

            if hmac.compare_digest(
                actual_hash,
                expected_hash,
            ):
                matches.add(str(message.chat_id))

        if len(matches) == 1:
            return matches.pop()

        return None


@frappe.whitelist(methods=["POST"])
def get_chat_id_button(name):
    doc = get_recipient(name)

    user = resolve_recipient_user(doc)
    if doc.verification_user != user:
        frappe.throw(_("Telegram identity changed; generate a new code"))
    expected_hash = doc.verification_hash

    if not expected_hash or not check_expiry(
        doc.verification_expires_at
    ):
        frappe.throw(
            _("Verification code missing or expired")
        )

    identity = tuple(
        doc.get(field) for field in IDENTITY_FIELDS
    )

    try:
        chat_id = asyncio.run(
            find_verified_chat(
                bot_token(doc.telegram_settings),
                expected_hash,
                doc.is_group_chat,
            )
        )
    except Exception:
        raise frappe.ValidationError(
            _("Telegram verification failed")
        ) from None

    if not chat_id:
        frappe.throw(
            _("No unique matching Telegram chat found")
        )

    try:
        current = lock_recipient(name)
    except frappe.QueryDeadlockError:
        # A concurrent transaction may have changed the recipient
        # after the initial verification snapshot was read.
        # Abort this request and let Frappe roll back the transaction.
        raise frappe.ValidationError(
            _("Verification request is no longer valid")
        ) from None

    if (
        current.verification_user != user
        or resolve_recipient_user(current) != user
        or not current.verification_hash
        or not hmac.compare_digest(
            current.verification_hash,
            expected_hash,
        )
        or not check_expiry(
            current.verification_expires_at
        )
        or identity != tuple(
            current.get(field)
            for field in IDENTITY_FIELDS
        )
    ):
        frappe.throw(
            _("Verification request is no longer valid")
        )

    frappe.db.set_value(
        DOCTYPE,
        current.name,
        {
            "telegram_chat_id": chat_id,
            "telegram_token": None,
            "verification_hash": None,
            "verification_expires_at": None,
            "verified_at": now_datetime(),
            "verified_user": user,
            "verification_user": None,
        },
    )

    return {"verified": True}
