from contextlib import contextmanager
from unittest.mock import patch
import frappe

USER = 'tg-test-limited@example.invalid'
SECRET = 'TG-C3-OWNER-SECRET'

@contextmanager
def change(obj, **values):
    old = {k: obj.get(k) for k in values}
    try:
        for k,v in values.items(): obj.set(k,v)
        yield
    finally:
        for k,v in old.items(): obj.set(k,v)

def main():
    from erpnext_telegram_integration.secure_rendering import filtered_document
    meta = frappe.get_meta('Purchase Order')
    child = frappe.get_meta('Purchase Order Item')
    field = meta.get_field('supplier_name')
    child_field = child.get_field('item_name')
    rule = next(p for p in meta.permissions if p.role == 'Purchase Manager' and int(p.permlevel)==1 and p.read)
    original_roles = frappe.get_roles
    def roles(user=None,*a,**kw):
        if (user or frappe.session.user)==USER: return ['All','Desk User','Purchase User','Purchase Manager']
        return original_roles(user,*a,**kw)
    def doc(owner):
        return frappe.get_doc({'doctype':'Purchase Order','name':'TG-C3-SYNTHETIC','owner':owner,'supplier':'TG-PUBLIC','supplier_name':SECRET,'items':[{'doctype':'Purchase Order Item','item_code':'TG-ITEM','item_name':SECRET,'qty':1}]})
    def snap(owner): return filtered_document(doc(owner),USER)
    with patch.object(frappe,'get_roles',side_effect=roles), change(field,permlevel=1), change(rule,if_owner=1):
        assert snap(USER)['supplier_name']==SECRET
        print('PASS: 67 Owner read')
        assert 'supplier_name' not in snap('Administrator')
        print('PASS: 68 Non-owner denied')
        extra=frappe._dict(role='Purchase User',permlevel=1,read=1,if_owner=0)
        meta.permissions.append(extra)
        try:
            assert snap('Administrator')['supplier_name']==SECRET
        finally:
            meta.permissions.remove(extra)
        print('PASS: 69 Independent role grant')
        with change(child_field,permlevel=1):
            assert snap(USER)['items'][0]['item_name']==SECRET
            assert 'item_name' not in snap('Administrator')['items'][0]
        print('PASS: 70 Child ownership')
        # Bypass only the shared masking cache, not the masking implementation.
        get=frappe.cache.get_value; put=frappe.cache.set_value
        def cg(key,*a,**kw):
            return None if str(key).startswith('masked_fields::') else get(key,*a,**kw)
        def cp(key,*a,**kw):
            return None if str(key).startswith('masked_fields::') else put(key,*a,**kw)
        with change(rule,if_owner=0,mask=0), change(field,mask=1):
            mask_rule=frappe._dict(role='Purchase Manager',permlevel=1,read=0,mask=1,if_owner=1)
            meta.permissions.append(mask_rule)
            try:
                with patch.object(frappe.cache,'get_value',side_effect=cg), patch.object(frappe.cache,'set_value',side_effect=cp):
                    assert snap(USER)['supplier_name']==SECRET
                    value=snap('Administrator')['supplier_name']
                    assert value and SECRET not in str(value)
            finally:
                meta.permissions.remove(mask_rule)
        print('PASS: 71 Owner-dependent masking')
    assert not frappe.db.exists('Purchase Order','TG-C3-SYNTHETIC')
    assert frappe.session.user=='Administrator'
    print('SECURITY_C3_1_OWNER_TESTS_PASS')

if __name__=='__main__':
    frappe.init(site=__import__("os").environ["TG_TEST_SITE"],sites_path='.')
    frappe.connect()
    try:
        frappe.set_user('Administrator')
        main()
    finally:
        frappe.db.rollback()
        frappe.destroy()
