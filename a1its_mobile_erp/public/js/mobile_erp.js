(function () {
    if (window._a1its_mobile_erp_js_loaded) return;
    window._a1its_mobile_erp_js_loaded = true;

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
                    options: MOBILE_DOCTYPES.map((t) => ({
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
                if (frm) frm.refresh_field("user_rules");
                d.hide();
            },
        });
        d.onhide = () => {
            setTimeout(() => { window._me_tab_dlg_open = false; }, 200);
        };
        d.show();
    }

    // Works in collapsed grid row AND expanded row on both Frappe v15 & v16
    document.addEventListener("click", function (e) {
        const btn = e.target.closest('[data-fieldname="pick_tabs_btn"] button, button[data-fieldname="pick_tabs_btn"], [data-fieldname="pick_tabs_btn"] .btn');
        if (!btn) return;
        const rowEl = btn.closest(".grid-row");
        const cdn = rowEl && rowEl.getAttribute("data-name");
        if (cdn && window.cur_frm && cur_frm.doctype === "Mobile ERP Settings") {
            e.preventDefault();
            e.stopPropagation();
            openTabPickerDialog(cur_frm, "Mobile ERP User Rule", cdn);
        }
    }, true);

    frappe.ui.form.on("Mobile ERP User Rule", {
        pick_tabs_btn(frm, cdt, cdn) {
            openTabPickerDialog(frm, cdt, cdn);
        },
    });
})();
