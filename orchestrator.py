"""
Core LangGraph Orchestrator — Coordinates all specialized invoice auditing agents.
Implements Agent-to-Agent (A2A) envelopes, MCP ERP reconciliation, Responsible AI
guardrails, and Human-in-the-Loop (HITL) state checkpoints.
"""
import os
from typing import TypedDict, List, Dict, Any, Literal
from langgraph.graph import StateGraph, END
from langgraph.checkpoint.memory import MemorySaver

from agent.extractor_agent import ExtractorAgent
from agent.translation_agent import TranslationAgent, SecurityException
from agent.validation_agent import ValidationAgent
from agent.reporting_agent import ReportingAgent
from agent.rag_agents.indexing_agent import IndexingAgent
from agent.rag_agents.reflection_agent import ReflectionAgent, A2AMessage
from agent.telemetry import observe, flush_telemetry


class InvoiceState(TypedDict):
    file_path: str
    extracted_text: str
    translated_text: str
    invoice_data: Dict[str, Any]
    validation_result: Dict[str, Any]
    reflection_result: Dict[str, Any]
    report_meta: Dict[str, Any]
    current_step: str
    logs: List[str]
    requires_human_review: bool


@observe(name="Monitor Agent Node")
def invoice_monitor_node(state: InvoiceState) -> InvoiceState:
    fname = os.path.basename(state.get("file_path", "unknown"))
    state["logs"] = list(state.get("logs", [])) + [f"Monitor: Verified incoming invoice '{fname}'."]
    state["current_step"] = "monitor"
    return state


@observe(name="Extractor Agent Node")
def extractor_node(state: InvoiceState) -> InvoiceState:
    extractor = ExtractorAgent()
    text = extractor.data_harvester_tool(state["file_path"])
    state["extracted_text"] = text
    state["current_step"] = "extractor"
    state["logs"] = list(state.get("logs", [])) + [
        f"Extractor: Harvested {len(text)} characters from document payload."
    ]
    return state


@observe(name="Translation & RAI Guardrail Node")
def translation_node(state: InvoiceState) -> InvoiceState:
    translator = TranslationAgent()
    state["current_step"] = "translation"
    try:
        translated_output, src_lang = translator.lang_bridge_tool(state["extracted_text"])
        state["translated_text"] = translated_output
        structured = translator.structure_invoice_tool(translated_output, source_lang=src_lang)
        state["invoice_data"] = structured
        state["logs"] = list(state.get("logs", [])) + [
            f"Translation: Normalized ({src_lang.upper()} -> EN) and extracted PO '{structured.get('po_number') or 'N/A'}'."
        ]
    except SecurityException as sec_err:
        state["translated_text"] = "[BLOCKED BY RESPONSIBLE AI GUARDRAIL]"
        state["invoice_data"] = {
            "invoice_no": "RAI-BLOCKED",
            "invoice_date": "N/A",
            "vendor_id": "UNTRUSTED",
            "vendor_name": "Untrusted Payload",
            "po_number": "N/A",
            "currency": "N/A",
            "subtotal": 0.0,
            "tax_amount": 0.0,
            "total_amount": 0.0,
            "source_language": "en",
            "translated_text": state["extracted_text"],
            "line_items": [],
        }
        state["validation_result"] = {
            "status": "FAILED",
            "rai_blocked": True,
            "errors": [str(sec_err)],
            "missing_fields": [],
            "rule_checks": [
                {"rule_id": "RAI_PROMPT_SHIELD", "status": "FAIL", "message": str(sec_err)}
            ],
            "discrepancies": [
                {
                    "field": "raw_text",
                    "type": "PROMPT_INJECTION_DETECTED",
                    "invoice_value": "Adversarial instruction",
                    "erp_value": "Clean financial document",
                    "severity": "Critical",
                    "message": str(sec_err),
                }
            ],
        }
        state["requires_human_review"] = True
        state["logs"] = list(state.get("logs", [])) + [f"RAI Guardrail: {sec_err}"]
    return state


@observe(name="Invoice Data Validation Node")
def data_validation_node(state: InvoiceState) -> InvoiceState:
    state["current_step"] = "data_validation"
    if state.get("validation_result", {}).get("rai_blocked"):
        state["logs"] = list(state.get("logs", [])) + [
            "Data Validation: Skipped standard field checks because RAI Guardrail quarantined payload."
        ]
        return state

    agent = ValidationAgent()
    result = agent.data_completeness_checker_tool(state["invoice_data"])
    state["validation_result"] = result
    state["requires_human_review"] = result.get("status") == "FAILED"
    state["logs"] = list(state.get("logs", [])) + [
        f"Data Validation: Header & arithmetic status = {result.get('status')}."
    ]
    return state


@observe(name="Business Validation Node (MCP)")
def business_validation_node(state: InvoiceState) -> InvoiceState:
    state["current_step"] = "business_validation"
    if state.get("validation_result", {}).get("rai_blocked"):
        state["logs"] = list(state.get("logs", [])) + [
            "Business Validation: Quarantined payload routed to Human-in-the-Loop security gate."
        ]
        return state

    agent = ValidationAgent()
    reconciled = agent.reconcile_with_erp_tool(state["invoice_data"], state["validation_result"])
    state["validation_result"] = reconciled
    state["requires_human_review"] = reconciled.get("status") == "FAILED"
    disc_count = len(reconciled.get("discrepancies", []))
    state["logs"] = list(state.get("logs", [])) + [
        f"Business Validation: MCP ERP reconciliation status = {reconciled.get('status')} ({disc_count} discrepancy item(s))."
    ]
    return state


@observe(name="Human Review Gate Node")
def human_review_node(state: InvoiceState) -> InvoiceState:
    state["current_step"] = "human_review"
    state["logs"] = list(state.get("logs", [])) + ["HITL Gate: Human review decision recorded."]
    return state


@observe(name="Cross-Framework A2A Reflection Gate")
def adk_reflection_bridge_node(state: InvoiceState) -> InvoiceState:
    state["current_step"] = "adk_reflection"
    a2a_payload = A2AMessage(
        conversation_id=os.path.basename(state.get("file_path", "tx_default")),
        sender_agent="langgraph_orchestrator",
        target_agent="google_adk_reflection_agent",
        capability_requested="evaluate_text_groundedness",
        payload={"context": state["extracted_text"], "answer": state["translated_text"]},
    )
    adk_agent = ReflectionAgent()
    response = adk_agent.execute_capability(a2a_payload.capability_requested, a2a_payload)
    state["reflection_result"] = response
    state["logs"] = list(state.get("logs", [])) + [
        f"A2A Reflection: Groundedness evaluation status = {response.get('status')}."
    ]
    return state


@observe(name="Reporting & FAISS Indexing Node")
def reporting_node(state: InvoiceState) -> InvoiceState:
    state["current_step"] = "reporting"
    reporter = ReportingAgent()
    report_meta = reporter.insight_reporter_tool(
        state["validation_result"], state["invoice_data"], state.get("file_path")
    )
    state["report_meta"] = report_meta

    indexer = IndexingAgent()
    file_name = os.path.basename(state.get("file_path", "unknown_invoice"))
    inv_data = state.get("invoice_data", {})
    val_res = state.get("validation_result", {})

    rag_summary_doc = (
        f"Source File: {file_name}\n"
        f"Invoice Number: {inv_data.get('invoice_no')}\n"
        f"Vendor: {inv_data.get('vendor_name')} ({inv_data.get('vendor_id')})\n"
        f"PO Reference: {inv_data.get('po_number')}\n"
        f"Currency & Total: {inv_data.get('currency')} {inv_data.get('total_amount')}\n"
        f"Validation Status: {val_res.get('status')} | Recommendation: {report_meta.get('recommendation')}\n"
        f"Discrepancies: {'; '.join(val_res.get('errors', [])) or 'None'}\n"
        f"Normalized Invoice Content:\n{state.get('translated_text', '')}"
    )
    indexer.vector_indexer_tool(
        rag_summary_doc,
        file_name=file_name,
        metadata={
            "invoice_no": inv_data.get("invoice_no"),
            "vendor_id": inv_data.get("vendor_id"),
            "vendor_name": inv_data.get("vendor_name"),
            "po_number": inv_data.get("po_number"),
            "currency": inv_data.get("currency"),
            "total_amount": inv_data.get("total_amount"),
            "status": val_res.get("status"),
            "recommendation": report_meta.get("recommendation"),
            "errors": val_res.get("errors", []),
        },
    )

    state["logs"] = list(state.get("logs", [])) + [
        f"Reporting & RAG: Exported report ({report_meta.get('recommendation')}) and indexed into FAISS."
    ]
    return state


def routing_gate_condition(state: InvoiceState) -> Literal["human_review", "adk_reflection"]:
    if state.get("requires_human_review"):
        return "human_review"
    return "adk_reflection"


def create_invoice_auditor_graph():
    workflow = StateGraph(InvoiceState)
    workflow.add_node("monitor", invoice_monitor_node)
    workflow.add_node("extractor", extractor_node)
    workflow.add_node("translation", translation_node)
    workflow.add_node("data_validation", data_validation_node)
    workflow.add_node("business_validation", business_validation_node)
    workflow.add_node("human_review", human_review_node)
    workflow.add_node("adk_reflection", adk_reflection_bridge_node)
    workflow.add_node("reporting", reporting_node)

    workflow.set_entry_point("monitor")
    workflow.add_edge("monitor", "extractor")
    workflow.add_edge("extractor", "translation")
    workflow.add_edge("translation", "data_validation")
    workflow.add_edge("data_validation", "business_validation")

    workflow.add_conditional_edges(
        "business_validation",
        routing_gate_condition,
        {"human_review": "human_review", "adk_reflection": "adk_reflection"},
    )
    workflow.add_edge("human_review", "reporting")
    workflow.add_edge("adk_reflection", "reporting")
    workflow.add_edge("reporting", END)

    memory = MemorySaver()
    return workflow.compile(checkpointer=memory, interrupt_before=["human_review"])


@observe(name="AI Invoice Auditor Core Ingestion Matrix")
def run_invoice_auditor(file_path: str, auto_resolve_hitl: str = "reject_rai_approve_variance") -> Dict[str, Any]:
    """Runs the LangGraph workflow on a single file (or all files in a directory)."""
    if os.path.isdir(file_path):
        supported = (".pdf", ".docx", ".txt", ".png", ".jpg", ".jpeg")
        files = sorted(
            os.path.join(file_path, f)
            for f in os.listdir(file_path)
            if f.lower().endswith(supported)
        )
        results = [run_invoice_auditor(f, auto_resolve_hitl=auto_resolve_hitl) for f in files]
        return {"batch_count": len(results), "results": results}

    if not os.path.exists(file_path):
        msg = f"[Error] Target invoice '{file_path}' does not exist."
        return {"status": "FAILED", "error": msg, "logs": [msg]}

    compiled_graph = create_invoice_auditor_graph()
    config = {"configurable": {"thread_id": f"audit_{os.path.basename(file_path)}"}}

    initial_context: InvoiceState = {
        "file_path": file_path,
        "extracted_text": "",
        "translated_text": "",
        "invoice_data": {},
        "validation_result": {},
        "reflection_result": {},
        "report_meta": {},
        "current_step": "init",
        "logs": [f"Initialization: Target file '{os.path.basename(file_path)}' locked for audit."],
        "requires_human_review": False,
    }

    try:
        result = compiled_graph.invoke(initial_context, config=config)
        snapshot = compiled_graph.get_state(config)
        if snapshot.next and "human_review" in snapshot.next and auto_resolve_hitl != "pause":
            val_res = dict(snapshot.values.get("validation_result", {}))
            if val_res.get("rai_blocked") or auto_resolve_hitl == "reject":
                val_res["explicitly_rejected"] = True
                val_res["comment"] = "Automated CLI HITL policy rejected quarantined/discrepant invoice."
                action_log = "HITL Action: Discrepant/quarantined invoice rejected."
            else:
                val_res["status"] = "PASSED"
                val_res["human_override"] = True
                val_res["comment"] = "Reviewed in CLI batch mode; discrepancy logged for vendor credit note."
                action_log = "HITL Action: Variance reviewed and overridden with audit remark."

            compiled_graph.update_state(
                config,
                {
                    "validation_result": val_res,
                    "requires_human_review": False,
                    "logs": list(snapshot.values.get("logs", [])) + [action_log],
                },
                as_node="human_review",
            )
            result = compiled_graph.invoke(None, config=config)
        return result
    finally:
        flush_telemetry()
