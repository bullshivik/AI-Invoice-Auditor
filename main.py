import argparse
import logging
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from configs.settings import INVOICE_DIR
from agent.rag_agents.rag_orchestrator import AgenticRAGSystem

__all__ = ["AgenticRAGSystem", "run_pipeline", "run_rag_query", "run_ui"]


def setup_logging(level: str = "INFO"):
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s | %(name)s | %(levelname)s | %(message)s",
        handlers=[logging.StreamHandler(sys.stdout)],
    )


def run_pipeline(target: str = None):
    from orchestrator import run_invoice_auditor

    target_path = target or str(INVOICE_DIR)
    print(f"\n{'=' * 64}\n  AI Invoice Auditor — Multi-Agent LangGraph Pipeline\n{'=' * 64}")
    return run_invoice_auditor(target_path)


def run_rag_query(query: str):
    rag = AgenticRAGSystem()
    output = rag.query_pipeline(query)
    print(f"\nQuestion: {query}\n{'-' * 48}\n{output['answer']}\n\nTriad Metrics: {output['evaluation']}")
    return output


def run_ui():
    ui_app_path = PROJECT_ROOT / "ui" / "app.py"
    subprocess.run([sys.executable, "-m", "streamlit", "run", str(ui_app_path)], check=False)


def main():
    parser = argparse.ArgumentParser(description="AI Invoice Auditor CLI Control Panel")
    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    pipeline_parser = subparsers.add_parser("pipeline", help="Audit an invoice file or directory via LangGraph")
    pipeline_parser.add_argument("--target", "-t", default=None, help="File or directory path (default: data/incoming)")

    query_parser = subparsers.add_parser("query", help="Query audited invoices via Agentic FAISS RAG")
    query_parser.add_argument("question")

    subparsers.add_parser("ui", help="Launch Streamlit Audit Dashboard")

    args = parser.parse_args()
    setup_logging("INFO")

    if args.command == "pipeline":
        run_pipeline(args.target)
    elif args.command == "query":
        run_rag_query(args.question)
    elif args.command == "ui":
        run_ui()
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
