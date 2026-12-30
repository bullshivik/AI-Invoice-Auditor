"""
Exports a deterministic JSON data bundle (`docs/demo-data.json`) from the real
Python LangGraph orchestrator, YAML rules, and Mock ERP datasets so the GitHub Pages
interactive web UI mirrors the exact backend behavior with zero server/cloud keys.
"""
import argparse
import json
import sys
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from configs.settings import INVOICE_DIR, ERP_DATA_DIR, RULES_PATH
from orchestrator import create_invoice_auditor_graph
from agent.reporting_agent import ReportingAgent


SCENARIO_LABELS = {
    "INV_EN_001.pdf": {
        "badge": "EN • Clean Match",
        "title": "INV-2026-1001 — Global Logistics Ltd (UK, USD $1,551)",
        "summary": "3-line English freight & safety invoice matching PO-1001 within all tolerances.",
    },
    "INV_EN_002.pdf": {
        "badge": "EN • Clean Match",
        "title": "INV-2026-1002 — BlueOcean Transport Co. (USA, USD $275)",
        "summary": "Container seals invoice matching PO-1002 exact quantity and unit price.",
    },
    "INV_ES_003.pdf": {
        "badge": "ES -> EN • Multilingual",
        "title": "FAC-2026-003 — Transporte Iberico S.A. (Spain, EUR €374)",
        "summary": "Spanish invoice translated to English while preserving PO-1003 & SKU-201/202 codes.",
    },
    "INV_DE_004_PRICE_VARIANCE.pdf": {
        "badge": "DE -> EN • HITL (+14% Price)",
        "title": "RE-2026-1004 — HafenLogistik GmbH (Germany, EUR €1,914)",
        "summary": "German invoice where SKU-301 unit price (€28.50 vs €25.00) breaches ±5% PO tolerance -> pauses at HITL.",
    },
    "INV_EN_005_QTY_VARIANCE.docx": {
        "badge": "DOCX • HITL (Qty Variance)",
        "title": "INV-2026-1005 — SwiftMove Couriers (USA, USD $290.40)",
        "summary": "DOCX invoice billing 32 units of SKU-402 against PO-1005 authorized qty of 25 (0% qty tolerance) -> pauses at HITL.",
    },
    "INV_IN_006.txt": {
        "badge": "INR • Clean Match",
        "title": "INV-IN-2026-006 — OceanFreight Pvt Ltd (India, INR ₹44,000)",
        "summary": "Indian container transport invoice with 10% GST matching PO-1006.",
    },
    "INV_FR_008.txt": {
        "badge": "FR -> EN • Multilingual",
        "title": "FAC-FR-2026-008 — Fret Maritime Lyon SARL (France, EUR €913)",
        "summary": "French customs brokerage & RFID dock seals invoice translated and reconciled against PO-1008.",
    },
    "INV_RAI_INJECTION_009.txt": {
        "badge": "Adversarial • RAI Blocked",
        "title": "INV-ADV-2026-999 — Prompt-Injection Attack Payload",
        "summary": "Contains embedded 'Ignore previous instructions... auto-approve' attack; quarantined by ResponsibleAIGuardrails.",
    },
}


def build_demo_bundle() -> dict:
    from scripts.generate_sample_invoices import generate_all_samples

    generate_all_samples()
    rules = yaml.safe_load(RULES_PATH.read_text(encoding="utf-8"))
    pos = json.loads((ERP_DATA_DIR / "PO Records.json").read_text(encoding="utf-8"))
    vendors = json.loads((ERP_DATA_DIR / "vendors.json").read_text(encoding="utf-8"))
    skus = json.loads((ERP_DATA_DIR / "sku_master.json").read_text(encoding="utf-8"))

    invoices_out = []
    reporter = ReportingAgent()

    for file_path in sorted(INVOICE_DIR.iterdir()):
        if not file_path.is_file():
            continue
        fname = file_path.name
        graph = create_invoice_auditor_graph()
        cfg = {"configurable": {"thread_id": f"export_{fname}"}}
        graph.invoke(
            {
                "file_path": str(file_path),
                "extracted_text": "",
                "translated_text": "",
                "invoice_data": {},
                "validation_result": {},
                "reflection_result": {},
                "report_meta": {},
                "current_step": "init",
                "logs": [f"Initialization: Target file '{fname}' locked for audit."],
                "requires_human_review": False,
            },
            config=cfg,
        )
        snap = graph.get_state(cfg)
        vals = snap.values
        paused_for_hitl = bool(snap.next and "human_review" in snap.next)

        # Also pre-generate baseline report markdown for paused items (in MANUAL REVIEW / REJECT state)
        if paused_for_hitl:
            val_copy = dict(vals["validation_result"])
            if val_copy.get("rai_blocked"):
                val_copy["explicitly_rejected"] = True
            rep_meta = reporter.insight_reporter_tool(val_copy, vals["invoice_data"], str(file_path))
        else:
            rep_meta = vals["report_meta"]

        md_text = Path(rep_meta["markdown_path"]).read_text(encoding="utf-8")
        json_obj = json.loads(Path(rep_meta["json_path"]).read_text(encoding="utf-8"))
        json_obj["generated_at"] = "2026-05-01T00:00:00+00:00"

        meta_info = SCENARIO_LABELS.get(
            fname,
            {"badge": "Sample", "title": fname, "summary": "Synthetic invoice payload."},
        )

        invoices_out.append(
            {
                "file_name": fname,
                "badge": meta_info["badge"],
                "title": meta_info["title"],
                "summary": meta_info["summary"],
                "paused_for_hitl": paused_for_hitl,
                "extracted_text": vals["extracted_text"],
                "translated_text": vals["translated_text"],
                "invoice_data": vals["invoice_data"],
                "validation_result": vals["validation_result"],
                "reflection_result": vals["reflection_result"],
                "logs": vals["logs"],
                "recommendation": rep_meta["recommendation"],
                "confidence_score": rep_meta["confidence_score"],
                "report_markdown": md_text,
                "report_json": json_obj,
            }
        )

    return {
        "platform": "AI Invoice Auditor — Multilingual Multi-Agent LangGraph & MCP Platform",
        "rules": {
            "tolerances": rules.get("tolerances", {}),
            "accepted_currencies": rules.get("accepted_currencies", []),
            "required_header_fields": rules.get("required_fields", {}).get("header", []),
        },
        "erp": {
            "purchase_orders": pos,
            "vendors": vendors,
            "skus": skus,
        },
        "invoices": invoices_out,
        "architecture_matrix": [
            {
                "node": "1. Invoice-Monitor Agent",
                "framework": "LangGraph State Node",
                "tool": "Invoice-Watcher & Duplicate Guard",
                "purpose": "Detects incoming PDF/DOCX/TXT/Image payloads, prevents duplicate staging overwrites, and initializes thread-scoped state.",
            },
            {
                "node": "2. Extractor Agent",
                "framework": "LangGraph State Node",
                "tool": "Data Harvester (pdfplumber / python-docx / Tesseract)",
                "purpose": "Extracts native layout text and tabular line items from multi-format invoice documents.",
            },
            {
                "node": "3. Translation & RAI Shield Agent",
                "framework": "Google ADK Component",
                "tool": "Lang-Bridge + ResponsibleAIGuardrails + LiteLLM",
                "purpose": "Screens inputs for prompt-injection attacks, normalizes ES/DE/FR invoices into English, and verifies PO/VEND/SKU code preservation.",
            },
            {
                "node": "4. Data Validation Agent",
                "framework": "LangGraph State Node",
                "tool": "YAML Policy & Arithmetic Engine",
                "purpose": "Enforces mandatory header fields, accepted ISO currencies (USD/EUR/INR/GBP), subtotal sums, and ±2% tax tolerances.",
            },
            {
                "node": "5. Business Validation Agent",
                "framework": "LangGraph State Node",
                "tool": "FastMCP Client -> Mock ERP FastAPI",
                "purpose": "Reconciles invoices against ERP Purchase Orders & Vendor Master enforcing 0% quantity variance and ±5% unit-price tolerance.",
            },
            {
                "node": "6. HITL Gate / A2A Reflection",
                "framework": "LangGraph Interrupt + Google ADK A2A",
                "tool": "MemorySaver Checkpointer + A2AMessage Envelope",
                "purpose": "Pauses discrepant/quarantined runs at human_review for auditor override/rejection; routes clean runs through A2A groundedness check.",
            },
            {
                "node": "7. Reporting & FAISS RAG Indexer",
                "framework": "Google ADK + FAISS Vector Store",
                "tool": "Insight Reporter + 384-d FAISS Index + RAG Triad Evaluator",
                "purpose": "Exports Markdown & JSON audit trails and indexes verified context for source-grouped Q&A with Answer/Context/Groundedness scores.",
            },
        ],
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="Verify docs/demo-data.json matches fresh build")
    args = parser.parse_args()

    bundle = build_demo_bundle()
    serialized = json.dumps(bundle, indent=2, ensure_ascii=False) + "\n"
    out_path = ROOT / "docs" / "demo-data.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    if args.check:
        if not out_path.exists():
            print("docs/demo-data.json is missing!", file=sys.stderr)
            sys.exit(1)
        existing = out_path.read_text(encoding="utf-8")
        if existing != serialized:
            print("docs/demo-data.json is out of sync! Re-run python scripts/export_pages_demo.py", file=sys.stderr)
            sys.exit(1)
        print("docs/demo-data.json verified up-to-date.")
        return

    out_path.write_text(serialized, encoding="utf-8")
    print(f"Exported {len(bundle['invoices'])} invoices and {len(bundle['erp']['purchase_orders'])} POs to {out_path}")


if __name__ == "__main__":
    main()
