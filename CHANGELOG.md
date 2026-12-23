# Changelog

## 16.1.0 — 2026-12-23

- Add a persistent, transactional outbox for automatic Telegram document rules
  and a trusted server-side integration API.
- Enqueue idempotently; revalidate identity, actor and document permissions at
  dispatch. Fail closed if queued document or rule content has changed.
- Handle explicit Telegram rate limiting with bounded retry; represent uncertain
  network delivery without automatic resend.
- Consume private Telegram verification updates centrally with a transactional
  offset and durable candidate state; avoid independent polling by the UI.
- Add a System Manager outbox view and an acceptance runner with 18 suites plus
  fixture setup/cleanup, per-suite logs, timeouts, JSON and JUnit results.
- Correct the historical security test fixture so chat matching starts without a
  previous candidate; extend wrong-code, repeated-chat and ambiguity assertions.
- Update installation and operation guidance. No LDAP integration.

Validation: 18/18 suites passed on Frappe/ERPNext v16, including mocked rule and
consumer database integration. A live outbox API call was repeated with the same
key; one outbox ID, one successful delivery attempt and receipt were observed.
Fresh live automatic document notification and chat re-verification were
explicitly not repeated for this release. They are not recorded as passes.

## 16.0.1 — 2026-12-08

Previous maintained v16 release: package compatibility, recipient authorization,
protected chat verification, document field permissions and template isolation.
