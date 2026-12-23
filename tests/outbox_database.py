"""Real MariaDB transaction/claim tests. Run only in the guarded maintenance test harness."""
import os, sys, uuid, subprocess, time, json
from pathlib import Path
from unittest.mock import patch, AsyncMock
import frappe
from frappe.utils import now_datetime
from erpnext_telegram_integration import outbox as o


def worker(name, marker):
    frappe.init(site=os.environ['TG_TEST_SITE'], sites_path='.')
    frappe.connect(); frappe.set_user('Administrator')
    try:
        async def send(*args):
            with open(marker,'a') as f: f.write('send\n')
            time.sleep(1)
        from types import SimpleNamespace
        real=frappe.get_doc
        def get_doc(dt,*a,**kw):
            if dt=='Telegram User Settings': return SimpleNamespace(telegram_settings='synthetic',telegram_chat_id='123')
            return real(dt,*a,**kw)
        with patch.object(frappe,'get_doc',side_effect=get_doc), patch.object(o,'identity',return_value='synthetic'), patch.object(o.settings,'bot_token',return_value='synthetic'), patch.object(o.settings,'_deliver',side_effect=send):
            o.process(name)
    finally:
        frappe.db.rollback(); frappe.destroy()


def main():
    import tempfile
    name='TG-TEST-'+os.environ['TG_TEST_RUN_ID']+'-'+uuid.uuid4().hex
    def insert():
        row=frappe.get_doc(dict(doctype=o.DT,recipient='synthetic',actor='Administrator',identity='synthetic',payload=json.dumps(dict(message='synthetic',reference_doctype=None,reference_name=None)),fingerprint='synthetic',status='Pending',attempts=0,next_attempt=now_datetime()))
        row.name=name; row.db_insert()
    procs=[]
    try:
        insert(); frappe.db.rollback(); assert not frappe.db.exists(o.DT,name)
        print('PASS rollback',flush=True)
        insert(); frappe.db.commit()
        with tempfile.TemporaryDirectory() as d:
            marker=str(Path(d)/'send')
            env=dict(os.environ,TG_TEST_SITE=frappe.local.site)
            for _ in range(2):
                procs.append(subprocess.Popen([sys.executable,str(Path(__file__).resolve()),'worker',name,marker],env=env))
            for p in procs: assert p.wait(timeout=45)==0
            assert Path(marker).read_text().splitlines()==['send']
        frappe.db.rollback()
        assert frappe.db.get_value(o.DT,name,'status')=='Sent'
        assert frappe.db.get_value(o.DT,name,'attempts')==1
        print('PASS concurrent claim',flush=True)
    finally:
        for p in procs:
            if p.poll() is None: p.kill(); p.wait()
        frappe.db.rollback(); frappe.db.delete(o.DT,{'name':name}); frappe.db.commit()

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='worker': worker(*sys.argv[2:])
    else: main()
