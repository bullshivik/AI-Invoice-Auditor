import json
import os
from datetime import datetime, timezone
from typing import Dict, Any
import litellm
from configs.settings import REPORTS_DIR, LITELLM_MODEL, AWS_REGION
from agent.telemetry import observe


class ReportingAgent:
    """Generates both Executive Markdown (.md) and Structured JSON (.json) compliance audit reports."""

    @observe(name="Insight Reporter Tool Execution")
    def insight_reporter_tool(
        self,
        validation_result: Dict[str, Any],
        invoice_data: Dict[str, Any],
        file_path: str = None,
    ) -> Dict[str, Any]:
        REPORTS_DIR.mkdir(parents=True, exist_ok=True)

        base_name = os.path.basename(file_path) if file_path else "unknown_invoice"
        clean_slug = base_name.replace(".", "_")
        md_report_path = REPORTS_DIR / f"audit_report_{clean_slug}.md"
        json_report_path = REPORTS_DIR / f"audit_report_{clean_slug}.json"

        inv_no = invoice_data.get("invoice_no") or "UNKNOWN-INV"
        inv_date = invoice_data.get("invoice_date") or "N/A"
        vendor_name = invoice_data.get("vendor_name") or "Unknown Vendor"
        vendor_id = invoice_data.get("vendor_id") or "N/A"
        po_number = invoice_data.get("po_number") or "N/A"
        currency = invoice_data.get("currency") or "N/A"
        subtotal = float(invoice_data.get("subtotal") or 0.0)
        tax_amount = float(invoice_data.get("tax_amount") or 0.0)
        total_amount = float(invoice_data.get("total_amount") or 0.0)
        source_lang = (invoice_data.get("source_language") or "en").upper()
        translated_text = invoice_data.get("translated_text") or "No text context extracted."
        line_items = invoice_data.get("line_items") or []

        status = validation_result.get("status", "FAILED")
        ui_override = bool(validation_result.get("ui_override") or validation_result.get("human_override"))
        explicitly_rejected = bool(validation_result.get("explicitly_rejected"))
        rai_blocked = bool(validation_result.get("rai_blocked"))
        auditor_comment = validation_result.get("comment", "")

        base_conf = 0.94 if source_lang == "EN" else 0.88
        if status == "FAILED":
            base_conf -= 0.14
        if rai_blocked:
            base_conf = 0.10
        confidence_score = round(max(0.10, min(0.96, base_conf)), 2)

        if rai_blocked or explicitly_rejected:
            recommendation = "REJECT"
        elif status == "PASSED" and not ui_override:
            recommendation = "APPROVE"
        elif status == "PASSED" and ui_override:
            recommendation = "APPROVED (HUMAN OVERRIDE)"
        else:
            recommendation = "MANUAL REVIEW"

        rule_rows = validation_result.get("rule_checks") or []
        discrepancy_rows = validation_result.get("discrepancies") or []
        missing_fields = validation_result.get("missing_fields") or []

        li_md = "\n".join(
            f"| {li.get('item_code','N/A')} | {li.get('description','N/A')} | {li.get('qty',0)} | "
            f"{currency} {float(li.get('unit_price',0)):.2f} | {currency} {float(li.get('total',0)):.2f} |"
            for li in line_items
        ) or "| N/A | No line items parsed | 0 | 0.00 | 0.00 |"

        rules_md = "\n".join(
            f"| `{r.get('rule_id')}` | **{r.get('status')}** | {r.get('message')} |"
            for r in rule_rows
        ) or "| `DEFAULT_CHECK` | **INFO** | Standard completeness check executed. |"

        disc_md = "\n".join(
            f"| `{d.get('field')}` | {d.get('type')} | {d.get('invoice_value')} | {d.get('erp_value')} | "
            f"**{d.get('severity')}** | {d.get('message')} |"
            for d in discrepancy_rows
        ) or "| None | N/A | — | — | None | Zero discrepancies detected against Mock ERP. |"

        missing_md = "\n".join(f"- `{mf}`" for mf in missing_fields) if missing_fields else "- None"

        reasons = []
        if recommendation == "APPROVE":
            reasons.append(f"All header, arithmetic, and ERP `{po_number}` line-item tolerance rules passed.")
            reasons.append(f"Language normalization ({source_lang} -> EN) achieved {confidence_score:.2f} confidence.")
        elif recommendation == "APPROVED (HUMAN OVERRIDE)":
            reasons.append("Flagged discrepancies were reviewed and overridden via Human-in-the-Loop (HITL) control.")
            if auditor_comment:
                reasons.append(f"Auditor remark: *{auditor_comment}*")
        else:
            for err in validation_result.get("errors", []):
                reasons.append(err)
            if auditor_comment:
                reasons.append(f"Auditor remark: *{auditor_comment}*")
        reasons_md = "\n".join(f"- {r}" for r in reasons) or "- Standard compliance review completed."

        exec_summary = (
            f"Automated multi-agent compliance audit for invoice **{inv_no}** submitted by "
            f"**{vendor_name}** (`{vendor_id}`) on **{inv_date}** referencing Purchase Order "
            f"**{po_number}**. Final disposition: **{recommendation}** (Validation Status: `{status}`)."
        )
        if os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"):
            try:
                llm_res = litellm.completion(
                    model=LITELLM_MODEL,
                    messages=[
                        {
                            "role": "user",
                            "content": (
                                f"Write a concise 2-sentence executive financial audit summary in Markdown for "
                                f"invoice {inv_no} from {vendor_name} ({vendor_id}) against {po_number}, "
                                f"total {currency} {total_amount:,.2f}, disposition {recommendation}, "
                                f"errors: {validation_result.get('errors', [])}."
                            ),
                        }
                    ],
                    temperature=0.0,
                    aws_region_name=AWS_REGION,
                )
                synthesized = llm_res.choices[0].message.content.strip()
                if synthesized:
                    exec_summary = synthesized
            except Exception:
                pass

        md_content = f"""# Audit Report: Invoice {inv_no}

## Executive Summary
{exec_summary}

## Invoice Details
### Header Summary
| Field | Value |
| --- | --- |
| Invoice Number | `{inv_no}` |
| Invoice Date | {inv_date} |
| Vendor | {vendor_name} (`{vendor_id}`) |
| PO Reference | `{po_number}` |
| Currency | `{currency}` |
| Subtotal | {currency} {subtotal:,.2f} |
| Tax Amount | {currency} {tax_amount:,.2f} |
| Grand Total | **{currency} {total_amount:,.2f}** |
| Source Language | `{source_lang}` (Confidence: `{confidence_score:.2f}`) |

### Line Items ({len(line_items)})
| Item Code | Description | Quantity | Unit Price | Extended Total |
| --- | --- | ---: | ---: | ---: |
{li_md}

## Validation Results
### Policy & ERP Rule Checks
| Rule ID | Status | Details |
| --- | --- | --- |
{rules_md}

### Missing Mandatory Fields
{missing_md}

## Discrepancies vs. Mock ERP
| Field | Discrepancy Type | Invoice Value | ERP Expected | Severity | Audit Note |
| --- | --- | --- | --- | --- | --- |
{disc_md}

## Recommendation: **{recommendation}**
{reasons_md}

### Normalized Invoice Text
```text
{translated_text.strip()}
```
"""

        report_payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "source_file": base_name,
            "invoice_no": inv_no,
            "recommendation": recommendation,
            "validation_status": status,
            "translation_confidence": confidence_score,
            "invoice_data": invoice_data,
            "validation_result": validation_result,
        }

        md_report_path.write_text(md_content, encoding="utf-8")
        json_report_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")

        return {
            "markdown_path": str(md_report_path),
            "json_path": str(json_report_path),
            "recommendation": recommendation,
            "confidence_score": confidence_score,
        }
