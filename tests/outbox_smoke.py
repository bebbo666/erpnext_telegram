import frappe
from erpnext_telegram_integration import outbox
assert frappe.db.exists('DocType',outbox.DT)
assert outbox.digest({'a':1,'b':2})==outbox.digest({'b':2,'a':1})
assert outbox.digest('a')!=outbox.digest('b')
for message,key in [('', 'a'),('x',''),('x'*1501,'a')]:
 try: outbox.notify_user('Guest',message,idempotency_key=key)
 except ValueError: pass
 else: raise AssertionError('Invalid input accepted')
assert outbox.notify_user('Guest','synthetic',idempotency_key='test')==[]
print('OUTBOX_SMOKE_PASS')
