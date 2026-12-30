"""
Streamlit Dashboard for AI Invoice Auditor (3-Tab Session-Scoped Experience).
1. Audit Pipeline — Simple single/bulk invoice upload & trigger, live progress bar, inline HITL prompt when needed.
2. Audit Reports & ERP Match — Populated dynamically ONLY from invoices audited in the active session.
3. Ask RAG Assistant — Session-only Q&A strictly over invoices audited in the active session (resets on refresh).
"""
import json
import os
import sys
import time
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import requests
import streamlit as st
from configs.settings import INVOICE_DIR, MOCK_ERP_URL
from orchestrator import create_invoice_auditor_graph
from agent.reporting_agent import ReportingAgent

st.set_page_config(
    page_title="AI Invoice Auditor",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded",
)

mcp_connected = False
try:
    mcp_connected = requests.get(f"{MOCK_ERP_URL}/health", timeout=1.0).status_code == 200
except Exception:
    mcp_connected = False

if "compiled_graph" not in st.session_state:
    st.session_state.compiled_graph = create_invoice_auditor_graph()
if "session_audits" not in st.session_state:
    st.session_state.session_audits = []
if "pending_hitl" not in st.session_state:
    st.session_state.pending_hitl = []
if "rag_chat" not in st.session_state:
    st.session_state.rag_chat = []
if "run_seq" not in st.session_state:
    st.session_state.run_seq = 0

with st.sidebar:
    st.header("🧾 Session Overview")
    st.metric("Audited This Session", len(st.session_state.session_audits))
    st.metric("Awaiting Human Review", len(st.session_state.pending_hitl))
    st.divider()
    if mcp_connected:
        st.success("MCP Mock ERP Connected")
    else:
        st.info("Embedded ERP Mode Ready")
    if st.button("🔄 Reset Current Session", use_container_width=True):
        st.session_state.session_audits = []
        st.session_state.pending_hitl = []
        st.session_state.rag_chat = []
        st.rerun()

st.title("🧾 AI Invoice Auditor")
st.caption("Upload or pick one or multiple invoices, run the automated audit pipeline, review generated reports, and query your session results.")

tab_pipeline, tab_reports, tab_rag = st.tabs(
    [
        "⚡ 1. Audit Pipeline",
        f"📋 2. Audit Reports ({len(st.session_state.session_audits)})",
        "💬 3. Ask RAG Assistant",
    ]
)

with tab_pipeline:
    INVOICE_DIR.mkdir(parents=True, exist_ok=True)
    sample_files = sorted(
        f for f in os.listdir(INVOICE_DIR) if f.lower().endswith((".pdf", ".docx", ".txt"))
    )

    col_up, col_pick = st.columns(2)
    with col_up:
        uploaded_files = st.file_uploader(
            "Upload one or multiple invoices (PDF, DOCX, TXT)",
            type=["pdf", "docx", "txt"],
            accept_multiple_files=True,
        )
        uploaded_names = []
        for uf in uploaded_files or []:
            dest = INVOICE_DIR / uf.name
            dest.write_bytes(uf.getvalue())
            uploaded_names.append(uf.name)

    with col_pick:
        picked_samples = st.multiselect(
            "Or select sample invoice(s) from `data/incoming/` (Single or Bulk):",
            options=sample_files,
            default=[],
            placeholder="Choose 1 or multiple sample invoices...",
        )

    queue_names = list(dict.fromkeys(uploaded_names + picked_samples))

    if st.button(
        f"▶️ Run Audit Pipeline ({len(queue_names)} selected)" if queue_names else "▶️ Run Audit Pipeline",
        type="primary",
        use_container_width=True,
        disabled=(len(queue_names) == 0),
    ):
        bar = st.progress(0, text="Initializing multi-agent pipeline...")
        status_box = st.empty()
        total_q = len(queue_names)

        for i, fname in enumerate(queue_names):
            st.session_state.run_seq += 1
            cfg = {"configurable": {"thread_id": f"st_{fname}_{st.session_state.run_seq}"}}
            fpath = str(INVOICE_DIR / fname)

            status_box.info(f"**[{i + 1}/{total_q}]** Extracting, translating & reconciling `{fname}` against ERP...")
            bar.progress(int(((i + 0.45) / total_q) * 100), text=f"Auditing {fname}...")
            time.sleep(0.15)

            st.session_state.compiled_graph.invoke(
                {
                    "file_path": fpath,
                    "extracted_text": "",
                    "translated_text": "",
                    "invoice_data": {},
                    "validation_result": {},
                    "reflection_result": {},
                    "report_meta": {},
                    "current_step": "init",
                    "logs": [f"Started audit for '{fname}'."],
                    "requires_human_review": False,
                },
                config=cfg,
            )
            snap = st.session_state.compiled_graph.get_state(cfg)
            vals = snap.values
            if snap.next and "human_review" in snap.next:
                st.session_state.pending_hitl.append({"file_name": fname, "config": cfg, "values": vals})
            else:
                md_path = Path(vals["report_meta"]["markdown_path"])
                json_path = Path(vals["report_meta"]["json_path"])
                st.session_state.session_audits.insert(
                    0,
                    {
                        "file_name": fname,
                        "recommendation": vals["report_meta"]["recommendation"],
                        "invoice_data": vals["invoice_data"],
                        "validation_result": vals["validation_result"],
                        "markdown": md_path.read_text(encoding="utf-8") if md_path.exists() else "",
                        "json": json.loads(json_path.read_text(encoding="utf-8")) if json_path.exists() else {},
                    },
                )
            bar.progress(int(((i + 1) / total_q) * 100), text=f"Processed {i + 1}/{total_q} invoice(s)")

        status_box.success(
            f"Pipeline run finished: **{total_q}** invoice(s) processed. "
            f"**{len(st.session_state.pending_hitl)}** awaiting human decision below."
        )

    if st.session_state.pending_hitl:
        st.divider()
        st.subheader(f"🛠️ Action Needed: Human Review ({len(st.session_state.pending_hitl)})")
        item = st.session_state.pending_hitl[0]
        fname = item["file_name"]
        vals = item["values"]
        inv_d = vals.get("invoice_data", {})
        errs = vals.get("validation_result", {}).get("errors", [])

        st.warning(
            f"**`{fname}`** (`{inv_d.get('invoice_no', 'N/A')}` • PO `{inv_d.get('po_number', 'N/A')}`) paused for review:"
        )
        for e in errs:
            st.write(f"- ❌ {e}")

        note = st.text_input("Reviewer Note", value="Reviewed against vendor PO documentation.", key=f"note_{fname}")
        c1, c2 = st.columns(2)
        if c1.button("✅ Approve & Generate Report", use_container_width=True, type="primary"):
            upd = dict(vals["validation_result"])
            upd["status"] = "PASSED"
            upd["ui_override"] = True
            upd["comment"] = note
            st.session_state.compiled_graph.update_state(
                item["config"], {"validation_result": upd, "requires_human_review": False}, as_node="human_review"
            )
            fin = st.session_state.compiled_graph.invoke(None, config=item["config"])
            md_p = Path(fin["report_meta"]["markdown_path"])
            js_p = Path(fin["report_meta"]["json_path"])
            st.session_state.session_audits.insert(
                0,
                {
                    "file_name": fname,
                    "recommendation": fin["report_meta"]["recommendation"],
                    "invoice_data": fin["invoice_data"],
                    "validation_result": fin["validation_result"],
                    "markdown": md_p.read_text(encoding="utf-8") if md_p.exists() else "",
                    "json": json.loads(js_p.read_text(encoding="utf-8")) if js_p.exists() else {},
                },
            )
            st.session_state.pending_hitl.pop(0)
            st.rerun()

        if c2.button("🚫 Reject & Quarantine", use_container_width=True):
            upd = dict(vals["validation_result"])
            upd["status"] = "FAILED"
            upd["explicitly_rejected"] = True
            upd["comment"] = note
            st.session_state.compiled_graph.update_state(
                item["config"], {"validation_result": upd, "requires_human_review": False}, as_node="human_review"
            )
            fin = st.session_state.compiled_graph.invoke(None, config=item["config"])
            md_p = Path(fin["report_meta"]["markdown_path"])
            js_p = Path(fin["report_meta"]["json_path"])
            st.session_state.session_audits.insert(
                0,
                {
                    "file_name": fname,
                    "recommendation": fin["report_meta"]["recommendation"],
                    "invoice_data": fin["invoice_data"],
                    "validation_result": fin["validation_result"],
                    "markdown": md_p.read_text(encoding="utf-8") if md_p.exists() else "",
                    "json": json.loads(js_p.read_text(encoding="utf-8")) if js_p.exists() else {},
                },
            )
            st.session_state.pending_hitl.pop(0)
            st.rerun()

with tab_reports:
    if not st.session_state.session_audits:
        st.info("No audit reports generated in this session yet. Run single or bulk invoices in **Tab 1 (Audit Pipeline)** first.")
    else:
        combined_md = "\n\n---\n\n".join(rep["markdown"] for rep in st.session_state.session_audits)
        dl_label = (
            "⬇ Download Audit Report (.md)"
            if len(st.session_state.session_audits) == 1
            else f"⬇ Download Bulk Audit Reports ({len(st.session_state.session_audits)} Invoices)"
        )
        st.download_button(
            label=dl_label,
            data=combined_md,
            file_name=(
                f"audit_{st.session_state.session_audits[0]['file_name']}.md"
                if len(st.session_state.session_audits) == 1
                else f"bulk_audit_reports_{len(st.session_state.session_audits)}.md"
            ),
            mime="text/markdown",
        )
        for rep in st.session_state.session_audits:
            d = rep["invoice_data"]
            with st.expander(
                f"📋 {rep['file_name']} — {d.get('invoice_no')} | PO: {d.get('po_number')} | {rep['recommendation']}",
                expanded=True,
            ):
                t_md, t_erp = st.tabs(["Executive Audit Report", "Matched ERP PO Record"])
                with t_md:
                    st.markdown(rep["markdown"])
                with t_erp:
                    erp_po = rep["validation_result"].get("erp_po")
                    if erp_po:
                        st.json(erp_po)
                    else:
                        st.warning("No matching ERP Purchase Order record found for this invoice.")

with tab_rag:
    if not st.session_state.session_audits:
        st.info("Session RAG index is empty. Process at least one invoice in **Tab 1** to ask questions about your audited invoices.")
    else:
        st.caption(f"Answering strictly over **{len(st.session_state.session_audits)}** invoice(s) audited in your current session. Memory clears when your session ends.")
        for msg in st.session_state.rag_chat:
            with st.chat_message(msg["role"]):
                st.markdown(msg["content"])

        q = st.chat_input("Ask about totals, vendors, PO matches, or discrepancies from this session...")
        if q:
            st.session_state.rag_chat.append({"role": "user", "content": q})
            with st.chat_message("user"):
                st.markdown(q)

            from agent.rag_agents.generation_agent import GenerationAgent
            from agent.rag_agents.rag_orchestrator import ReflectionAgentRAG

            session_chunks = [
                {
                    "source": rep["file_name"],
                    "score": 0.85,
                    "text": rep["markdown"],
                    "metadata": {
                        **rep["invoice_data"],
                        "recommendation": rep["recommendation"],
                        "errors": rep["validation_result"].get("errors", []),
                    },
                }
                for rep in st.session_state.session_audits
            ]
            gen = GenerationAgent()
            evaluator = ReflectionAgentRAG()
            ans = gen.response_synthesizer_tool(q, session_chunks)
            triad = evaluator.rag_evaluator_tool(q, session_chunks, ans)

            with st.chat_message("assistant"):
                st.markdown(ans)
                c1, c2, c3 = st.columns(3)
                c1.metric("Answer Relevance", f"{triad['answer_relevance']:.2f}")
                c2.metric("Context Relevance", f"{triad['context_relevance']:.2f}")
                c3.metric("Groundedness", f"{triad['groundedness']:.2f}")
            st.session_state.rag_chat.append({"role": "assistant", "content": ans})
