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
