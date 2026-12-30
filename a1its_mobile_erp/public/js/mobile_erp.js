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
        const row = locals[cdt][cdn];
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
        d.show();
    }

    frappe.ui.form.on("Mobile ERP Settings", {
        refresh(frm) {
            const grid = frm.fields_dict.user_rules && frm.fields_dict.user_rules.grid;
            if (grid && !grid._tab_picker_bound) {
                grid._tab_picker_bound = true;
                $(grid.wrapper).on("click focusin", '[data-fieldname="allowed_tabs"] input, [data-fieldname="allowed_tabs"]', function () {
                    const $row = $(this).closest(".grid-row");
                    const cdn = $row.attr("data-name");
                    if (cdn && locals["Mobile ERP User Rule"] && locals["Mobile ERP User Rule"][cdn]) {
                        openTabPickerDialog(frm, "Mobile ERP User Rule", cdn);
                    }
                });
            }
        },
    });
})();
