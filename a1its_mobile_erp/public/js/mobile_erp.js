(function () {
    const MOBILE_DOCTYPES = [
        "Quotation",
        "Sales Order",
        "Sales Invoice",
        "Request for Quotation",
        "Purchase Order",
        "Purchase Receipt",
        "Purchase Invoice",
        "Payment Entry",
    ];

    MOBILE_DOCTYPES.forEach((dt) => {
        frappe.ui.form.on(dt, {
            refresh(frm) {
                if (!frm.is_new()) {
                    frm.add_custom_button(__("📱 Mobile View"), () => {
                        window.location.href = "/erp-mobile?doctype=" + encodeURIComponent(dt);
                    });
                    frm.add_custom_button(__("💬 WhatsApp PDF"), () => {
                        const pdfUrl = `${window.location.origin}/api/method/frappe.utils.print_format.download_pdf?doctype=${encodeURIComponent(dt)}&name=${encodeURIComponent(frm.doc.name)}`;
                        const party = frm.doc.customer_name || frm.doc.supplier_name || frm.doc.party_name || "";
                        const total = frm.doc.grand_total || frm.doc.paid_amount || 0;
                        const text = encodeURIComponent(`Hi ${party}, here is your ${dt} (${frm.doc.name}) for R ${Number(total).toFixed(2)}: ${pdfUrl}`);
                        window.open(`https://wa.me{text}`, "_blank", "noopener,noreferrer");
                    });
                }
            },
        });
    });
})();

(function () {
    const ALL_TABS = [
        "Quotation",
        "Sales Order",
        "Sales Invoice",
        "Request for Quotation",
        "Purchase Order",
        "Purchase Receipt",
        "Purchase Invoice",
        "Payment Entry",
    ];

    function openTabPickerDialog(frm, cdt, cdn) {
        if (window._me_tab_dlg_open) return;
        const row = locals[cdt] && locals[cdt][cdn];
        if (!row) return;
        window._me_tab_dlg_open = true;

        const current = String(row.allowed_tabs || "")
            .split(",")
            .map((s) => s.trim())
            .filter(Boolean);

        const d = new frappe.ui.Dialog({
            title: __("Select Allowed Mobile Tabs for {0}", [row.user || __("User")]),
            fields: [
                {
                    fieldname: "tabs_check",
                    label: __("Available Mobile ERP Tabs"),
                    fieldtype: "MultiCheck",
                    options: ALL_TABS.map((t) => ({
                        label: t,
                        value: t,
                        checked: current.includes(t),
                    })),
                },
            ],
            primary_action_label: __("Apply Tabs"),
            primary_action(vals) {
                const picked = (vals.tabs_check || []).join(", ");
                frappe.model.set_value(cdt, cdn, "allowed_tabs", picked);
                frm.refresh_field("user_rules");
                d.hide();
            },
        });
        d.onhide = () => {
            setTimeout(() => { window._me_tab_dlg_open = false; }, 200);
        };
        d.show();
    }

    frappe.ui.form.on("Mobile ERP Settings", {
        refresh(frm) {
            frm.add_custom_button(__("Pick Tabs for User Row"), () => {
                const rows = frm.doc.user_rules || [];
                if (!rows.length) {
                    const r = frm.add_child("user_rules");
                    frm.refresh_field("user_rules");
                    openTabPickerDialog(frm, r.doctype, r.name);
                } else {
                    const last = rows[rows.length - 1];
                    openTabPickerDialog(frm, last.doctype, last.name);
                }
            });

            const grid = frm.fields_dict.user_rules && frm.fields_dict.user_rules.grid;
            if (grid && !grid._tab_picker_bound) {
                grid._tab_picker_bound = true;
                grid.wrapper.on("click", '[data-fieldname="allowed_tabs"]', function (e) {
                    e.stopPropagation();
                    const cdn = $(this).closest(".grid-row").attr("data-name");
                    if (cdn) openTabPickerDialog(frm, "Mobile ERP User Rule", cdn);
                });
            }
        },
    });
})();
