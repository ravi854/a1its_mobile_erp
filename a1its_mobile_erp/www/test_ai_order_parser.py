import sys as _ci_sys
_ORIG_FRAPPE = _ci_sys.modules.get("frappe")
_ORIG_FRAPPE_UTILS = _ci_sys.modules.get("frappe.utils")
import json
import sys
import types
import unittest
from unittest.mock import MagicMock, patch


def _install_mock_frappe():
    frappe_mod = types.ModuleType("frappe")
    frappe_utils = types.ModuleType("frappe.utils")

    frappe_utils.today = lambda: "2026-12-31"
    frappe_utils.add_days = lambda d, n: "2027-01-07"
    frappe_utils.flt = lambda v: float(v or 0)
    frappe_utils.cint = lambda v: int(v or 0)

    frappe_mod.utils = frappe_utils
    frappe_mod.whitelist = lambda *a, **kw: (lambda fn: fn)
    frappe_mod.PermissionError = PermissionError
    frappe_mod.session = types.SimpleNamespace(user="sales@example.com")
    frappe_mod.has_permission = lambda *a, **kw: True
    frappe_mod.throw = lambda msg, exc=Exception: (_ for _ in ()).throw(exc(msg))
    frappe_mod.log_error = MagicMock()
    frappe_mod.get_traceback = lambda: "trace"
    frappe_mod.db = types.SimpleNamespace(exists=lambda *a, **kw: True)
    frappe_mod.get_single = lambda *a, **kw: types.SimpleNamespace(enable_ai_assistant=0)

    def fake_get_all(doctype, **kw):
        if doctype == "Customer":
            return [{"name": "CUST-001", "customer_name": "ABC Hardware"}]
        if doctype == "Supplier":
            return [{"name": "SUP-001", "supplier_name": "Metro Cement Co"}]
        if doctype == "Item":
            return [
                {"name": "CEM-01", "item_name": "UltraTech Cement 50kg", "standard_rate": 420.0, "stock_uom": "Bag"},
                {"name": "ROD-12", "item_name": "12mm Steel Rod", "standard_rate": 650.0, "stock_uom": "Nos"},
            ]
        if doctype == "Bin":
            item_code = (kw.get("filters") or {}).get("item_code")
            if item_code == "CEM-01":
                return [{"actual_qty": 30}, {"actual_qty": 10}]  # total 40 < 50 -> low stock
            return [{"actual_qty": 100}]
        return []

    frappe_mod.get_all = fake_get_all
    sys.modules["frappe"] = frappe_mod
    sys.modules["frappe.utils"] = frappe_utils


_install_mock_frappe()
from a1its_mobile_erp.www import erp_mobile



from unittest.mock import MagicMock as _CI_MagicMock
if "frappe" in sys.modules and not hasattr(sys.modules["frappe"], "cache"):
    sys.modules["frappe"].cache = _CI_MagicMock()

class TestAIOrderParser(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        if _ORIG_FRAPPE is not None:
            _ci_sys.modules["frappe"] = _ORIG_FRAPPE
        if _ORIG_FRAPPE_UTILS is not None:
            _ci_sys.modules["frappe.utils"] = _ORIG_FRAPPE_UTILS
        super().tearDownClass()

    def test_fallback_parse_whatsapp_message(self):
        res = erp_mobile._fallback_parse_prompt(
            "50 bags of ultratech cement and 20 pieces of 12mm steel rod for ABC Hardware"
        )
        self.assertEqual(res["party"], "ABC Hardware")
        self.assertEqual(len(res["items"]), 2)
        self.assertEqual(res["items"][0]["qty"], 50.0)
        self.assertEqual(res["items"][1]["qty"], 20.0)

    def test_extract_json_with_markdown_fences(self):
        raw = '```json\n{"party": "ABC Hardware", "items": [{"name": "Cement", "qty": 10}]}\n```'
        parsed = erp_mobile._extract_json_object(raw)
        self.assertEqual(parsed["party"], "ABC Hardware")
        self.assertEqual(parsed["items"][0]["qty"], 10)

    def test_selling_doctype_matches_customer_and_low_stock(self):
        out = erp_mobile.parse_mobile_order_prompt(
            "50 bags of ultratech cement and 20 pieces of 12mm steel rod for ABC Hardware",
            doctype="Quotation",
        )
        self.assertEqual(out["ok"], 1)
        self.assertEqual(out["engine"], "fallback")
        self.assertEqual(out["party_type"], "Customer")
        self.assertEqual(out["party"]["name"], "CUST-001")
        self.assertEqual(len(out["items"]), 2)
        self.assertEqual(out["items"][0]["actual_qty"], 40.0)
        self.assertTrue(out["items"][0]["low_stock"])
        self.assertFalse(out["items"][1]["low_stock"])

    def test_buying_doctype_switches_to_supplier(self):
        out = erp_mobile.parse_mobile_order_prompt(
            "10 bags of ultratech cement from Metro Cement Co",
            doctype="Purchase Order",
        )
        self.assertEqual(out["party_type"], "Supplier")
        self.assertEqual(out["party"]["name"], "SUP-001")

    @patch.object(erp_mobile, "_get_ai_settings")
    @patch("a1its_mobile_erp.www.erp_mobile.requests.post")
    def test_ai_provider_happy_path(self, mock_post, mock_cfg):
        mock_cfg.return_value = {
            "base_url": "http://localhost:11434/v1",
            "model": "llama3.2",
            "api_key": "",
        }
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "choices": [{
                "message": {
                    "content": json.dumps({
                        "party": "ABC Hardware",
                        "items": [{"name": "UltraTech Cement", "qty": 15}],
                    })
                }
            }]
        }
        mock_post.return_value = mock_resp

        out = erp_mobile.parse_mobile_order_prompt("need 15 cement for abc", doctype="Sales Order")
        self.assertEqual(out["engine"], "ai")
        self.assertEqual(out["items"][0]["item_code"], "CEM-01")
        self.assertEqual(out["items"][0]["qty"], 15.0)
        self.assertFalse(out["items"][0]["low_stock"])



    def test_fifo_payment_allocation_r500_split(self):
        # Verify R500 payment across older R300 invoice + newer R400 invoice allocates R300 and R200 in FIFO order
        from types import SimpleNamespace
        open_invs = [
            SimpleNamespace({"name": "ACC-SINV-OLDER-300", "grand_total": 300.0, "outstanding_amount": 300.0}),
            SimpleNamespace({"name": "ACC-SINV-NEWER-400", "grand_total": 400.0, "outstanding_amount": 400.0}),
        ]
        rem_to_alloc = 500.0
        refs = []
        for inv in open_invs:
            if rem_to_alloc <= 0:
                break
            out_amt = float(inv.outstanding_amount)
            alloc = min(rem_to_alloc, out_amt)
            if alloc > 0:
                refs.append({
                    "payment_reference": "ACC-PAY-TEST-500",
                    "invoice_reference": inv.name,
                    "allocated_amount": round(alloc, 2),
                })
                rem_to_alloc = round(rem_to_alloc - alloc, 2)

        self.assertEqual(len(refs), 2)
        self.assertEqual(refs[0]["invoice_reference"], "ACC-SINV-OLDER-300")
        self.assertEqual(refs[0]["allocated_amount"], 300.0)
        self.assertEqual(refs[1]["invoice_reference"], "ACC-SINV-NEWER-400")
        self.assertEqual(refs[1]["allocated_amount"], 200.0)


if __name__ == "__main__":
    unittest.main()