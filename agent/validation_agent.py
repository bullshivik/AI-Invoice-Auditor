import json
from typing import Dict, Any, List
import requests
import yaml
from configs.settings import ERP_DATA_DIR, MOCK_ERP_URL, RULES_PATH
from agent.telemetry import observe


def _load_rules() -> Dict[str, Any]:
    if RULES_PATH.exists():
        with open(RULES_PATH, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    return {}


def _load_local_erp(filename: str) -> List[Dict[str, Any]]:
    path = ERP_DATA_DIR / filename
    if not path.exists():
        return []
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


class SyncMCPClient:
    """MCP Tool Broker client connecting to Mock ERP HTTP endpoints with local fallback."""

    def __init__(self, url: str):
        self.url = url

    @classmethod
    def connect_transport(cls, url: str):
        return cls(url)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        pass

    def list_tools(self):
        return ["fetch_erp_po", "fetch_erp_vendor"]

    def call_tool(self, tool_name: str, arguments: dict) -> str:
        if tool_name == "fetch_erp_po":
            po_num = (arguments.get("po_number") or "").upper()
            if not po_num:
                return json.dumps({"error": "Missing PO number on invoice"})
            try:
                res = requests.get(f"{MOCK_ERP_URL}/po/{po_num}", timeout=1.5)
                if res.status_code == 200:
                    data = res.json()
                    data["_transport"] = "live_mcp_http"
                    return json.dumps(data)
                if res.status_code == 404:
                    return json.dumps({"error": f"Purchase Order '{po_num}' not found in ERP"})
            except Exception:
                for po in _load_local_erp("PO Records.json"):
                    if po["po_number"].upper() == po_num:
                        copy_po = dict(po)
                        copy_po["_transport"] = "embedded_erp_fallback"
                        return json.dumps(copy_po)
                return json.dumps({"error": f"Purchase Order '{po_num}' not found in ERP"})

        if tool_name == "fetch_erp_vendor":
            vid = (arguments.get("vendor_id") or "").upper()
            try:
                res = requests.get(f"{MOCK_ERP_URL}/vendor/{vid}", timeout=1.5)
                if res.status_code == 200:
                    return json.dumps(res.json())
            except Exception:
                for v in _load_local_erp("vendors.json"):
                    if v["vendor_id"].upper() == vid:
                        return json.dumps(v)
            return json.dumps({"error": f"Vendor '{vid}' not found in ERP"})

        return json.dumps({"error": f"Unknown MCP tool '{tool_name}'"})


class ValidationAgent:
    """Executes YAML data completeness & math rules followed by MCP ERP PO reconciliation."""

    @observe(name="DataCompletenessChecker Tool Execution")
    def data_completeness_checker_tool(self, invoice_data: Dict[str, Any]) -> Dict[str, Any]:
        rules = _load_rules()
        req_headers = rules.get("required_fields", {}).get(
            "header", ["invoice_no", "invoice_date", "vendor_id", "po_number", "currency", "total_amount"]
        )
        accepted_currencies = set(rules.get("accepted_currencies", ["USD", "EUR", "INR", "GBP"]))
        tax_tol_pct = float(rules.get("tolerances", {}).get("tax_difference_percent", 2.0))

        errors: List[str] = []
        missing_fields: List[str] = []
        rule_checks: List[Dict[str, Any]] = []
        discrepancies: List[Dict[str, Any]] = []

        for field in req_headers:
            val = invoice_data.get(field)
            if val is None or val == "" or (field == "total_amount" and float(val) <= 0):
                missing_fields.append(field)

        if missing_fields:
            msg = f"Missing mandatory header fields: {', '.join(missing_fields)}"
            errors.append(msg)
            rule_checks.append({"rule_id": "HEADER_COMPLETENESS", "status": "FAIL", "message": msg})
        else:
            rule_checks.append(
                {"rule_id": "HEADER_COMPLETENESS", "status": "PASS", "message": "All mandatory header fields present."}
            )

        currency = (invoice_data.get("currency") or "").upper()
        if currency not in accepted_currencies:
            msg = f"Currency '{currency or 'N/A'}' is outside accepted ISO currencies ({', '.join(sorted(accepted_currencies))})."
            errors.append(msg)
            rule_checks.append({"rule_id": "ACCEPTED_CURRENCY", "status": "FAIL", "message": msg})
            discrepancies.append(
                {
                    "field": "currency",
                    "type": "UNSUPPORTED_CURRENCY",
                    "invoice_value": currency or "N/A",
                    "erp_value": "USD / EUR / INR / GBP",
                    "severity": "High",
                    "message": msg,
                }
            )
        else:
            rule_checks.append(
                {"rule_id": "ACCEPTED_CURRENCY", "status": "PASS", "message": f"Currency {currency} is policy-approved."}
            )

        line_items = invoice_data.get("line_items") or []
        if not line_items:
            msg = "No structured line items could be extracted from invoice payload."
            errors.append(msg)
            rule_checks.append({"rule_id": "LINE_ITEMS_PRESENT", "status": "FAIL", "message": msg})
        else:
            rule_checks.append(
                {"rule_id": "LINE_ITEMS_PRESENT", "status": "PASS", "message": f"{len(line_items)} line item(s) parsed."}
            )
            calc_sub = round(sum(float(li.get("qty", 0)) * float(li.get("unit_price", 0)) for li in line_items), 2)
            stated_sub = float(invoice_data.get("subtotal", calc_sub))
            tax_amt = float(invoice_data.get("tax_amount", 0.0))
            stated_tot = float(invoice_data.get("total_amount", 0.0))

            if abs(calc_sub - stated_sub) > 0.05:
                msg = f"Subtotal mismatch: line items sum to {calc_sub:.2f} vs stated subtotal {stated_sub:.2f}."
                errors.append(msg)
                rule_checks.append({"rule_id": "SUBTOTAL_CALCULATION", "status": "FAIL", "message": msg})
            else:
                rule_checks.append(
                    {"rule_id": "SUBTOTAL_CALCULATION", "status": "PASS", "message": f"Subtotal verified at {stated_sub:.2f}."}
                )

            expected_tot = round(stated_sub + tax_amt, 2)
            allowed_gap = max(0.05, stated_sub * (tax_tol_pct / 100.0))
            if abs(expected_tot - stated_tot) > allowed_gap:
                msg = f"Total arithmetic mismatch: Subtotal ({stated_sub:.2f}) + Tax ({tax_amt:.2f}) != Total ({stated_tot:.2f})."
                errors.append(msg)
                rule_checks.append({"rule_id": "TOTAL_ARITHMETIC", "status": "FAIL", "message": msg})
            else:
                rule_checks.append(
                    {"rule_id": "TOTAL_ARITHMETIC", "status": "PASS", "message": f"Grand total verified at {stated_tot:.2f}."}
                )

        return {
            "status": "FAILED" if errors else "PASSED",
            "errors": errors,
            "missing_fields": missing_fields,
            "rule_checks": rule_checks,
            "discrepancies": discrepancies,
        }

    @observe(name="MCP Tool Broker Dynamic Call")
    def call_mcp_erp_tool(self, po_number: str) -> Dict[str, Any]:
        with SyncMCPClient.connect_transport("http://localhost:8080/mcp") as mcp:
            raw = mcp.call_tool("fetch_erp_po", {"po_number": po_number})
            return json.loads(raw)

    @observe(name="Business Reconciliation Against ERP PO")
    def reconcile_with_erp_tool(
        self, invoice_data: Dict[str, Any], current_validation: Dict[str, Any]
    ) -> Dict[str, Any]:
        rules = _load_rules()
        price_tol_pct = float(rules.get("tolerances", {}).get("price_difference_percent", 5.0))
        qty_tol_pct = float(rules.get("tolerances", {}).get("quantity_difference_percent", 0.0))

        errors = list(current_validation.get("errors", []))
        rule_checks = list(current_validation.get("rule_checks", []))
        discrepancies = list(current_validation.get("discrepancies", []))

        po_number = (invoice_data.get("po_number") or "").upper()
        erp_po = self.call_mcp_erp_tool(po_number)

        if "error" in erp_po:
            msg = erp_po["error"]
            errors.append(msg)
            rule_checks.append({"rule_id": "ERP_PO_LOOKUP", "status": "FAIL", "message": msg})
            discrepancies.append(
                {
                    "field": "po_number",
                    "type": "PO_NOT_FOUND",
                    "invoice_value": po_number or "MISSING",
                    "erp_value": "N/A",
                    "severity": "High",
                    "message": msg,
                }
            )
            return {
                **current_validation,
                "status": "FAILED",
                "errors": errors,
                "rule_checks": rule_checks,
                "discrepancies": discrepancies,
                "erp_po": None,
            }

        rule_checks.append(
            {
                "rule_id": "ERP_PO_LOOKUP",
                "status": "PASS",
                "message": f"Matched ERP {erp_po['po_number']} ({erp_po.get('_transport', 'mcp')}).",
            }
        )

        # Vendor match check
        inv_vendor = (invoice_data.get("vendor_id") or "").upper()
        erp_vendor = (erp_po.get("vendor_id") or "").upper()
        if inv_vendor and erp_vendor and inv_vendor != erp_vendor:
            msg = f"Vendor mismatch on {po_number}: Invoice has {inv_vendor}, ERP expects {erp_vendor}."
            errors.append(msg)
            rule_checks.append({"rule_id": "ERP_VENDOR_MATCH", "status": "FAIL", "message": msg})
            discrepancies.append(
                {
                    "field": "vendor_id",
                    "type": "VENDOR_MISMATCH",
                    "invoice_value": inv_vendor,
                    "erp_value": erp_vendor,
                    "severity": "High",
                    "message": msg,
                }
            )
        else:
            rule_checks.append(
                {"rule_id": "ERP_VENDOR_MATCH", "status": "PASS", "message": f"Vendor {erp_vendor} verified against PO."}
            )

        # Currency match against PO line items
        erp_items = {li["item_code"].upper(): li for li in erp_po.get("line_items", [])}
        erp_curr = (
            erp_po.get("currency")
            or (next(iter(erp_items.values())).get("currency") if erp_items else "")
        ).upper()
        inv_curr = (invoice_data.get("currency") or "").upper()
        if inv_curr and erp_curr and inv_curr != erp_curr:
            msg = f"Currency mismatch vs {po_number}: Invoice billed in {inv_curr}, ERP PO is {erp_curr}."
            errors.append(msg)
            rule_checks.append({"rule_id": "ERP_CURRENCY_MATCH", "status": "FAIL", "message": msg})
            discrepancies.append(
                {
                    "field": "currency",
                    "type": "PO_CURRENCY_MISMATCH",
                    "invoice_value": inv_curr,
                    "erp_value": erp_curr,
                    "severity": "High",
                    "message": msg,
                }
            )

        # Line-item SKU, quantity (0% tol), and unit price (±5% tol) checks
        line_ok = True
        for li in invoice_data.get("line_items", []):
            sku = (li.get("item_code") or "").upper()
            if sku not in erp_items:
                line_ok = False
                msg = f"Line item {sku} is not authorized on {po_number}."
                errors.append(msg)
                discrepancies.append(
                    {
                        "field": f"{sku}.item_code",
                        "type": "UNAUTHORIZED_SKU",
                        "invoice_value": sku,
                        "erp_value": "Not on PO",
                        "severity": "High",
                        "message": msg,
                    }
                )
                continue

            erp_li = erp_items[sku]
            inv_qty = float(li.get("qty", 0))
            erp_qty = float(erp_li.get("qty", 0))
            qty_diff_pct = (abs(inv_qty - erp_qty) / erp_qty * 100.0) if erp_qty else 100.0
            if qty_diff_pct > qty_tol_pct:
                line_ok = False
                msg = f"{sku} quantity {inv_qty:g} differs from {po_number} quantity {erp_qty:g} (tolerance {qty_tol_pct:g}%)."
                errors.append(msg)
                discrepancies.append(
                    {
                        "field": f"{sku}.qty",
                        "type": "QUANTITY_VARIANCE",
                        "invoice_value": f"{inv_qty:g}",
                        "erp_value": f"{erp_qty:g}",
                        "severity": "High",
                        "message": msg,
                    }
                )

            inv_price = float(li.get("unit_price", 0.0))
            erp_price = float(erp_li.get("unit_price", 0.0))
            price_diff_pct = (abs(inv_price - erp_price) / erp_price * 100.0) if erp_price else 100.0
            if price_diff_pct > price_tol_pct:
                line_ok = False
                msg = (
                    f"{sku} unit price {inv_price:.2f} deviates from {po_number} price {erp_price:.2f} "
                    f"by {price_diff_pct:.1f}% (tolerance ±{price_tol_pct:g}%)."
                )
                errors.append(msg)
                discrepancies.append(
                    {
                        "field": f"{sku}.unit_price",
                        "type": "PRICE_VARIANCE_EXCEEDED",
                        "invoice_value": f"{inv_curr} {inv_price:.2f}",
                        "erp_value": f"{erp_curr} {erp_price:.2f}",
                        "severity": "Medium" if price_diff_pct <= 15 else "High",
                        "message": msg,
                    }
                )

        rule_checks.append(
            {
                "rule_id": "ERP_LINE_TOLERANCE",
                "status": "PASS" if line_ok else "FAIL",
                "message": "All SKUs within 0% qty and ±5% price tolerances."
                if line_ok
                else "One or more line items breached ERP quantity/price tolerances.",
            }
        )

        return {
            "status": "FAILED" if errors else "PASSED",
            "errors": errors,
            "missing_fields": current_validation.get("missing_fields", []),
            "rule_checks": rule_checks,
            "discrepancies": discrepancies,
            "erp_po": erp_po,
        }
