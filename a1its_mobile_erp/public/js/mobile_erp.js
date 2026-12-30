(function () {
    const MOBILE_DOCTYPES = [
        "Quotation",
        "Sales Order",
        "Delivery Note",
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
                        const pf = (frm.meta && frm.meta.default_print_format) || "Standard";
                        const pdfUrl = `${window.location.origin}/api/method/frappe.utils.print_format.download_pdf?doctype=${encodeURIComponent(dt)}&name=${encodeURIComponent(frm.doc.name)}&format=${encodeURIComponent(pf)}`;
                        const party = frm.doc.customer_name || frm.doc.supplier_name || frm.doc.party_name || "";
                        const total = frm.doc.grand_total || frm.doc.paid_amount || 0;
                        const text = encodeURIComponent(`Hi ${party}, here is your ${dt} (${frm.doc.name}) for R ${Number(total).toFixed(2)}: ${pdfUrl}`);
                        const rawPhone = String(frm.doc.contact_mobile || frm.doc.contact_phone || "").replace(/\D+/g, "");
                        const waPhone = rawPhone.startsWith("0") && rawPhone.length >= 10 ? ("27" + rawPhone.slice(1)) : rawPhone;
                        const waUrl = ["https:/", "wa.me", waPhone ? `${waPhone}?text=${text}` : `?text=${text}`].join("/");
                        window.open(waUrl, "_blank", "noopener,noreferrer");
                    });
                }
            },
        });
    });
})();
(function () {
    if (window._a1its_me_tabs_v3) return;
    window._a1its_me_tabs_v3 = true;

    const ALL_TABS = [
        "Quotation",
        "Sales Order",
        "Delivery Note",
        "Sales Invoice",
        "Request for Quotation",
        "Purchase Order",
        "Purchase Receipt",
        "Purchase Invoice",
        "Payment Entry",
    ];

    function openTabPicker(frm, cdt, cdn) {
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
                if (frm) frm.refresh_field("user_rules");
                d.hide();
            },
        });
        d.onhide = () => {
            setTimeout(() => { window._me_tab_dlg_open = false; }, 250);
        };
        d.show();
    }

    document.addEventListener("click", function (e) {
        if (!window.cur_frm || cur_frm.doctype !== "Mobile ERP Settings") return;
        const btn = e.target.closest('[data-fieldname="user_rules"] .grid-row button, [data-fieldname="user_rules"] .grid-row .btn');
        if (!btn) return;
        if (btn.textContent.trim() !== "Select Tabs") return;
        const rowEl = btn.closest(".grid-row");
        const cdn = rowEl && rowEl.getAttribute("data-name");
        if (cdn) {
            e.preventDefault();
            e.stopPropagation();
            openTabPicker(cur_frm, "Mobile ERP User Rule", cdn);
        }
    }, true);

    frappe.ui.form.on("Mobile ERP User Rule", {
        pick_tabs_btn(frm, cdt, cdn) {
            openTabPicker(frm, cdt, cdn);
        },
    });
})();

    frappe.ui.form.on("Mobile ERP Settings", {
        ai_provider_preset(frm) {
            const p = frm.doc.ai_provider_preset || "";
            if (p.startsWith("Ollama")) {
                frm.set_value("ai_base_url", "http://localhost:11434/v1");
                if (!frm.doc.ai_model) frm.set_value("ai_model", "llama3.2");
            } else if (p.startsWith("Google Gemini")) {
                frm.set_value("ai_base_url", "https://googleapis.com");
                if (!frm.doc.ai_model) frm.set_value("ai_model", "gemini-2.5-flash");
            } else if (p === "OpenAI") {
                frm.set_value("ai_base_url", "https://openai.com");
                if (!frm.doc.ai_model) frm.set_value("ai_model", "gpt-4o-mini");
            }
        },
    });
