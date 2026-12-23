# ERPNext Telegram Integration

Telegram document notifications and a server-side integration API for Frappe/ERPNext v16.
This maintained fork is based on the original MIT-licensed ERPNext Telegram integration.

## Version 16.1.0

- Durable transactional outbox for automated document notifications and trusted integrations.
- Centralized polling of Telegram updates for private-chat verification.
- Recipient-specific access checks and permission-filtered document rendering.
- Idempotent enqueueing, controlled rate-limit retry, and explicit uncertain-delivery states.
- System Manager outbox view; existing direct manual sending, SMS and date notifications remain available.

See [release notes](docs/releases/v16.1.0.md), [changelog](CHANGELOG.md) and
[operations and testing](docs/operations.md).

## Installation

This branch is for Frappe v16 (`>=16.0.0,<17.0.0`). Python requirements are
declared in `pyproject.toml` and `requirements.txt`. Do not upgrade the Telegram
library independently of those constraints. Use the same Node.js/Yarn environment
as the existing Bench.

New installation, from a configured v16 bench as its unprivileged bench owner:

```bash
bench get-app --branch version-16 https://github.com/bebbo666/erpnext_telegram.git
bench --site YOUR_SITE install-app erpnext_telegram_integration
bench build --app erpnext_telegram_integration
```

For an existing installation, take a tested backup including files; use a
maintenance window with the web processes, scheduler and workers stopped.
Update the existing checkout without discarding local changes, update the
editable Python package and run the dependency check, site migration, app asset
build and cache clear. Restart according to the existing service manager.
Do not start a second polling client or configure a webhook for the same bot.
Use the known-good version/tag for reproducible deployments.

## Configure Telegram

1. Create a Telegram bot and store its token in **Telegram Settings** (Password field).
   Use exactly one settings record per bot token.
2. Open **Telegram User Settings**, select the correct ERPNext identity and the bot,
   and save. Private verified recipients must map to an enabled ERPNext User.
   User, Employee and Contact mappings are supported when the linked user is valid.
   External identities without an authorized user mapping and group chats cannot
   receive protected document notifications. No LDAP integration.
3. Generate a verification code. Send it only in the private chat with the bot.
   Wait for the scheduled update consumer (normally about a minute), then choose
   **Get Chat ID**. The code expires after 15 minutes; ambiguous or stale codes
   are rejected. Do not copy tokens or verification codes into tickets or logs.
4. Create a **Telegram Notification** for the desired document event and recipient.
   Use simple comparisons of recipient-visible document fields in conditions and
   the restricted template language for rendering. Existing rules relying on
   unrestricted Python/Jinja or group recipients need review. Enable attachments
   only when the recipient can read the referenced document.
5. The notification is queued in **Telegram Outbox**. It is not a guarantee of
   delivery until the worker reports `Sent`. The user must be authorized again
   at delivery time; stale documents/rules or changed identities are rejected.
   The manual **Send To Telegram** action still sends synchronously.

The **SMS Notification** and **Date Notification** features are retained.
Configure the SMS gateway in Frappe SMS Settings, SMS recipients in SMS Notification,
and date fields/conditions in Date Notification. Existing gateway and date-email
behavior is unchanged by the Telegram outbox.

## Integrate another app

Use the trusted Python interface, not a public HTTP method:

```python
from erpnext_telegram_integration.api import notify_user

outbox_ids = notify_user(
    user="user@example.invalid",
    message="Your delivery has arrived.",
    idempotency_key="shipment:example:delivered",
    reference_doctype="Purchase Order",
    reference_name="PO-EXAMPLE",
)
```

The caller must have System Manager permissions. Use a stable application event
key (1–200 characters). Identical retries return the same outbox IDs; changing
the payload with the same key is rejected. The key is scoped to the calling
actor, target user and recipient. The caller owns commit/rollback. This interface
is for non-confidential text; use document rules for permission-specific
rendering. The maximum message length is 1500 characters before links and
2000 characters at dispatch. A returned empty list means no eligible recipients
were queued. Never interpret returned IDs as a confirmed delivery.

## License

MIT. Original upstream authorship retained.
