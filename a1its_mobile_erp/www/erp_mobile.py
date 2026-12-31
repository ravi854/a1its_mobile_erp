import re
import json
import frappe
from frappe.utils import today, add_days, flt, cint

no_cache = 1

SUPPORTED_DOCTYPES = {
    "Quotation",
    "Sales Order",
    "Delivery Note",
    "Sales Invoice",
    "Request for Quotation",
    "Purchase Order",
    "Purchase Receipt",
    "Purchase Invoice",
    "Payment Entry",
}

TAB_FIELD_MAP = [
    ("Quotation", "enable_quotation"),
    ("Sales Order", "enable_sales_order"),
    ("Delivery Note", "enable_delivery_note"),
    ("Sales Invoice", "enable_sales_invoice"),
    ("Request for Quotation", "enable_rfq"),
    ("Purchase Order", "enable_purchase_order"),
    ("Purchase Receipt", "enable_purchase_receipt"),
    ("Purchase Invoice", "enable_purchase_invoice"),
    ("Payment Entry", "enable_payment_entry"),
]

def _get_allowed_tabs_for_user(user):
    if not user or user == "Guest":
        return []
    enabled_set = {dt for dt, _ in TAB_FIELD_MAP}
    if frappe.db.exists("DocType", "Mobile ERP Settings"):
        try:
            cfg = frappe.get_single("Mobile ERP Settings")
            enabled_set = {dt for dt, fld in TAB_FIELD_MAP if cint(getattr(cfg, fld, 1)) == 1}
            for rule in (getattr(cfg, "user_rules", None) or []):
                if rule.user == user and (rule.allowed_tabs or "").strip():
                    custom_list = [x.strip() for x in rule.allowed_tabs.split(",") if x.strip()]
                    enabled_set = {dt for dt in custom_list if dt in SUPPORTED_DOCTYPES}
                    break
        except Exception:
            pass

    allowed = []
    for dt, _ in TAB_FIELD_MAP:
        if dt in enabled_set and (frappe.has_permission(dt, "create", user=user) or frappe.has_permission(dt, "read", user=user)):
            allowed.append(dt)
    return allowed or ["Quotation"]

def _assert_erp_user():
    user = frappe.session.user
    if not user or user == "Guest":
        frappe.throw("Please sign in to access Mobile ERP.", frappe.PermissionError)
    return user

def get_context(context):
    context.no_cache = 1
    context.company_name = frappe.db.get_single_value("Global Defaults", "default_company") or "A1ITS ERP"
    context.current_user = frappe.session.user
    allowed = _get_allowed_tabs_for_user(frappe.session.user)
    req_dt = (frappe.form_dict.get("doctype") or "").strip()
    context.allowed_tabs = allowed
    context.default_dt = req_dt if req_dt in allowed else (allowed[0] if allowed else "Quotation")

@frappe.whitelist()
def get_mobile_erp_bootstrap(doctype="Quotation"):
    _assert_erp_user()
    if doctype not in SUPPORTED_DOCTYPES:
        doctype = "Quotation"

    company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.get_all("Company", pluck="name")[0]
    customers = frappe.get_all("Customer", filters={"disabled": 0}, fields=["name", "customer_name"], order_by="customer_name asc", limit_page_length=250)
    sales_partners = frappe.get_all("Sales Partner", fields=["name", "partner_name", "commission_rate"], order_by="partner_name asc", limit_page_length=100) if frappe.db.exists("DocType", "Sales Partner") else []
    suppliers = frappe.get_all("Supplier", filters={"disabled": 0}, fields=["name", "supplier_name"], order_by="supplier_name asc", limit_page_length=250)
    items = frappe.get_all("Item", filters={"disabled": 0}, fields=["name", "item_name", "standard_rate", "stock_uom"], order_by="item_name asc", limit_page_length=250)

    if doctype == "Payment Entry":
        recent = frappe.get_all(
            "Payment Entry",
            fields=["name", "payment_type", "party_name", "posting_date", "paid_amount", "docstatus"],
            order_by="creation desc",
            limit_page_length=15,
        )
    elif doctype == "Request for Quotation":
        recent = frappe.get_all(
            "Request for Quotation",
            fields=["name", "transaction_date", "status", "docstatus"],
            order_by="creation desc",
            limit_page_length=15,
        )
    elif doctype in ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice"):
        date_fld = "posting_date" if doctype in ("Delivery Note", "Sales Invoice") else "transaction_date"
        recent = frappe.get_all(
            doctype,
            fields=["name", "customer_name", date_fld, "grand_total", "status", "docstatus"],
            order_by="creation desc",
            limit_page_length=15,
        )
    else:
        date_fld = "transaction_date" if doctype == "Purchase Order" else "posting_date"
        recent = frappe.get_all(
            doctype,
            fields=["name", "supplier_name", date_fld, "grand_total", "status", "docstatus"],
            order_by="creation desc",
            limit_page_length=15,
        )

    default_pf = (
        frappe.db.get_value("Property Setter", {"doc_type": doctype, "property": "default_print_format"}, "value")
        or frappe.get_meta(doctype).default_print_format
    )
    print_formats = frappe.get_all(
        "Print Format",
        filters={"doc_type": doctype, "disabled": 0},
        pluck="name",
        order_by="name asc",
    )
    if not default_pf:
        default_pf = f"A1ITS Mobile {doctype}" if f"A1ITS Mobile {doctype}" in print_formats else "Standard"
    if "Standard" not in print_formats:
        print_formats.insert(0, "Standard")

    return {
        "company": company,
        "customers": customers,
        "sales_partners": sales_partners,
        "suppliers": suppliers,
        "items": items,
        "recent": recent,
        "default_print_format": default_pf,
        "print_formats": print_formats,
        "allowed_tabs": _get_allowed_tabs_for_user(frappe.session.user),
    }

@frappe.whitelist()
def get_open_party_invoices(payment_type="Receive", party=""):
    _assert_erp_user()
    if not party:
        return []
    company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.get_all("Company", pluck="name")[0]
    if payment_type == "Pay":
        return frappe.get_all(
            "Purchase Invoice",
            filters={"supplier": party, "company": company, "docstatus": 1, "outstanding_amount": [">", 0]},
            fields=["name", "posting_date", "due_date", "grand_total", "outstanding_amount"],
            order_by="due_date asc, posting_date asc",
            limit_page_length=30,
        )
    return frappe.get_all(
        "Sales Invoice",
        filters={"customer": party, "company": company, "docstatus": 1, "outstanding_amount": [">", 0]},
        fields=["name", "posting_date", "due_date", "grand_total", "outstanding_amount"],
        order_by="due_date asc, posting_date asc",
        limit_page_length=30,
    )

@frappe.whitelist()
def create_mobile_erp_doc(doctype, payload_json, submit_now=1):
    _assert_erp_user()
    if doctype not in SUPPORTED_DOCTYPES:
        frappe.throw("Unsupported DocType.")

    data = json.loads(payload_json) if isinstance(payload_json, str) else (payload_json or {})
    company = frappe.db.get_single_value("Global Defaults", "default_company") or frappe.get_all("Company", pluck="name")[0]
    do_submit = cint(submit_now) == 1

    if doctype == "Payment Entry":
        ptype = data.get("payment_type") or "Receive"
        party_type = "Customer" if ptype == "Receive" else "Supplier"
        party = data.get("party")
        amt = flt(data.get("paid_amount"))
        if not party or amt <= 0:
            frappe.throw("Select a Party and enter a valid Payment Amount.")

        cash_acc = frappe.db.get_value("Account", {"company": company, "account_type": ["in", ["Bank", "Cash"]], "is_group": 0}, "name")
        party_acc = (
            frappe.db.get_value("Company", company, "default_receivable_account")
            if party_type == "Customer"
            else frappe.db.get_value("Company", company, "default_payable_account")
        )

        ref_dt = "Sales Invoice" if ptype == "Receive" else "Purchase Invoice"
        selected_names = data.get("selected_invoices") or []
        inv_filters = {"company": company, "docstatus": 1, "outstanding_amount": [">", 0]}
        inv_filters["customer" if ptype == "Receive" else "supplier"] = party
        if selected_names:
            inv_filters["name"] = ["in", selected_names]

        open_invs = frappe.get_all(
            ref_dt,
            filters=inv_filters,
            fields=["name", "grand_total", "outstanding_amount"],
            order_by="due_date asc, posting_date asc",
        )

        rem_to_alloc = amt
        refs = []
        for inv in open_invs:
            if rem_to_alloc <= 0:
                break
            out_amt = flt(inv.outstanding_amount)
            alloc = min(rem_to_alloc, out_amt)
            if alloc > 0:
                refs.append({
                    "reference_doctype": ref_dt,
                    "reference_name": inv.name,
                    "total_amount": flt(inv.grand_total),
                    "outstanding_amount": out_amt,
                    "allocated_amount": round(alloc, 2),
                })
                rem_to_alloc = round(rem_to_alloc - alloc, 2)

        edit_name = (data.get("doc_name") or "").strip()
        if edit_name and frappe.db.exists("Payment Entry", edit_name):
            pe = frappe.get_doc("Payment Entry", edit_name)
            if pe.docstatus != 0:
                frappe.throw("Only Draft Payment Entries can be edited.")
            pe.payment_type = ptype
            pe.party_type = party_type
            pe.party = party
            pe.paid_from = party_acc if ptype == "Receive" else cash_acc
            pe.paid_to = cash_acc if ptype == "Receive" else party_acc
            pe.paid_amount = amt
            pe.received_amount = amt
            pe.reference_no = data.get("reference_no") or "MOBILE-EFT"
            pe.set("references", refs)
            pe.save()
        else:
            pe = frappe.get_doc({
                "doctype": "Payment Entry",
                "payment_type": ptype,
                "company": company,
                "posting_date": data.get("posting_date") or today(),
                "party_type": party_type,
                "party": party,
                "paid_from": party_acc if ptype == "Receive" else cash_acc,
                "paid_to": cash_acc if ptype == "Receive" else party_acc,
                "paid_amount": amt,
                "received_amount": amt,
                "reference_no": data.get("reference_no") or "MOBILE-EFT",
                "reference_date": data.get("posting_date") or today(),
                "references": refs,
            })
            pe.insert()
        if do_submit:
            pe.submit()
        frappe.db.commit()
        frappe.clear_messages()
        return {"ok": 1, "name": pe.name, "total": pe.paid_amount}

    rows = data.get("items") or []
    if not rows:
        frappe.throw("Add at least one item line.")

    wh = frappe.db.get_value("Warehouse", {"company": company, "is_group": 0}, "name")
    dt_date = data.get("doc_date") or today()
    due_date = add_days(dt_date, 7)

    doc_dict = {"doctype": doctype, "company": company}

    if doctype == "Quotation":
        if not data.get("party"):
            frappe.throw("Select a Customer.")
        doc_dict.update({
            "quotation_to": "Customer",
            "party_name": data.get("party"),
            "transaction_date": dt_date,
            "valid_till": due_date,
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"])} for r in rows],
        })
    elif doctype == "Sales Order":
        if not data.get("party"):
            frappe.throw("Select a Customer.")
        doc_dict.update({
            "customer": data.get("party"),
            "transaction_date": dt_date,
            "delivery_date": due_date,
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"]), "delivery_date": due_date, "warehouse": wh} for r in rows],
        })
    elif doctype == "Delivery Note":
        if not data.get("party"):
            frappe.throw("Select a Customer.")
        doc_dict.update({
            "customer": data.get("party"),
            "posting_date": dt_date,
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"]), "warehouse": wh} for r in rows],
        })
    elif doctype == "Sales Invoice":
        if not data.get("party"):
            frappe.throw("Select a Customer.")
        doc_dict.update({
            "customer": data.get("party"),
            "posting_date": dt_date,
            "due_date": due_date,
            "update_stock": cint(data.get("update_stock") or 0),
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"]), "warehouse": wh} for r in rows],
        })
    elif doctype == "Request for Quotation":
        if not data.get("party"):
            frappe.throw("Select a Supplier.")
        doc_dict.update({
            "transaction_date": dt_date,
            "message_for_supplier": data.get("remarks") or "Please quote best price and lead time.",
            "suppliers": [{"supplier": data.get("party")}],
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "schedule_date": due_date, "warehouse": wh} for r in rows],
        })
    elif doctype == "Purchase Order":
        if not data.get("party"):
            frappe.throw("Select a Supplier.")
        doc_dict.update({
            "supplier": data.get("party"),
            "transaction_date": dt_date,
            "schedule_date": due_date,
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"]), "schedule_date": due_date, "warehouse": wh} for r in rows],
        })
    elif doctype == "Purchase Receipt":
        if not data.get("party"):
            frappe.throw("Select a Supplier.")
        doc_dict.update({
            "supplier": data.get("party"),
            "posting_date": dt_date,
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"]), "warehouse": wh} for r in rows],
        })
    elif doctype == "Purchase Invoice":
        if not data.get("party"):
            frappe.throw("Select a Supplier.")
        doc_dict.update({
            "supplier": data.get("party"),
            "posting_date": dt_date,
            "due_date": due_date,
            "items": [{"item_code": r["item_code"], "qty": flt(r["qty"]), "rate": flt(r["rate"]), "warehouse": wh} for r in rows],
        })

    if doctype in ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice") and data.get("sales_partner"):
        doc_dict["sales_partner"] = data.get("sales_partner")
        if data.get("commission_rate") not in (None, ""):
            doc_dict["commission_rate"] = flt(data.get("commission_rate"))

    edit_name = (data.get("doc_name") or "").strip()
    if edit_name and frappe.db.exists(doctype, edit_name):
        doc = frappe.get_doc(doctype, edit_name)
        if doc.docstatus != 0:
            frappe.throw(f"Only Draft {doctype} records can be edited.")
        for k, v in doc_dict.items():
            if k not in ("doctype", "items", "suppliers"):
                setattr(doc, k, v)
        if "suppliers" in doc_dict:
            doc.set("suppliers", doc_dict["suppliers"])
        doc.set("items", doc_dict["items"])
        doc.save()
    else:
        doc = frappe.get_doc(doc_dict)
        doc.insert()
    if do_submit:
        doc.submit()
    frappe.db.commit()
    frappe.clear_messages()
    return {"ok": 1, "name": doc.name, "total": flt(getattr(doc, "grand_total", 0))}

@frappe.whitelist()
def convert_mobile_erp_doc(source_doctype, source_name, target_doctype):
    _assert_erp_user()
    mappers = {
        ("Quotation", "Sales Order"): "erpnext.selling.doctype.quotation.quotation.make_sales_order",
        ("Sales Order", "Delivery Note"): "erpnext.selling.doctype.sales_order.sales_order.make_delivery_note",
        ("Sales Order", "Sales Invoice"): "erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
        ("Delivery Note", "Sales Invoice"): "erpnext.stock.doctype.delivery_note.delivery_note.make_sales_invoice",
        ("Purchase Order", "Purchase Receipt"): "erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_receipt",
        ("Purchase Order", "Purchase Invoice"): "erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_invoice",
    }
    fn_path = mappers.get((source_doctype, target_doctype))
    if not fn_path:
        frappe.throw(f"Conversion from {source_doctype} to {target_doctype} is not configured.")

    target_doc = frappe.call(fn_path, source_name=source_name)
    target_doc.insert()
    frappe.db.commit()
    return {"ok": 1, "name": target_doc.name, "doctype": target_doctype}

def _get_default_cc(party_id="", primary_email=""):
    ccs = []
    if frappe.db.exists("DocType", "Mobile ERP Settings"):
        d_cc = frappe.db.get_single_value("Mobile ERP Settings", "default_cc_email") or ""
        ccs.extend([x.strip() for x in d_cc.split(",") if "@" in x.strip()])
    if party_id:
        contact_links = frappe.get_all("Dynamic Link", filters={"link_doctype": ["in", ["Customer", "Supplier"]], "link_name": party_id, "parenttype": "Contact"}, pluck="parent")
        for c_name in contact_links:
            for em in frappe.get_all("Contact Email", filters={"parent": c_name}, pluck="email_id"):
                em_clean = (em or "").strip()
                if em_clean and em_clean != primary_email and em_clean not in ccs:
                    ccs.append(em_clean)
    return ", ".join(ccs)

@frappe.whitelist()
def get_mobile_erp_doc_detail(doctype, name):
    _assert_erp_user()
    if doctype not in SUPPORTED_DOCTYPES:
        frappe.throw("Unsupported DocType.")
    doc = frappe.get_doc(doctype, name)
    items = []
    for r in (getattr(doc, "items", None) or []):
        items.append({
            "item_code": r.item_code,
            "item_name": getattr(r, "item_name", r.item_code),
            "qty": flt(r.qty),
            "rate": flt(getattr(r, "rate", 0)),
            "amount": flt(getattr(r, "amount", 0)),
        })
    party = (
        getattr(doc, "customer_name", None)
        or getattr(doc, "supplier_name", None)
        or getattr(doc, "party_name", None)
        or ""
    )
    party_id = (
        getattr(doc, "party_name", None)
        or getattr(doc, "customer", None)
        or getattr(doc, "supplier", None)
        or getattr(doc, "party", None)
        or (doc.suppliers[0].supplier if getattr(doc, "suppliers", None) else "")
    )
    party_phone = getattr(doc, "contact_mobile", None) or getattr(doc, "contact_phone", None) or ""
    party_email = getattr(doc, "contact_email", None) or ""
    if party_id:
        for p_dt in ("Customer", "Supplier"):
            if frappe.db.exists(p_dt, party_id):
                if not party_phone:
                    party_phone = frappe.db.get_value(p_dt, party_id, "mobile_no") or ""
                if not party_email:
                    party_email = frappe.db.get_value(p_dt, party_id, "email_id") or ""
                break

    dt_val = str(getattr(doc, "transaction_date", None) or getattr(doc, "posting_date", None) or "")
    total = flt(getattr(doc, "grand_total", None) or getattr(doc, "paid_amount", 0))
    taxes = flt(getattr(doc, "total_taxes_and_charges", 0))
    refs_out = []
    for rf in (getattr(doc, "references", None) or []):
        refs_out.append({
            "reference_doctype": rf.reference_doctype,
            "reference_name": rf.reference_name,
            "outstanding_amount": flt(rf.outstanding_amount),
            "allocated_amount": flt(rf.allocated_amount),
        })
    return {
        "doctype": doctype,
        "references": refs_out,
        "name": doc.name,
        "party_id": party_id,
        "party_phone": party_phone,
        "party_email": party_email,
        "default_cc": _get_default_cc(party_id, party_email),
        "sales_partner": getattr(doc, "sales_partner", "") or "",
        "commission_rate": flt(getattr(doc, "commission_rate", 0)),
        "total_commission": flt(getattr(doc, "total_commission", 0)),
        "docstatus": doc.docstatus,
        "status": getattr(doc, "status", "Draft" if doc.docstatus == 0 else "Submitted"),
        "party": party,
        "date": dt_val,
        "taxes": taxes,
        "total": total,
        "items": items,
        "payment_type": getattr(doc, "payment_type", ""),
        "reference_no": getattr(doc, "reference_no", ""),
    }

@frappe.whitelist()
def submit_mobile_erp_doc(doctype, name):
    _assert_erp_user()
    if doctype not in SUPPORTED_DOCTYPES:
        frappe.throw("Unsupported DocType.")
    doc = frappe.get_doc(doctype, name)
    if doc.docstatus == 0:
        doc.submit()
        frappe.db.commit()
    return {"ok": 1, "name": doc.name}

@frappe.whitelist()
def search_mobile_items(query=""):
    _assert_erp_user()
    q = (query or "").strip()
    filters = {"disabled": 0}
    or_filters = [["name", "like", f"%{q}%"], ["item_name", "like", f"%{q}%"]] if q else None
    return frappe.get_all(
        "Item",
        filters=filters,
        or_filters=or_filters,
        fields=["name", "item_name", "standard_rate", "stock_uom"],
        order_by="item_name asc",
        limit_page_length=40,
    )

@frappe.whitelist()
def search_mobile_parties(party_type="Customer", query=""):
    _assert_erp_user()
    if party_type not in ("Customer", "Supplier"):
        party_type = "Customer"
    q = (query or "").strip()
    name_fld = "customer_name" if party_type == "Customer" else "supplier_name"
    or_filters = [["name", "like", f"%{q}%"], [name_fld, "like", f"%{q}%"]] if q else None
    rows = frappe.get_all(
        party_type,
        filters={"disabled": 0},
        or_filters=or_filters,
        fields=["name", name_fld],
        order_by=f"{name_fld} asc",
        limit_page_length=40,
    )
    return [{"name": r.name, "label": r.get(name_fld) or r.name} for r in rows]

@frappe.whitelist()
def email_mobile_erp_doc(doctype, name, recipient_email, print_format="Standard", cc_email="", custom_subject=""):
    _assert_erp_user()
    if doctype not in SUPPORTED_DOCTYPES:
        frappe.throw("Unsupported DocType.")

    to_list = [e.strip() for e in re.split(r"[,;]+", str(recipient_email or "")) if "@" in e.strip()]
    if not to_list:
        frappe.throw("Enter at least one valid recipient email address.")

    cc_list = [e.strip() for e in re.split(r"[,;]+", str(cc_email or "")) if "@" in e.strip()]

    doc = frappe.get_doc(doctype, name)
    party = (
        getattr(doc, "customer_name", None)
        or getattr(doc, "supplier_name", None)
        or getattr(doc, "party_name", None)
        or "Valued Partner"
    )
    total = flt(getattr(doc, "grand_total", None) or getattr(doc, "paid_amount", 0))
    pf = print_format or "Standard"
    pdf_att = frappe.attach_print(doctype, name, file_name=name, print_format=pf)
    subj = (custom_subject or "").strip() or f"{doctype} {name} from {doc.company}"

    frappe.sendmail(
        recipients=to_list,
        cc=cc_list or None,
        subject=subj,
        message=f"<p>Dear {frappe.utils.escape_html(party)},</p><p>Please find attached your <b>{frappe.utils.escape_html(doctype)} ({frappe.utils.escape_html(name)})</b> for <b>R {total:,.2f}</b>.</p><p>Kind regards,<br>{frappe.utils.escape_html(doc.company)}</p>",
        attachments=[pdf_att],
        reference_doctype=doctype,
        reference_name=name,
        now=True,
    )
    frappe.clear_messages()
    return {"ok": 1, "sent_to": ", ".join(to_list), "cc": ", ".join(cc_list)}
