import sys, os, time, uuid, subprocess, tempfile, importlib
from pathlib import Path
from unittest.mock import patch
import frappe

SITE=__import__("os").environ["TG_TEST_SITE"]
BASE='erpnext_telegram_integration.erpnext_telegram_integration.doctype.'
us=importlib.import_module(BASE+'telegram_user_settings.telegram_user_settings')
ts=importlib.import_module(BASE+'telegram_settings.telegram_settings')
DT='Telegram User Settings'

def init():
    frappe.init(site=SITE, sites_path='.')
    frappe.connect(); frappe.set_user('Administrator')

def rejected(fn, exc):
    try: fn()
    except exc: return
    raise AssertionError('Expected rejection')

def worker(name, directory, index):
    init()
    try:
        frappe.db.sql('SET SESSION innodb_lock_wait_timeout = 15')
        real_lock = us.lock_recipient
        def fake(name):
            Path(directory, 'ready'+index).touch()
            deadline=time.monotonic()+20
            while not Path(directory,'go').exists():
                if time.monotonic()>deadline: raise TimeoutError('Barrier')
                time.sleep(.05)
            return real_lock(name)
        with patch.object(us,'lock_recipient',side_effect=fake):
            try:
                assert us.get_chat_id_button(name)=={'verified':True}
                frappe.db.commit(); print('CONSUMED',flush=True)
            except frappe.ValidationError as e:
                frappe.db.rollback()
                assert 'no longer valid' in str(e), str(e)
                print('REJECTED_STALE',flush=True)
    finally:
        frappe.db.rollback(); frappe.destroy()

def main():
    init(); name='TG-C3-TEST-'+os.environ['TG_TEST_RUN_ID']+'-'+uuid.uuid4().hex; processes=[]; created=False
    try:
        original=frappe.get_all(DT,fields=['name','telegram_chat_id','verified_user','verified_at'],order_by='name')
        bot='TG-SYNTHETIC'
        assert bot
        users=['tg-test-manager@example.invalid']
        assert users, 'Active non-Administrator user required'
        old=users[0]; new='Administrator'
        # db_insert bypasses autoname and hooks; unique isolated fixture only.
        doc=frappe.get_doc(dict(doctype=DT,name=name,party='User',telegram_user=old,telegram_settings=bot,is_group_chat=0))
        doc.db_insert(); created=True
        frappe.db.set_value(DT,name,{'verified_user':old,'verified_at':frappe.utils.now_datetime(),'telegram_chat_id':'987654320'})
        # Simulate changed external mapping without modifying an Employee/Contact.
        frappe.db.set_value(DT,name,{'party':'Employee','telegram_user':'synthetic-'+name})
        real_get=frappe.db.get_value
        def lookup(dt=None, *a, **kw):
            if dt is None:
                dt = kw.pop("doctype")
            if dt=='Employee' and a and a[0]=='synthetic-'+name: return new
            return real_get(dt,*a,**kw)
        with patch.object(frappe.db,'get_value',side_effect=lookup):
            rejected(lambda: ts.require_verified_user(frappe.get_doc(DT,name)),frappe.PermissionError)
            result=us.generate_telegram_token(name)
            frappe.db.set_value(DT,name,'verification_candidate','987654321')
            pending=frappe.get_doc(DT,name)
            assert pending.verification_user==new and pending.verification_hash==us.hash_code(result['code'])
            assert us.get_chat_id_button(name)=={'verified':True}
            verified=frappe.get_doc(DT,name)
            assert verified.verified_user==new and verified.telegram_chat_id=='987654321'
            assert not verified.verification_user and not verified.verification_hash and not verified.verification_expires_at
            assert ts.require_verified_user(verified)==new
        print('PASS: 81',flush=True)
        # Use a direct active User for the actual independent-process test.
        frappe.db.set_value(DT,name,{'party':'User','telegram_user':new})
        us.generate_telegram_token(name); frappe.db.set_value(DT,name,'verification_candidate','987654321'); frappe.db.commit()
        with tempfile.TemporaryDirectory(prefix='tg-c3-') as directory:
            for i in ('1','2'):
                processes.append(subprocess.Popen([sys.executable,os.path.abspath(__file__),'--worker',name,directory,i],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True))
            deadline=time.monotonic()+25
            while not all(Path(directory,'ready'+i).exists() for i in ('1','2')):
                if any(p.poll() is not None for p in processes): raise RuntimeError('Worker exited before barrier')
                if time.monotonic()>deadline: raise TimeoutError('Workers not ready')
                time.sleep(.05)
            Path(directory,'go').touch()
            results=[]
            for p in processes:
                out,_=p.communicate(timeout=30); print(out,end=''); assert p.returncode==0
                results.extend(line for line in out.splitlines() if line in ('CONSUMED','REJECTED_STALE'))
            assert sorted(results)==['CONSUMED','REJECTED_STALE'],results
        frappe.db.rollback()
        final=frappe.get_doc(DT,name)
        assert final.verified_user==new and final.telegram_chat_id=='987654321'
        assert not final.verification_hash and not final.verification_user and not final.verification_expires_at
        print('PASS: 82',flush=True)
        # Restrict migration enumeration to the fixture; never touch real recipients.
        from erpnext_telegram_integration.patches.v16_0.bind_verified_users import execute
        frappe.db.set_value(DT,name,{'verified_user':None})
        real_all=frappe.get_all
        def fixture_only(dt,*a,**kw):
            if dt==DT: return [name]
            return real_all(dt,*a,**kw)
        with patch.object(frappe,'get_all',side_effect=fixture_only):
            execute(); assert frappe.get_doc(DT,name).verified_user==new
            execute(); assert frappe.get_doc(DT,name).verified_user==new
        frappe.db.rollback()
        print('PASS: Synthetic legacy identity migration',flush=True)
    finally:
        for p in processes:
            if p.poll() is None: p.kill(); p.communicate()
        frappe.db.rollback()
        if created:
            frappe.db.delete(DT,{'name':name}); frappe.db.commit()
            assert not frappe.db.exists(DT,name)
            assert frappe.get_all(DT,fields=['name','telegram_chat_id','verified_user','verified_at'],order_by='name')==original
            print('PASS: Fixture removed; original recipients unchanged',flush=True)
        frappe.destroy()
    print('SECURITY_C3_FINAL_PASS')

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='--worker': worker(*sys.argv[2:])
    else: main()
