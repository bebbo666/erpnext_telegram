// Telegram recipient verification

frappe.ui.form.on('Telegram User Settings', {
    setup(frm) {
        frm.set_query('party', () => ({
            filters: {
                name: ['in', [
                    'User',
                    'Employee',
                    'Customer',
                    'Supplier',
                    'Contact'
                ]]
            }
        }));
    },

    async generate_telegram_token(frm) {
        if (frm.is_new() || frm.is_dirty()) {
            frappe.throw(__('Please save the document first!'));
        }

        const response = await frappe.call({
            method: 'erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_user_settings.telegram_user_settings.generate_telegram_token',
            args: {name: frm.doc.name},
            type: 'POST',
            freeze: true
        });

        const data = response.message;

        if (!data || !data.code) return;

        const dialog = new frappe.ui.Dialog({
            title: __('Telegram verification'),
            fields: [
                {
                    fieldname: 'code',
                    fieldtype: 'Data',
                    label: __('Verification code'),
                    default: data.code,
                    read_only: 1
                }
            ],
            primary_action_label: __('Copy code'),
            primary_action() {
                navigator.clipboard.writeText(data.code);
                frappe.show_alert({
                    message: __('Code copied'),
                    indicator: 'green'
                });
            },
            secondary_action_label: __('Open Telegram'),
            secondary_action() {
                const bot = String(data.bot_name || '')
                    .replace(/^@/, '');

                if (/^[A-Za-z0-9_]+$/.test(bot)) {
                    window.open(
                        'https://t.me/' + bot,
                        '_blank',
                        'noopener,noreferrer'
                    );
                }
            }
        });

        dialog.show();
        frappe.show_alert({message: __('Send the code to your bot, wait for the next polling cycle (about one minute), then verify.'), indicator: 'blue'}, 10);
        await frm.reload_doc();
    },

    async get_chat_id(frm) {
        if (frm.is_new() || frm.is_dirty()) {
            frappe.throw(__('Please save the document first!'));
        }

        const response = await frappe.call({
            method: 'erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_user_settings.telegram_user_settings.get_chat_id_button',
            args: {name: frm.doc.name},
            type: 'POST',
            freeze: true
        });

        if (response.message?.verified) {
            await frm.reload_doc();

            frappe.show_alert({
                message: __('Telegram chat verified'),
                indicator: 'green'
            });
        }
    }
});
