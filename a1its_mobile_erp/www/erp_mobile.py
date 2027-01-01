import re
import json
import difflib
import re
import requests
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

BUYING_DOCTYPES = {
    "Request for Quotation",
    "Purchase Order",
    "Purchase Receipt",
    "Purchase Invoice",
}

ITEMIZED_DOCTYPES = {
    "Quotation",
    "Sales Order",
    "Sales Invoice",
    "Request for Quotation",
    "Purchase Order",
    "Purchase Receipt",
    "Purchase Invoice",
}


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
        if recent:
            rfq_names = [r.name for r in recent]
            po_links = frappe.get_all(
                "Purchase Order Item",
                filters={"request_for_quotation": ["in", rfq_names], "docstatus": ["!=", 2]},
                fields=["request_for_quotation", "parent"],
            )
            po_map = {x.request_for_quotation: x.parent for x in po_links}
            for r in recent:
                r["linked_po"] = po_map.get(r.name, "")
                sup_row = frappe.db.get_value("Request for Quotation Supplier", {"parent": r.name}, "supplier")
                if sup_row:
                    r["supplier_name"] = frappe.db.get_value("Supplier", sup_row, "supplier_name") or sup_row
    elif doctype in ("Quotation", "Sales Order", "Delivery Note", "Sales Invoice"):
        date_fld = "posting_date" if doctype in ("Delivery Note", "Sales Invoice") else "transaction_date"
        recent = frappe.get_all(
            doctype,
            fields=["name", "customer_name", date_fld, "grand_total", "status", "docstatus"],
            order_by="creation desc",
            limit_page_length=15,
        )
        if doctype == "Quotation" and recent:
            q_names = [r.name for r in recent]
            so_links = frappe.get_all(
                "Sales Order Item",
                filters={"prevdoc_docname": ["in", q_names], "docstatus": ["!=", 2]},
                fields=["prevdoc_docname", "parent"],
            )
            so_map = {x.prevdoc_docname: x.parent for x in so_links}
            for r in recent:
                r["linked_so"] = so_map.get(r.name, "")
        elif doctype == "Sales Order" and recent:
            so_names = [r.name for r in recent]
            dn_links = frappe.get_all(
                "Delivery Note Item",
                filters={"against_sales_order": ["in", so_names], "docstatus": ["!=", 2]},
                fields=["against_sales_order", "parent"],
            )
            dn_map = {x.against_sales_order: x.parent for x in dn_links}
            for r in recent:
                r["linked_dn"] = dn_map.get(r.name, "")
        elif doctype == "Delivery Note" and recent:
            dn_names = [r.name for r in recent]
            sinv_links = frappe.get_all(
                "Sales Invoice Item",
                filters={"delivery_note": ["in", dn_names], "docstatus": ["!=", 2]},
                fields=["delivery_note", "parent"],
            )
            sinv_map = {x.delivery_note: x.parent for x in sinv_links}
            for r in recent:
                r["linked_sinv"] = sinv_map.get(r.name, "")
    else:
        date_fld = "transaction_date" if doctype == "Purchase Order" else "posting_date"
        recent = frappe.get_all(
            doctype,
            fields=["name", "supplier_name", date_fld, "grand_total", "status", "docstatus"],
            order_by="creation desc",
            limit_page_length=15,
        )
        if doctype == "Purchase Order" and recent:
            po_names = [r.name for r in recent]
            pr_links = frappe.get_all(
                "Purchase Receipt Item",
                filters={"purchase_order": ["in", po_names], "docstatus": ["!=", 2]},
                fields=["purchase_order", "parent"],
            )
            pr_map = {x.purchase_order: x.parent for x in pr_links}
            for r in recent:
                r["linked_pr"] = pr_map.get(r.name, "")
        elif doctype == "Purchase Receipt" and recent:
            pr_names = [r.name for r in recent]
            pinv_links = frappe.get_all(
                "Purchase Invoice Item",
                filters={"purchase_receipt": ["in", pr_names], "docstatus": ["!=", 2]},
                fields=["purchase_receipt", "parent"],
            )
            pinv_map = {x.purchase_receipt: x.parent for x in pinv_links}
            for r in recent:
                r["linked_pinv"] = pinv_map.get(r.name, "")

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
def convert_mobile_erp_doc(source_doctype, source_name, target_doctype, delivery_date=None):
    _assert_erp_user()
    mappers = {
        ("Quotation", "Sales Order"): "erpnext.selling.doctype.quotation.quotation.make_sales_order",
        ("Sales Order", "Delivery Note"): "erpnext.selling.doctype.sales_order.sales_order.make_delivery_note",
        ("Sales Order", "Sales Invoice"): "erpnext.selling.doctype.sales_order.sales_order.make_sales_invoice",
        ("Delivery Note", "Sales Invoice"): "erpnext.stock.doctype.delivery_note.delivery_note.make_sales_invoice",
        ("Request for Quotation", "Purchase Order"): "erpnext.buying.doctype.request_for_quotation.request_for_quotation.make_purchase_order",
        ("Purchase Order", "Purchase Receipt"): "erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_receipt",
        ("Purchase Order", "Purchase Invoice"): "erpnext.buying.doctype.purchase_order.purchase_order.make_purchase_invoice",
        ("Purchase Receipt", "Purchase Invoice"): "erpnext.stock.doctype.purchase_receipt.purchase_receipt.make_purchase_invoice",
    }
    fn_path = mappers.get((source_doctype, target_doctype))
    if not fn_path:
        frappe.throw(f"Conversion from {source_doctype} to {target_doctype} is not configured.")

    if source_doctype == "Quotation" and target_doctype == "Sales Order":
        existing_so = frappe.db.get_value(
            "Sales Order Item",
            {"prevdoc_docname": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_so:
            frappe.throw(f"Sales Order {existing_so} already exists for Quotation {source_name}. Duplicate orders are blocked.")
        if not delivery_date:
            frappe.throw("Please select a Delivery Date before creating the Sales Order.")
    elif source_doctype == "Sales Order" and target_doctype == "Delivery Note":
        existing_dn = frappe.db.get_value(
            "Delivery Note Item",
            {"against_sales_order": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_dn:
            frappe.throw(f"Delivery Note {existing_dn} already exists for Sales Order {source_name}. Duplicate delivery notes are blocked.")
        if not delivery_date:
            frappe.throw("Please select a Delivery / Dispatch Date before creating the Delivery Note.")
    elif source_doctype == "Delivery Note" and target_doctype == "Sales Invoice":
        existing_sinv = frappe.db.get_value(
            "Sales Invoice Item",
            {"delivery_note": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_sinv:
            frappe.throw(f"Sales Invoice {existing_sinv} already exists for Delivery Note {source_name}. Duplicate invoices are blocked.")
    elif source_doctype == "Purchase Order" and target_doctype == "Purchase Receipt":
        existing_pr = frappe.db.get_value(
            "Purchase Receipt Item",
            {"purchase_order": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_pr:
            frappe.throw(f"Purchase Receipt {existing_pr} already exists for Purchase Order {source_name}. Duplicate receipts are blocked.")
    elif source_doctype == "Purchase Receipt" and target_doctype == "Purchase Invoice":
        existing_pinv = frappe.db.get_value(
            "Purchase Invoice Item",
            {"purchase_receipt": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_pinv:
            frappe.throw(f"Purchase Invoice {existing_pinv} already exists for Purchase Receipt {source_name}. Duplicate purchase invoices are blocked.")
    elif source_doctype == "Purchase Order" and target_doctype == "Purchase Invoice":
        existing_pinv = frappe.db.get_value(
            "Purchase Invoice Item",
            {"purchase_order": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_pinv:
            frappe.throw(f"Purchase Invoice {existing_pinv} already exists for Purchase Order {source_name}. Duplicate purchase invoices are blocked.")

    call_kwargs = {"source_name": source_name}
    if source_doctype == "Request for Quotation" and target_doctype == "Purchase Order":
        rfq_doc = frappe.get_doc("Request for Quotation", source_name)
        first_sup = rfq_doc.suppliers[0].supplier if getattr(rfq_doc, "suppliers", None) else ""
        if not first_sup:
            frappe.throw(f"Request for Quotation {source_name} has no supplier listed.")
        existing_po = frappe.db.get_value(
            "Purchase Order Item",
            {"request_for_quotation": source_name, "docstatus": ["!=", 2]},
            "parent",
        )
        if existing_po:
            frappe.throw(f"Purchase Order {existing_po} already exists for RFQ {source_name}. Duplicate orders are blocked.")
        call_kwargs["args"] = {"for_supplier": first_sup}
    target_doc = frappe.call(fn_path, **call_kwargs)
    def_date = delivery_date or add_days(today(), 7)
    if target_doctype == "Sales Order":
        target_doc.delivery_date = delivery_date or getattr(target_doc, "delivery_date", None) or def_date
        for row in (getattr(target_doc, "items", None) or []):
            row.delivery_date = target_doc.delivery_date
    elif target_doctype in ("Delivery Note", "Purchase Receipt") and delivery_date:
        target_doc.posting_date = delivery_date
    elif target_doctype == "Purchase Order":
        target_doc.schedule_date = delivery_date or getattr(target_doc, "schedule_date", None) or def_date
        for row in (getattr(target_doc, "items", None) or []):
            row.schedule_date = target_doc.schedule_date
    elif target_doctype in ("Sales Invoice", "Purchase Invoice"):
        if not getattr(target_doc, "posting_date", None):
            target_doc.posting_date = today()
        target_doc.due_date = delivery_date or getattr(target_doc, "due_date", None) or add_days(target_doc.posting_date, 7)
    target_doc.insert()
    frappe.db.commit()
    frappe.clear_messages()
    return {"ok": 1, "name": target_doc.name, "doctype": target_doctype}

def _get_default_cc(party_id="", primary_email=""):
    ccs = []
    if frappe.db.exists("DocType", "Mobile ERP Settings"):
        d_cc = frappe.db.get_single_value("Mobile ERP Settings", "default_cc_email") or ""
        ccs.extend([x.strip() for x in d_cc.split(",") if "@" in x.strip()])
    if party_id:
        contact_links = frappe.get_all(
            "Dynamic Link",
            filters={"link_doctype": ["in", ["Customer", "Supplier"]], "link_name": party_id, "parenttype": "Contact"},
            pluck="parent",
        )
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


def _get_ai_settings():
    """Safely read provider-agnostic OpenAI-compatible AI settings."""
    if not frappe.db.exists("DocType", "Mobile ERP Settings"):
        return {}
    try:
        cfg = frappe.get_single("Mobile ERP Settings")
        if cint(getattr(cfg, "enable_ai_assistant", 0)) != 1:
            return {}
        base_url = (getattr(cfg, "ai_base_url", None) or "").strip().rstrip("/")
        model = (getattr(cfg, "ai_model", None) or "").strip()
        api_key = ""
        try:
            api_key = (cfg.get_password("ai_api_key") or "").strip()
        except Exception:
            api_key = ""
        if not base_url or not model:
            return {}
        return {
            "base_url": base_url,
            "model": model,
            "api_key": api_key,
        }
    except Exception:
        return {}


def _extract_json_object(text):
    """Extract the first JSON object from an LLM response (handles markdown fences)."""
    cleaned = (text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except Exception:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if match:
            try:
                return json.loads(match.group(0))
            except Exception:
                return None
    return None


def _call_openai_compatible_llm(prompt, doctype, ai_cfg):
    """Call any OpenAI-compatible /chat/completions endpoint via requests.post."""
    base_url = ai_cfg["base_url"]
    if base_url.endswith("/chat/completions"):
        url = base_url
    elif base_url.endswith("/v1"):
        url = f"{base_url}/chat/completions"
    else:
        url = f"{base_url}/v1/chat/completions"

    system_prompt = (
        f"You extract structured ERP order data from messy WhatsApp/text notes for a {doctype}.\n"
        "Return ONLY valid JSON with this exact schema:\n"
        '{"party": "<company/person name or empty string>", '
        '"items": [{"name": "<item description>", "qty": <number>}]}'
    )
    headers = {"Content-Type": "application/json"}
    if ai_cfg.get("api_key"):
        headers["Authorization"] = f"Bearer {ai_cfg['api_key']}"

    payload = {
        "model": ai_cfg["model"],
        "temperature": 0,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": prompt},
        ],
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=20)
    resp.raise_for_status()
    data = resp.json()
    content = (
        ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    )
    parsed = _extract_json_object(content)
    if not isinstance(parsed, dict):
        return None
    return parsed


def _fallback_parse_prompt(raw_prompt: str) -> dict:
    text = str(raw_prompt or "").strip()
    if not text:
        return {"party": "", "items": []}

    word_nums = {
        "one": "1", "two": "2", "three": "3", "four": "4", "five": "5",
        "six": "6", "seven": "7", "eight": "8", "nine": "9", "ten": "10",
        "eleven": "11", "twelve": "12", "fifteen": "15", "twenty": "20",
        "thirty": "30", "forty": "40", "fifty": "50", "hundred": "100",
    }
    norm = re.sub(
        r"\b(" + "|".join(word_nums.keys()) + r")\b",
        lambda mm: word_nums[mm.group(1).lower()],
        text,
        flags=re.IGNORECASE,
    )

    party = ""
    party_pat = re.compile(r"\b(?:for|to|from)\s+([A-Za-z0-9 &._'-]+?)(?=\s*(?:@|at\b|price\b|r\s*\d|zar\s*\d|,|\n|$))", flags=re.IGNORECASE)
    for pm in party_pat.finditer(norm):
        cand = pm.group(1).strip()
        if cand and not re.match(r"^\d", cand):
            party = cand
            break
    if party:
        norm = party_pat.sub(lambda mm: "" if not re.match(r"^\d", mm.group(1).strip()) else mm.group(0), norm)

    norm = re.sub(r"^(?:please\s+)?(?:create|make|add|send|new)?\s*(?:a\s+|an\s+)?(?:quotation|quote|sales\s+order|order|sales\s+invoice|invoice|delivery\s+note|po|purchase\s+order|rfq)\b[:\s-]*", "", norm, flags=re.IGNORECASE).strip()

    items = []
    for seg in re.split(r"(?:\n|,|\band\s+(?=\d))+", norm, flags=re.IGNORECASE):
        seg = seg.strip(" .-:")
        if not seg:
            continue
        seg_price = _extract_inline_price(seg)
        seg_clean = re.sub(
            r"\s*(?:@|at\b|price\b|each\b|r\s*(?=\d)|zar\s*(?=\d))\s*r?\s*\d+(?:[.,]\d{1,2})?.*$",
            "",
            seg,
            flags=re.IGNORECASE,
        ).strip()
        qm = re.match(r"^(\d+(?:\.\d+)?)\s*(?:x|\*|bags?\s+of|boxes?\s+of|units?\s+of|pcs?\s+of|pieces?\s+of)?\s+(.+)$", seg_clean, flags=re.IGNORECASE)
        if qm:
            items.append({"name": qm.group(2).strip(), "qty": float(qm.group(1)), "rate": seg_price or 0})
        elif len(seg_clean) >= 2:
            items.append({"name": seg_clean, "qty": 1.0, "rate": seg_price or 0})

    return {"party": party, "items": items}


def _fuzzy_match_party(raw_name, party_type, parties, cutoff=0.45):
    if not raw_name or not parties:
        return None
    name_fld = "customer_name" if party_type == "Customer" else "supplier_name"
    q = raw_name.strip().lower()

    # Exact / substring pass first
    for p in parties:
        pid = p.get("name") or ""
        plabel = p.get(name_fld) or pid
        if q == pid.lower() or q == plabel.lower() or q in plabel.lower():
            return {"name": pid, "label": plabel}

    # difflib fuzzy pass
    labels = {((p.get(name_fld) or p.get("name") or "").lower()): p for p in parties}
    matches = difflib.get_close_matches(q, list(labels.keys()), n=1, cutoff=cutoff)
    if matches:
        hit = labels[matches[0]]
        return {"name": hit.get("name"), "label": hit.get(name_fld) or hit.get("name")}
    return None


def _fuzzy_match_item(raw_name, items):
    q = str(raw_name or "").strip().lower()
    if not q or not items:
        return None

    def _norm(s):
        return re.sub(r"\s+", " ", re.sub(r"(?:\s*&\s*|\s+and\s+|\s+n\s+)", " n ", str(s or "").strip().lower())).strip()

    qn = _norm(q)

    # 1. Exact case-insensitive match (with & / and / n normalized)
    for it in items:
        code = str(it.get("name") or "").strip().lower()
        iname = str(it.get("item_name") or "").strip().lower()
        if q in (code, iname) or qn in (_norm(code), _norm(iname)):
            return it

    # 2. Exact singular/plural match
    q_alt = q[:-1] if q.endswith("s") and len(q) > 2 else (q + "s")
    qn_alt = _norm(q_alt)
    for it in items:
        code = str(it.get("name") or "").strip().lower()
        iname = str(it.get("item_name") or "").strip().lower()
        if q_alt in (code, iname) or qn_alt in (_norm(code), _norm(iname)):
            return it

    # 3. Substring match preferring shortest candidate
    sub_hits = []
    for it in items:
        code = _norm(it.get("name"))
        iname = _norm(it.get("item_name"))
        if qn in code or qn in iname:
            sub_hits.append((len(iname or code), it))
    if sub_hits:
        sub_hits.sort(key=lambda x: x[0])
        return sub_hits[0][1]

    # 4. Difflib close-match fallback
    import difflib
    choices = {}
    for it in items:
        for val in (it.get("name"), it.get("item_name")):
            if val:
                choices[_norm(val)] = it
    best = difflib.get_close_matches(qn, list(choices.keys()), n=1, cutoff=0.72)
    return choices[best[0]] if best else None


def _get_item_actual_qty(item_code):
    """Return total actual_qty across warehouses from ERPNext Bin table."""
    try:
        bins = frappe.get_all(
            "Bin",
            filters={"item_code": item_code},
            fields=["actual_qty"],
        )
        return round(sum(flt(b.get("actual_qty")) for b in bins), 2)
    except Exception:
        return None


@frappe.whitelist()

def _extract_inline_price(text_seg):
    if not text_seg:
        return None
    m = re.search(r'(?:@|at\b|price\b|each\b|r\s*(?=\d)|zar\s*(?=\d))\s*r?\s*(\d+(?:[.,]\d{1,2})?)', str(text_seg), flags=re.IGNORECASE)
    if m:
        try:
            return float(m.group(1).replace(",", "."))
        except Exception:
            return None
    return None

@frappe.whitelist()
def parse_mobile_order_prompt(prompt="", doctype="Quotation"):
    """Parse a pasted WhatsApp/text order into matched Party, Items, and optional Bin stock."""
    _assert_erp_user()
    if doctype not in ITEMIZED_DOCTYPES:
        doctype = "Quotation"
    if not frappe.has_permission(doctype, "create") and not frappe.has_permission(doctype, "read"):
        frappe.throw(f"Not permitted to access {doctype}.", frappe.PermissionError)

    raw_prompt = (prompt or "").strip()
    if not raw_prompt:
        frappe.throw("Please paste an order message or prompt.")

    party_type = "Supplier" if doctype in BUYING_DOCTYPES else "Customer"
    name_fld = "customer_name" if party_type == "Customer" else "supplier_name"

    ai_cfg = _get_ai_settings()
    engine = "fallback"
    parsed = None
    if ai_cfg:
        try:
            parsed = _call_openai_compatible_llm(raw_prompt, doctype, ai_cfg)
            if parsed:
                engine = "ai"
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Mobile ERP AI Order Parser")
            parsed = None

    if not parsed:
        parsed = _fallback_parse_prompt(raw_prompt)
        engine = "fallback"

    parties = frappe.get_all(
        party_type,
        filters={"disabled": 0},
        fields=["name", name_fld],
        limit_page_length=250,
    )
    items = frappe.get_all(
        "Item",
        filters={"disabled": 0},
        fields=["name", "item_name", "standard_rate", "stock_uom"],
        limit_page_length=2000,
    )

    matched_party = _fuzzy_match_party(parsed.get("party") or "", party_type, parties)
    matched_items = []
    unmatched_items = []

    prompt_price = _extract_inline_price(raw_prompt)
    for row in (parsed.get("items") or []):
        raw_item_name = (row.get("name") or "").strip()
        qty = flt(row.get("qty") or 1)
        if not raw_item_name or qty <= 0:
            continue
        inline_rate = _extract_inline_price(raw_item_name)
        clean_item_name = re.sub(
            r'\s*(?:@|at\b|price\b|each\b|r\s*(?=\d)|zar\s*(?=\d))\s*r?\s*\d+(?:[.,]\d{1,2})?.*$',
            '',
            raw_item_name,
            flags=re.IGNORECASE,
        ).strip() or raw_item_name
        hit = _fuzzy_match_item(clean_item_name, items)
        if hit:
            code = hit.get("name")
            actual_qty = _get_item_actual_qty(code)
            chosen_rate = (
                inline_rate
                if inline_rate is not None
                else (flt(row.get("rate")) if flt(row.get("rate")) > 0 else (prompt_price if prompt_price is not None and len(parsed.get("items") or []) == 1 else flt(hit.get("standard_rate") or 0)))
            )
            q_low = clean_item_name.lower()
            cands = [
                {"item_code": x.get("name"), "item_name": x.get("item_name") or x.get("name"), "rate": flt(x.get("standard_rate") or 0)}
                for x in items
                if q_low in str(x.get("name") or "").lower() or q_low in str(x.get("item_name") or "").lower()
            ][:6]
            matched_items.append({
                "item_code": code,
                "item_name": hit.get("item_name") or code,
                "qty": qty,
                "rate": flt(chosen_rate),
                "stock_uom": hit.get("stock_uom") or "",
                "actual_qty": actual_qty,
                "low_stock": actual_qty is not None and qty > actual_qty,
                "candidates": cands if len(cands) > 1 else [],
            })
        else:
            unmatched_items.append({"name": raw_item_name, "qty": qty})

    return {
        "ok": 1,
        "engine": engine,
        "doctype": doctype,
        "party_type": party_type,
        "party": matched_party,
        "items": matched_items,
        "unmatched_items": unmatched_items,
    }

@frappe.whitelist()
def export_payment_allocation_csv(name=""):
    _assert_erp_user()
    pe_name = (name or "").strip()
    filters = {"docstatus": 1}
    if pe_name:
        filters["parent"] = pe_name
    rows = frappe.get_all(
        "Payment Entry Reference",
        filters=filters,
        fields=["parent", "reference_name", "allocated_amount"],
        order_by="parent desc, idx asc",
        limit_page_length=500,
    )
    lines = ["payment_reference,invoice_reference,allocated_amount"]
    for r in rows:
        lines.append(f"{r.parent},{r.reference_name},{flt(r.allocated_amount):.2f}")
    frappe.response["filename"] = f"{pe_name or 'payment_allocations'}_split.csv"
    frappe.response["filecontent"] = "\n".join(lines)
    frappe.response["type"] = "download"
