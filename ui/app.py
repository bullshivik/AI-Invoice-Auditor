"""
Streamlit Dashboard for AI Invoice Auditor.
Provides Multi-Agent LangGraph Execution, Interactive Human-in-the-Loop (HITL) Review,
Agentic RAG Q&A with Triad Evaluation Metrics, Compliance Reports, and Architecture Matrix.
"""
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import requests
import streamlit as st
from configs.settings import INVOICE_DIR, REPORTS_DIR, MOCK_ERP_URL
from orchestrator import create_invoice_auditor_graph
from main import AgenticRAGSystem

st.set_page_config(
    page_title="AI Invoice Auditor Dashboard",
    page_icon="🧾",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
<style>
    .main-header { font-size: 2.2rem; font-weight: 800; color: #122C56; margin-bottom: 0.2rem; }
    .sub-caption { color: #475569; margin-bottom: 1rem; }
</style>
""",
    unsafe_allow_html=True,
)

mcp_connected = False
try:
    resp = requests.get(f"{MOCK_ERP_URL}/health", timeout=1.0)
    mcp_connected = resp.status_code == 200
except Exception:
    mcp_connected = False

langfuse_enabled = bool(os.getenv("LANGFUSE_PUBLIC_KEY") and os.getenv("LANGFUSE_SECRET_KEY"))

with st.sidebar:
    st.header("⚙️ Configuration Matrix")
    st.info(f"**Staging Directory:**\n`data/incoming`")
    st.info(f"**Reports Directory:**\n`reports/`")
    st.divider()
    st.header("📊 Active System Status")
    if mcp_connected:
        st.success(f"MCP / Mock ERP Online ({MOCK_ERP_URL})")
    else:
        st.warning("Mock ERP HTTP Offline — Using Embedded ERP Fallback")
    if langfuse_enabled:
        st.success("Langfuse Cloud Tracing Enabled")
    else:
        st.info("Langfuse Local Mode (Optional Cloud Keys)")

st.markdown('<div class="main-header">🧾 AI Invoice Auditor</div>', unsafe_allow_html=True)
st.markdown(
    '<div class="sub-caption">Multilingual Agentic AI Invoice Auditing • LangGraph + MCP ERP Reconciliation + Responsible AI Guardrails + HITL</div>',
    unsafe_allow_html=True,
)

tab1, tab2, tab3, tab4 = st.tabs(
    [
        "⚡ Process Pipeline & HITL",
        "❓ Support QA Hub (RAG)",
        "📋 Audit Reports",
        "🏗️ Framework Spec Matrix",
    ]
)

if "compiled_graph" not in st.session_state:
    st.session_state.compiled_graph = create_invoice_auditor_graph()
if "active_thread_config" not in st.session_state:
    st.session_state.active_thread_config = None
if "active_target_file" not in st.session_state:
    st.session_state.active_target_file = None
if "run_counter" not in st.session_state:
    st.session_state.run_counter = 1

with tab1:
    INVOICE_DIR.mkdir(parents=True, exist_ok=True)
    staged_files = sorted(
        f for f in os.listdir(INVOICE_DIR) if f.lower().endswith((".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg"))
    )

    col1, col2 = st.columns([2, 1])
    with col1:
        st.subheader("Select or Upload Invoice Payload")
        selected_existing = st.selectbox(
            "Choose a staged sample invoice from `data/incoming`:",
            options=staged_files if staged_files else ["(No staged files)"],
        )
        uploaded_file = st.file_uploader(
            "Or upload a new invoice document (PDF, DOCX, TXT, PNG/JPG)",
            type=["pdf", "docx", "txt", "png", "jpg", "jpeg"],
        )
        if uploaded_file:
            dest = INVOICE_DIR / uploaded_file.name
            if not dest.exists():
                dest.write_bytes(uploaded_file.getvalue())
                st.success(f"Staged `{uploaded_file.name}` into `data/incoming/`.")
            selected_existing = uploaded_file.name

    with col2:
        st.subheader("Workspace Inventory")
        st.metric("Staged Invoices", len(staged_files))
        if st.button("🔍 Scan Incoming Folder", use_container_width=True):
            for fname in staged_files:
                st.write(f"- 📄 `{fname}`")

    st.divider()
    target_path = str(INVOICE_DIR / selected_existing) if staged_files and selected_existing in staged_files else None

    active_cfg = st.session_state.active_thread_config
    paused_snapshot = st.session_state.compiled_graph.get_state(active_cfg) if active_cfg else None
    is_paused = bool(paused_snapshot and paused_snapshot.next and "human_review" in paused_snapshot.next)

    if st.button(
        "▶️ Execute Multi-Agent LangGraph Audit" if not is_paused else "🔄 Start Fresh Audit on Selected Invoice",
        type="primary",
        use_container_width=True,
    ):
        if not target_path:
            st.error("No valid invoice selected.")
        else:
            st.session_state.run_counter += 1
            thread_id = f"ui_{os.path.basename(target_path)}_{st.session_state.run_counter}"
            cfg = {"configurable": {"thread_id": thread_id}}
            st.session_state.active_thread_config = cfg
            st.session_state.active_target_file = target_path

            init_state = {
                "file_path": target_path,
                "extracted_text": "",
                "translated_text": "",
                "invoice_data": {},
                "validation_result": {},
                "reflection_result": {},
                "report_meta": {},
                "current_step": "init",
                "logs": [f"UI Trigger: Locked `{os.path.basename(target_path)}` for audit."],
                "requires_human_review": False,
            }
            st.session_state.compiled_graph.invoke(init_state, config=cfg)
            st.rerun()

    if st.session_state.active_thread_config:
        snap = st.session_state.compiled_graph.get_state(st.session_state.active_thread_config)
        vals = snap.values or {}
        if vals:
            st.markdown("#### Agent Execution Trace")
            for entry in vals.get("logs", []):
                st.write(f"• {entry}")

            if snap.next and "human_review" in snap.next:
                st.warning("### 🛠️ Human-in-the-Loop (HITL) Breakpoint — Discrepancy Resolution Required")
                val_res = vals.get("validation_result", {})
                c_left, c_right = st.columns(2)
                with c_left:
                    st.markdown("**Flagged Policy / ERP Discrepancies:**")
                    for err in val_res.get("errors", []):
                        st.error(f"❌ {err}")
                with c_right:
                    st.markdown("**Extracted Invoice Payload:**")
                    st.json(vals.get("invoice_data", {}))

                decision = st.radio(
                    "Auditor Action",
                    ["Approve & Override Variance", "Reject & Quarantine Invoice"],
                    key="hitl_radio",
                )
                remarks = st.text_input(
                    "Auditor Audit-Trail Remarks",
                    value="Verified supporting freight/PO documentation with vendor.",
                )
                if st.button("✅ Commit HITL Decision & Resume Graph", type="primary"):
                    updated_val = dict(val_res)
                    if decision.startswith("Approve"):
                        updated_val["status"] = "PASSED"
                        updated_val["ui_override"] = True
                        updated_val["comment"] = remarks
                        log_msg = f"HITL Override Approved: {remarks}"
                    else:
                        updated_val["status"] = "FAILED"
                        updated_val["explicitly_rejected"] = True
                        updated_val["comment"] = remarks
                        log_msg = f"HITL Explicitly Rejected: {remarks}"

                    st.session_state.compiled_graph.update_state(
                        st.session_state.active_thread_config,
                        {
                            "validation_result": updated_val,
                            "requires_human_review": False,
                            "logs": list(vals.get("logs", [])) + [log_msg],
                        },
                        as_node="human_review",
                    )
                    st.session_state.compiled_graph.invoke(None, config=st.session_state.active_thread_config)
                    st.rerun()
            else:
                rec = vals.get("report_meta", {}).get("recommendation", "COMPLETED")
                st.success(f"Audit finalized — Disposition: **{rec}**")
                with st.expander("Inspect Full Final Graph State JSON"):
                    st.json(vals)

with tab2:
    st.header("Invoice Support QA Hub (Agentic FAISS RAG)")
    if "rag_chat_history" not in st.session_state:
        st.session_state.rag_chat_history = []

    for msg in st.session_state.rag_chat_history:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    query = st.chat_input("Ask about audited invoices, PO numbers, vendor totals, or flagged discrepancies...")
    if query:
        st.session_state.rag_chat_history.append({"role": "user", "content": query})
        with st.chat_message("user"):
            st.markdown(query)
        with st.chat_message("assistant"):
            rag = AgenticRAGSystem()
            out = rag.query_pipeline(query)
            ans = out.get("answer", "")
            ev = out.get("evaluation", {})
            st.markdown(ans)
            if ev:
                st.divider()
                st.caption("✨ **RAG Triad Evaluation Scores:**")
                m1, m2, m3, m4 = st.columns(4)
                m1.metric("Answer Relevance", f"{ev.get('answer_relevance', 0):.2f}")
                m2.metric("Context Relevance", f"{ev.get('context_relevance', 0):.2f}")
                m3.metric("Groundedness", f"{ev.get('groundedness', 0):.2f}")
                m4.metric("Overall Score", f"{ev.get('overall_score', 0):.2f}")
            st.session_state.rag_chat_history.append({"role": "assistant", "content": ans})

with tab3:
    st.header("Generated Compliance Audit Reports")
    if REPORTS_DIR.exists():
        md_files = sorted((f for f in os.listdir(REPORTS_DIR) if f.endswith(".md")), reverse=True)
        if md_files:
            for rf in md_files:
                with st.expander(f"📋 {rf}", expanded=(rf == md_files[0])):
                    st.markdown((REPORTS_DIR / rf).read_text(encoding="utf-8"))
        else:
            st.info("No audit reports found yet. Run the pipeline in Tab 1.")

with tab4:
    st.header("Dual-Framework LangGraph + A2A + MCP Specification Matrix")
    st.table(
        [
            {
                "Agent Node": "Invoice-Monitor Agent",
                "Framework": "LangGraph State Node",
                "Protocol / Tooling": "Invoice-Watcher & Duplicate Guard",
            },
            {
                "Agent Node": "Extractor Agent",
                "Framework": "LangGraph State Node",
                "Protocol / Tooling": "pdfplumber / python-docx / Tesseract OCR",
            },
            {
                "Agent Node": "Translation & RAI Agent",
                "Framework": "Google ADK Component",
                "Protocol / Tooling": "Lang-Bridge + ResponsibleAIGuardrails + LiteLLM",
            },
            {
                "Agent Node": "Data Validation Agent",
                "Framework": "LangGraph State Node",
                "Protocol / Tooling": "YAML Policy Engine (Header, ISO Currency, Math)",
            },
            {
                "Agent Node": "Business Validation Agent",
                "Framework": "LangGraph State Node",
                "Protocol / Tooling": "FastMCP Tool Broker -> Mock ERP FastAPI (0% Qty, ±5% Price)",
            },
            {
                "Agent Node": "Human Review / A2A Reflection",
                "Framework": "LangGraph Interrupt + ADK A2A",
                "Protocol / Tooling": "MemorySaver Checkpointer + A2AMessage Groundedness",
            },
            {
                "Agent Node": "Reporting & Vector Indexer",
                "Framework": "Google ADK + FAISS",
                "Protocol / Tooling": "Markdown/JSON Insight Reporter + 384-d FAISS RAG",
            },
        ]
    )
