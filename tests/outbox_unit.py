"""Mock transport and database boundary tests; never contact Telegram."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, AsyncMock
from datetime import datetime, timedelta
import json
import frappe
import telegram
from erpnext_telegram_integration import outbox as o

class OutboxTests(unittest.TestCase):
    def run_case(self, exception=None, *, status='Pending', attempts=0, changed=False):
        now=datetime(2026,1,1)
        row=NS(status=status, attempts=attempts, next_attempt=now-timedelta(seconds=1), recipient='synthetic', actor='Administrator', identity='original', payload=json.dumps(dict(message='test',reference_doctype=None,reference_name=None)))
        recipient=NS(telegram_settings='synthetic',telegram_chat_id='123')
        def get_doc(dt,*args,**kwargs):
            return row if dt==o.DT else recipient
        def set_value(dt,name,values):
            for k,v in values.items(): setattr(row,k,v)
        with patch.object(frappe,'get_doc',side_effect=get_doc), patch.object(frappe.db,'set_value',side_effect=set_value), patch.object(frappe.db,'get_value',return_value=1), patch.object(frappe.db,'commit'), patch.object(frappe.db,'rollback'), patch.object(o,'now_datetime',return_value=now), patch.object(o,'identity',return_value='changed' if changed else 'original'), patch.object(o.settings,'bot_token',return_value='synthetic'), patch.object(o.settings,'_deliver',new_callable=AsyncMock) as send:
            send.side_effect=exception
            o.process('synthetic')
            return row,send.await_count
    def test_success(self):
        r,n=self.run_case(); self.assertEqual((r.status,n),('Sent',1)); self.assertEqual(r.payload,'')
    def test_rate_limit(self):
        r,n=self.run_case(telegram.error.RetryAfter(30)); self.assertEqual((r.status,n),('Pending',1)); self.assertEqual(r.error_code,'rate_limit')
    def test_exhausted(self):
        r,n=self.run_case(telegram.error.RetryAfter(30),attempts=4); self.assertEqual((r.status,n),('Failed',1)); self.assertTrue(r.payload)
    def test_rejected(self):
        r,n=self.run_case(telegram.error.Forbidden('synthetic')); self.assertEqual((r.status,n),('Failed',1))
    def test_uncertain(self):
        r,n=self.run_case(TimeoutError()); self.assertEqual((r.status,n),('Uncertain',1))
    def test_identity_change(self):
        r,n=self.run_case(changed=True); self.assertEqual((r.status,n),('Failed',0))
    def test_already_claimed(self):
        r,n=self.run_case(status='Sending'); self.assertEqual((r.status,n),('Sending',0))

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(OutboxTests))
    if not result.wasSuccessful(): raise AssertionError('Outbox unit tests failed')
