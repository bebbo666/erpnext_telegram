import frappe
import importlib
from unittest.mock import patch, AsyncMock
from contextlib import ExitStack
from frappe.utils import now_datetime, add_to_date
from security_final_fields import make_document, temporary_fields, USER, SECRET, PUBLIC

BASE='erpnext_telegram_integration.erpnext_telegram_integration.doctype.'
tn=importlib.import_module(BASE+'telegram_notification.telegram_notification')
ts=importlib.import_module(BASE+'telegram_settings.telegram_settings')
us=importlib.import_module(BASE+'telegram_user_settings.telegram_user_settings')

def main():
    frappe.init(site=__import__("os").environ["TG_TEST_SITE"],sites_path='.')
    frappe.connect()
    try:
        frappe.set_user('Administrator')
        roles=frappe.get_roles
        def limited(user=None,*a,**kw):
            return ['All','Desk User','Purchase User'] if (user or frappe.session.user)==USER else roles(user,*a,**kw)
        field=frappe.get_meta('Purchase Order').get_field('supplier_name')
        def run(condition, expected, event='New', dynamic=False, both=False):
            doc=make_document()
            doc.supplier_name=USER if dynamic else SECRET
            recipients={'limited':frappe._dict(name='limited',party='User',telegram_user=USER,verified_user=USER,verified_at=now_datetime(),is_group_chat=0), 'admin':frappe._dict(name='admin',party='User',telegram_user='Administrator',verified_user='Administrator',verified_at=now_datetime(),is_group_chat=0)}
            alert=frappe.get_doc(dict(doctype='Telegram Notification',document_type='Purchase Order',channel='Telegram',event=event,condition=condition,telegram_user=None if dynamic else 'limited',message='{{ doc.name }}',value_changed='supplier_name',date_changed='supplier_name'))
            lookup=frappe.get_doc
            def get_doc(*a,**kw):
                if len(a)>1 and a[0]=='Telegram User Settings': return recipients[a[1]]
                return lookup(*a,**kw)
            with patch.object(frappe,'get_doc',side_effect=get_doc), patch.object(frappe,'get_roles',side_effect=limited), patch.object(type(alert),'get_dynamic_recipients',return_value=['limited'] if dynamic else ['admin'] if both else []), patch.object(tn,'get_doc_fields',return_value=[dict(fieldname='supplier_name',field_options='User')]+([dict(fieldname='owner',field_options='User')] if both else [])), patch('erpnext_telegram_integration.outbox.queue_rule') as send, patch.object(tn,'creat_extra_notification_log'):
                if both: doc.owner='Administrator'
                count=alert.send_a_telegram_msg(doc,{})
                assert [c.args[2].name for c in send.call_args_list]==expected, send.call_args_list
                assert count==len(expected)
        run('doc.supplier == '+repr(PUBLIC),['limited']); print('PASS: 72')
        with temporary_fields((field,'permlevel',1)):
            run('doc.supplier_name == '+repr(SECRET),[]); print('PASS: 73')
            run('doc.supplier_name == '+repr(SECRET),['admin'],both=True); print('PASS: 75')
            run('True',[],event='Value Change'); print('PASS: 76')
            run('True',[],event='Days Before'); print('PASS: 77')
            run('True',[],dynamic=True); print('PASS: 78')
        cg,cs=frappe.cache.get_value,frappe.cache.set_value
        with temporary_fields((field,'permlevel',0),(field,'mask',1)), patch.object(frappe.cache,'get_value',side_effect=lambda k,*a,**kw: None if str(k).startswith('masked_fields::') else cg(k,*a,**kw)), patch.object(frappe.cache,'set_value',side_effect=lambda k,*a,**kw: None if str(k).startswith('masked_fields::') else cs(k,*a,**kw)):
            run('doc.supplier_name == '+repr(SECRET),[]); print('PASS: 74')
        for number,party in [(79,'Employee'),(80,'Contact')]:
            recipient=frappe._dict(party=party,telegram_user='synthetic',verified_user='old@example.invalid',verified_at=now_datetime(),is_group_chat=0)
            with patch.object(frappe.db,'get_value',side_effect=lambda dt,*a,**kw: 1 if dt=='User' else USER):
                try: ts.require_verified_user(recipient)
                except frappe.PermissionError: pass
                else: raise AssertionError('Changed mapping accepted')
            print('PASS:',number)
        print('PARTIAL_INTEGRATION_PASS: 72-80; 81-82 NOT RUN')
    finally:
        frappe.db.rollback(); frappe.destroy()

if __name__=='__main__': main()
