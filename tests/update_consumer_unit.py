"""Offline consumer tests: synthetic updates, no Telegram or database writes."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, AsyncMock
from erpnext_telegram_integration import update_consumer as c

class ConsumerTests(unittest.TestCase):
    def run_page(self, updates, offset=10, candidate=None, valid=True, user='user'):
        row=NS(verification_hash=c.verification.hash_code('code'), verification_expires_at='future', is_group_chat=False, verification_user='user', get=lambda k: candidate)
        state={'candidate':candidate,'offset':offset}
        row.get=lambda k: state['candidate']
        def write(dt,name,field,value,**kw):
            state['offset' if field=='update_offset' else 'candidate']=value
        with patch.object(c.frappe,'get_doc',side_effect=lambda dt,*a,**kw: {'update_offset':offset} if dt=='Telegram Settings' else row), patch.object(c.frappe,'get_all',return_value=['recipient']), patch.object(c.frappe.db,'set_value',side_effect=write), patch.object(c,'bot_token',return_value='synthetic'), patch.object(c,'fetch',new_callable=AsyncMock,return_value=updates), patch.object(c.verification,'check_expiry',return_value=valid), patch.object(c,'resolve_recipient_user',return_value=user):
            count=c.consume('bot')
        return count,state
    @staticmethod
    def update(i,chat='123',kind='private'):
        return NS(update_id=i,message=NS(text='code',chat=NS(type=kind),chat_id=chat))
    def test_candidate(self):
        self.assertEqual(self.run_page([self.update(10)]),(1,{'candidate':'123','offset':'11'}))
    def test_stale(self):
        self.assertEqual(self.run_page([self.update(9)])[1]['candidate'],None)
    def test_ambiguous(self):
        self.assertEqual(self.run_page([self.update(11,'456'),self.update(10)])[1]['candidate'],'AMBIGUOUS')
    def test_group(self):
        self.assertIsNone(self.run_page([self.update(10,kind='group')])[1]['candidate'])
    def test_expired(self):
        self.assertIsNone(self.run_page([self.update(10)],valid=False)[1]['candidate'])
    def test_changed_identity(self):
        self.assertIsNone(self.run_page([self.update(10)],user='other')[1]['candidate'])
    def test_empty(self):
        self.assertEqual(self.run_page([]),(0,{'candidate':None,'offset':'10'}))

if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ConsumerTests))
    if not result.wasSuccessful(): raise AssertionError('Consumer tests failed')
