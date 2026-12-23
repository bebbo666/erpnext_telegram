"""Transactional outbox for trusted server-side callers; no public RPC."""
import hashlib
import json
import asyncio
import frappe
import telegram
from frappe.utils import now_datetime, add_to_date, get_datetime, get_url_to_form
from .erpnext_telegram_integration.doctype.telegram_settings import telegram_settings as settings

DT = "Telegram Outbox"

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()

def identity(recipient):
    return digest([settings.require_verified_user(recipient), recipient.telegram_settings,
                   recipient.telegram_chat_id, recipient.verified_at])

def notify_user(user, message, *, idempotency_key, reference_doctype=None, reference_name=None):
    """Trusted System Manager caller; plain non-sensitive text, optional document link."""
    frappe.only_for("System Manager")
    if not isinstance(message, str) or not message.strip() or len(message)>1500:
        raise ValueError("Message must contain 1–1500 characters")
    if not isinstance(idempotency_key,str) or not 1<=len(idempotency_key)<=200:
        raise ValueError("Invalid idempotency key")
    if bool(reference_doctype)!=bool(reference_name):
        raise ValueError("Incomplete reference")
    actor=frappe.session.user
    payload=dict(message=message, reference_doctype=reference_doctype, reference_name=reference_name)
    if reference_doctype:
        frappe.get_doc(reference_doctype, reference_name).check_permission("read")
    result=[]
    for name in frappe.get_all("Telegram User Settings", filters={"verified_user":user}, pluck="name"):
        recipient=frappe.get_doc("Telegram User Settings",name)
        if settings.require_verified_user(recipient)!=user or not recipient.telegram_chat_id:
            continue
        if reference_doctype:
            settings.check_recipient_permission(recipient,frappe.get_doc(reference_doctype,reference_name))
        key=digest([actor,user,name,idempotency_key])
        fp=digest(payload)
        row=frappe.get_doc(dict(doctype=DT,recipient=name,actor=actor,identity=identity(recipient),payload=json.dumps(payload),fingerprint=fp,status="Pending",attempts=0,next_attempt=now_datetime()))
        row.name=key
        row.db_insert(ignore_if_duplicate=True)
        existing=frappe.get_doc(DT,key,for_update=True)
        if existing.fingerprint!=fp:
            raise ValueError("Idempotency key reused with different payload")
        result.append(key)
    return result

def queue_rule(rule, doc, recipient, message, attachment):
    """Store only rule metadata and a digest; render again with current permissions."""
    actor = frappe.session.user
    event_key = str(doc.modified)
    if rule.event in ("Days Before", "Days After"):
        event_key = frappe.utils.nowdate()
    payload = dict(rule=rule.name, rule_revision=str(rule.modified),
        reference_doctype=doc.doctype, reference_name=doc.name, document_revision=str(doc.modified),
        message_digest=digest(message), attachment=attachment)
    key = digest(["rule", rule.name, doc.doctype, doc.name, event_key, recipient.name])
    row = frappe.get_doc(dict(doctype=DT, recipient=recipient.name, actor=actor,
        identity=identity(recipient), payload=json.dumps(payload, default=str),
        fingerprint=digest(payload), status="Pending", attempts=0, next_attempt=now_datetime()))
    row.name = key
    row.db_insert(ignore_if_duplicate=True)
    return key


def prepare_rule(data, doc, recipient, user):
    from .secure_rendering import filtered_document, render_notification
    from .decision import condition_matches, event_visible, dynamic_visible
    from .erpnext_telegram_integration.doctype.telegram_notification.telegram_notification import get_doc_fields
    from bs4 import BeautifulSoup
    rule = frappe.get_doc("Telegram Notification", data["rule"])
    if not rule.enabled or str(rule.modified) != data["rule_revision"] or rule.document_type != doc.doctype:
        raise frappe.PermissionError
    if str(doc.modified) != data.get("document_revision"):
        raise frappe.PermissionError
    visible = filtered_document(doc, user, for_decision=True)
    if not condition_matches(rule.condition, visible) or not event_visible(rule, visible):
        raise frappe.PermissionError
    if recipient.name != rule.telegram_user and (not rule.dynamic_recipients or not dynamic_visible(get_doc_fields(doc.doctype), recipient, visible)):
        raise frappe.PermissionError
    if rule.is_standard:
        rule.load_standard_properties({"doc": doc, "alert": rule})
    message = render_notification(rule, doc, user)
    if digest(message) != data["message_digest"]:
        raise frappe.PermissionError
    text = BeautifulSoup(message, "html.parser").get_text("\n")
    attachment = rule.get_attachment(doc)
    if attachment:
        options = attachment[0]
        text += "\n\n" + settings.get_url_for_telegram(doc.doctype, doc.name,
            print_format=options.get("print_format"), language=options.get("lang"),
            no_letterhead=int(not frappe.utils.cint(options.get("print_letterhead"))) if "print_letterhead" in options else 0)
    return text, rule


def record_rule_success(rule, doc, recipient, actor):
    from .erpnext_telegram_integration.doctype.telegram_notification.telegram_notification import creat_extra_notification_log
    doc.message_notification = "Telegram notification delivered"
    doc.from_user = actor
    doc.party_type = recipient.party
    doc.to_party = recipient.telegram_user
    creat_extra_notification_log(doc)
    field = rule.set_property_after_alert
    if not field:
        return
    from .secure_rendering import owner_aware_levels
    current = frappe.get_doc(doc.doctype, doc.name, for_update=True)
    df = current.meta.get_field(field)
    if (str(current.modified) != str(doc.modified) or current.docstatus == 2
        or not frappe.has_permission(current.doctype, doc=current, ptype="write", user=actor)
        or not df or df.read_only or df.get("mask") or df.get("is_virtual")
        or df.fieldtype not in ("Data", "Check", "Int", "Float", "Select", "Small Text")
        or (current.docstatus == 1 and not df.allow_on_submit)
        or (actor != "Administrator" and int(df.permlevel or 0) not in owner_aware_levels(current, actor, "write"))
        or (df.fieldtype == "Select" and rule.property_value not in (df.options or "").splitlines())):
        raise frappe.PermissionError("Post-send property update denied")
    current.set(field, rule.property_value)
    value = current.get_valid_dict().get(field)
    frappe.db.set_value(current.doctype, current.name, field, value, update_modified=False)


def dispatch():
    if frappe.conf.maintenance_mode or frappe.conf.pause_scheduler:
        return
    for name in frappe.get_all(DT,filters={"status":"Pending","next_attempt":["<=",now_datetime()]},pluck="name",limit=100):
        frappe.enqueue("erpnext_telegram_integration.outbox.process",name=name,queue="short",timeout=120,job_id="telegram-outbox-"+name,deduplicate=True)
    for name in frappe.get_all(DT,filters={"status":"Sending","claimed_at":["<",add_to_date(now_datetime(),minutes=-10)]},pluck="name",limit=100):
        row=frappe.get_doc(DT,name,for_update=True)
        if row.status=="Sending" and get_datetime(row.claimed_at) < add_to_date(now_datetime(),minutes=-10):
            frappe.db.set_value(DT,name,{"status":"Uncertain","error_code":"worker_lost","payload":""})
        frappe.db.commit()

def process(name):
    try:
        row=frappe.get_doc(DT,name,for_update=True)
    except (frappe.QueryDeadlockError, frappe.DoesNotExistError):
        frappe.db.rollback()
        return
    if row.status!="Pending" or get_datetime(row.next_attempt)>now_datetime():
        frappe.db.rollback(); return
    attempts=row.attempts+1
    frappe.db.set_value(DT,name,{"status":"Sending","attempts":attempts,"claimed_at":now_datetime()})
    frappe.db.commit()
    status,error,delay="Failed","authorization_or_configuration",0
    try:
        recipient=frappe.get_doc("Telegram User Settings",row.recipient,for_update=True)
        if identity(recipient)!=row.identity or not frappe.db.get_value("User",row.actor,"enabled"):
            raise frappe.PermissionError
        data=json.loads(row.payload)
        rule = None
        if not data.get("rule") and row.actor != "Administrator" and "System Manager" not in frappe.get_roles(row.actor):
            raise frappe.PermissionError
        text=data.get("message", "")
        if data["reference_doctype"]:
            doc=frappe.get_doc(data["reference_doctype"],data["reference_name"])
            if not frappe.has_permission(doc.doctype,doc=doc,ptype="read",user=row.actor):
                raise frappe.PermissionError
            user = settings.check_recipient_permission(recipient,doc)
            if data.get("rule"):
                text, rule = prepare_rule(data, doc, recipient, user)
            text+="\n\n"+get_url_to_form(doc.doctype,doc.name)
        if len(text)>2000: raise ValueError("Message too long")
        token=settings.bot_token(recipient.telegram_settings)
    except Exception:
        pass
    else:
        try:
            asyncio.run(settings._deliver(token,recipient.telegram_chat_id,text))
            status,error="Sent",""
        except telegram.error.RetryAfter as exc:
            seconds=exc.retry_after
            if hasattr(seconds,"total_seconds"): seconds=seconds.total_seconds()
            status,error,delay=("Pending" if attempts<5 else "Failed"),"rate_limit",max(int(seconds),2**attempts)
        except (telegram.error.Forbidden,telegram.error.BadRequest,telegram.error.InvalidToken):
            status,error="Failed","telegram_rejected"
        except Exception:
            status,error="Uncertain","transport_unknown"
    current=frappe.get_doc(DT,name,for_update=True)
    if current.status=="Sending" and current.attempts==attempts:
        values=dict(status=status,error_code=error,next_attempt=add_to_date(now_datetime(),seconds=delay))
        if status in ("Sent","Failed","Uncertain") and error != "rate_limit": values["payload"]=""
        frappe.db.set_value(DT,name,values)
        if status == "Sent" and rule is not None:
            frappe.db.savepoint("telegram_post_send")
            try:
                record_rule_success(rule, doc, recipient, row.actor)
            except Exception:
                frappe.db.rollback(save_point="telegram_post_send")
                frappe.db.set_value(DT, name, "error_code", "post_send_failed")
    frappe.db.commit()


@frappe.whitelist(methods=["POST"])
def retry_rate_limited(name):
    """Only explicit Telegram rejection is safe to retry; never retry uncertainty."""
    frappe.only_for("System Manager")
    row = frappe.get_doc(DT, name, for_update=True)
    row.check_permission("read")
    if row.status != "Failed" or row.error_code != "rate_limit" or not row.payload:
        frappe.throw("Only exhausted rate-limited deliveries can be retried")
    if identity(frappe.get_doc("Telegram User Settings", row.recipient)) != row.identity:
        frappe.throw("Recipient identity changed")
    frappe.db.set_value(DT, name, dict(status="Pending", attempts=0,
        next_attempt=max(get_datetime(row.next_attempt), now_datetime()), error_code=""))
    return {"queued": True}
