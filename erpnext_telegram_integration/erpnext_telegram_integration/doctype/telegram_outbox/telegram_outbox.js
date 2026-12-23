frappe.ui.form.on('Telegram Outbox', {
    refresh(frm) {
        if (frm.doc.status === 'Failed' && frm.doc.error_code === 'rate_limit') {
            frm.add_custom_button(__('Retry rate-limited delivery'), () => {
                frappe.confirm(__('Queue another delivery attempt?'), () => {
                    frappe.call({method: 'erpnext_telegram_integration.outbox.retry_rate_limited',
                        type: 'POST', args: {name: frm.doc.name},
                        callback: () => frm.reload_doc()});
                });
            });
        }
    }
});
