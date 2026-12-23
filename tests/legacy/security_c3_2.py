import unittest
from types import SimpleNamespace
from erpnext_telegram_integration.decision import condition_matches, event_visible, dynamic_visible

class DecisionTests(unittest.TestCase):
    def test_72(self):
        self.assertTrue(condition_matches('doc.status == "Open"', {'status':'Open'}))
    def test_73(self):
        self.assertFalse(condition_matches('True or doc.secret == 1', {}))
        self.assertFalse(condition_matches('doc.get("secret")', {}))
    def test_74(self):
        # Decision snapshots must omit masked fields; this tests the consumer.
        self.assertFalse(condition_matches('doc.secret != "XXXXX"', {}))
    def test_75(self):
        self.assertTrue(condition_matches('doc.amount > 100', {'amount':200}))
        self.assertFalse(condition_matches('doc.amount > 100', {}))
    def test_76(self):
        class Alert(dict):
            event='Value Change'
        self.assertFalse(event_visible(Alert(value_changed='secret'), {}))
    def test_77(self):
        class Alert(dict):
            event='Days Before'
        self.assertFalse(event_visible(Alert(date_changed='secret'), {}))
    def test_78(self):
        recipient=SimpleNamespace(party='User',telegram_user='u')
        fields=[{'fieldname':'target','field_get_value':'kind'}]
        self.assertFalse(dynamic_visible(fields,recipient,{'target':'u'}))
        self.assertTrue(dynamic_visible(fields,recipient,{'target':'u','kind':'User'}))

if __name__=='__main__': unittest.main(verbosity=2)
