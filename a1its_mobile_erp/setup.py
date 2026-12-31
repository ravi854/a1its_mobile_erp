import frappe

def ensure_desktop_icon():
    if not frappe.db.exists("DocType", "Desktop Icon"):
        return
    vals = {
        "label": "Mobile ERP",
        "app": "a1its_mobile_erp",
        "icon_type": "App",
        "link_type": "External",
        "link": "/erp-mobile",
        "logo_url": "/assets/a1its_mobile_erp/images/mobile_erp_192.png",
        "standard": 1,
        "hidden": 0,
    }
    existing = frappe.db.get_value("Desktop Icon", {"label": "Mobile ERP"}, "name")
    if existing:
        frappe.db.set_value("Desktop Icon", existing, vals)
    else:
        frappe.get_doc({"doctype": "Desktop Icon", **vals}).insert(ignore_permissions=True)

    # Clear per-user Desktop Layout cache so the newly added tile appears on /desk
    if frappe.db.exists("DocType", "Desktop Layout"):
        for dl in frappe.get_all("Desktop Layout", pluck="name"):
            frappe.delete_doc("Desktop Layout", dl, ignore_permissions=True, force=1)

    frappe.db.commit()

def has_app_permission():
    return frappe.session.user and frappe.session.user != "Guest"
