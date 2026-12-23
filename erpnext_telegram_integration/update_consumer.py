"""Bounded, transactional Telegram update ingestion for private verification.

No message bodies or verification codes are persisted. Offset advances only
with the corresponding database transaction. One consumer per settings row.
"""
import asyncio
import hmac
import frappe
import telegram
from frappe.utils import now_datetime
from .erpnext_telegram_integration.doctype.telegram_settings.telegram_settings import bot_token, resolve_recipient_user
from .erpnext_telegram_integration.doctype.telegram_user_settings import telegram_user_settings as verification

async def fetch(token, offset):
    async with telegram.Bot(token=token) as bot:
        return await bot.get_updates(offset=offset or None, limit=100, timeout=0, allowed_updates=['message'])


def consume(settings_name):
    # Hold the settings lock through the bounded request and commit; never
    # acknowledge a page before its verification candidates are durable.
    settings = frappe.get_doc('Telegram Settings', settings_name, for_update=True)
    offset = int(settings.get('update_offset') or 0)
    updates = asyncio.run(fetch(bot_token(settings_name), offset))
    for update in sorted(updates, key=lambda u: u.update_id):
        if update.update_id < offset:
            continue
        msg = update.message
        if msg and msg.text and msg.chat.type == 'private':
            hashed = verification.hash_code(msg.text.strip())
            names = frappe.get_all(verification.DOCTYPE, filters={'telegram_settings': settings_name, 'verification_hash': hashed}, pluck='name')
            for name in names:
                row = frappe.get_doc(verification.DOCTYPE, name, for_update=True)
                if (not row.verification_hash or not hmac.compare_digest(row.verification_hash, hashed)
                    or not verification.check_expiry(row.verification_expires_at) or row.is_group_chat):
                    continue
                try:
                    if resolve_recipient_user(row) != row.verification_user:
                        continue
                except frappe.PermissionError:
                    continue
                chat = str(msg.chat_id)
                candidate = row.get('verification_candidate')
                value = chat if not candidate or candidate == chat else 'AMBIGUOUS'
                frappe.db.set_value(verification.DOCTYPE, name, 'verification_candidate', value, update_modified=False)
        offset = update.update_id + 1
    frappe.db.set_value('Telegram Settings', settings_name, 'update_offset', str(offset), update_modified=False)
    return len(updates)


def poll():
    if frappe.conf.maintenance_mode or frappe.conf.pause_scheduler:
        return
    bots = {}
    for name in frappe.get_all('Telegram Settings', pluck='name'):
        try:
            token = bot_token(name)
            bots.setdefault(token, []).append(name)
        except Exception:
            frappe.logger('telegram').warning('Telegram bot configuration unavailable')
    for names in bots.values():
        if len(names) != 1:
            frappe.logger('telegram').warning('Duplicate bot configuration: polling skipped')
            continue
        name = names[0]
        try:
            for _ in range(5):
                count = consume(name)
                frappe.db.commit()
                if count < 100:
                    break
        except Exception:
            frappe.db.rollback()
            frappe.logger('telegram').warning('Telegram update ingestion failed')
