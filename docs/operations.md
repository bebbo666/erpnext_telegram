# Operation and regression testing

## Upgrade checklist

- Back up database, site configuration, public/private files, and source
  revision. For container deployments, take a tested snapshot when appropriate.
  Restoring an old snapshot loses later writes.
- Ensure no active users or jobs change documents, then enable maintenance and
  pause the scheduler. Stop only the intended web/scheduler/worker services;
  keep database and Redis reachable.
- Run all Bench/Git/Python commands as the bench owner, **not root**. When
  switching from an administrative SSH user to the bench owner, change to a
  directory the target owner can access before running tools.
- Resolve the known supported Node.js installation before making changes.
  The owner's NVM version directory may not be inherited by non-interactive
  shells. Verify `node --version` and `yarn --version`; use that PATH through
  the asset build. Do not silently install/upgrade Node as a side effect.
- Update the app checkout and editable package metadata, check dependencies,
  migrate the intended site, build app assets with readable static-file
  permissions, and clear the site cache. Do not rerun installation from the
  previous base commit if migration succeeded but the build failed:
  verify the committed source and resume the missing build.
- Run offline transport regression under maintenance. Only after successful
  cleanup and test completion restore previous maintenance flags and service
  states (do not enable a previously disabled scheduler).

## Acceptance runner

The test runner lives in `tests/run_acceptance.py`. It must be run as the owner
of a real Frappe site in confirmed maintenance, with web and workers stopped,
a local database and Redis, and an external backup. The maintenance confirmation
flag is an operator assertion, not an OS-level process-stop mechanism.

```bash
cd /path/to/bench
env/bin/python apps/erpnext_telegram_integration/tests/run_acceptance.py \
    --bench "$PWD" --site YOUR_SITE \
    --output /private/acceptance/run-unique-name \
    --maintenance-confirmed
```

The runner uses synthetic records and mock transports. It blocks non-local
Python socket/DNS access as a second safeguard, but is not a general OS network
sandbox. Reserved fixture identities must not exist before the test. Each suite
runs in an independent process with a timeout. The runner continues after
failures, then performs cleanup; selected table fingerprints are checked
against the baseline. The fixtures are not a full database checksum.
Inspect individual logs, results.json, summary.json, junit.xml and verdict.json.
If cleanup fails or the process is killed, do not restart automatically:
inspect and reconcile exact fixture records first. Keep reports private.

## Queue and scheduler

Two cron hooks run every minute: `outbox.dispatch` and `update_consumer.poll`.
Verify scheduler enablement and the short worker. Prevent multiple settings
records using the same bot token or parallel getUpdates/webhook clients.

| State | Action |
| --- | --- |
| Pending | Await scheduled dispatch or explicit rate-limit backoff |
| Sending | Worker owns the attempt; do not create a replacement |
| Sent | Telegram accepted the message |
| Failed | Inspect sanitized error_code and permissions/configuration |
| Uncertain | Investigate manually; do not retry automatically |

Only an exhausted explicit rate-limit failure with retained payload and unchanged
recipient identity can be manually retried through the authorized outbox action.
After a worker is lost for more than ten minutes, a stuck Sending entry is
marked Uncertain. Network errors after possible acceptance are also Uncertain.
Exactly-once delivery cannot be guaranteed by the remote transport.

No verification codes or incoming message texts are stored by the consumer.
Keep bot tokens in Password fields. API messages and temporary queued payloads
must be non-confidential; successful or definitive failed/uncertain rows have
their payload cleared, except for retryable rate-limit payloads where required.
Review permissions and retention of operational metadata. The user must remain
eligible for the whole queue lifetime.

## Live checks (explicit operator consent)

Enqueue an identifiable non-sensitive message using the server-side API and
repeat the same call with the same idempotency key. Expect the same IDs, one
attempt per recipient, Sent and receipt in Telegram. Check real document rules
separately with a dedicated test rule and synthetic document; disable the rule
after delivery. A fresh chat verification also requires a message from the
recipient's private Telegram account. Never report skipped checks as passed.
