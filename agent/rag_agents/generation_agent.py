import os
from typing import List, Dict, Any
import litellm
from configs.settings import LITELLM_MODEL, AWS_REGION
from agent.telemetry import observe


class GenerationAgent:
    """Synthesizes grounded, source-isolated answers over retrieved invoice chunks."""

    @observe(name="Response-Synthesizer Tool Execution")
    def response_synthesizer_tool(self, query: str, context_chunks: List[Dict[str, Any]]) -> str:
        if not context_chunks:
            return "No audited invoice records are indexed yet, or no matching context was found."

        if os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"):
            context_blocks = "\n".join(
                f"[Source: {c['source']}]\n{c['text']}\n---" for c in context_chunks[:4]
            )
            prompt = f"""You are an enterprise AI Invoice Auditor assistant. Answer the user's question strictly using the labeled invoice audit chunks below. Group findings clearly by source filename and cite exact invoice numbers, PO numbers, totals, and discrepancy statuses.

Context:
{context_blocks}

Question: {query}
Answer:"""
            try:
                res = litellm.completion(
                    model=LITELLM_MODEL,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=0.0,
                    aws_region_name=AWS_REGION,
                )
                return res.choices[0].message.content.strip()
            except Exception:
                pass

        # Deterministic grounded synthesis grouped by invoice source
        q_lower = query.lower()
        selected = context_chunks[:3]
        if any(k in q_lower for k in ["discrepanc", "fail", "mismatch", "review", "reject", "variance", "error"]):
            flagged = [
                c for c in context_chunks
                if any(w in c["text"].lower() for w in ["failed", "manual review", "reject", "variance", "mismatch", "blocked"])
            ]
            if flagged:
                selected = flagged[:4]
        elif any(k in q_lower for k in ["approv", "pass", "clean"]):
            approved = [
                c for c in context_chunks
                if "recommendation: approved" in c["text"].lower() or "status: passed" in c["text"].lower()
            ]
            if approved:
                selected = approved[:4]

        lines = ["**Grounded Invoice Audit Findings (Grouped by Source):**", ""]
        seen_sources = set()
        for c in selected:
            src = c["source"]
            if src in seen_sources:
                continue
            seen_sources.add(src)
            meta = c.get("metadata") or {}
            if meta:
                inv_no = meta.get("invoice_no", src)
                vendor = meta.get("vendor_name", "Unknown Vendor")
                po = meta.get("po_number", "N/A")
                curr = meta.get("currency", "")
                tot = meta.get("total_amount", 0.0)
                rec = meta.get("recommendation", "AUDITED")
                errs = meta.get("errors") or []
                issue_summary = "; ".join(errs) if errs else "Zero ERP or arithmetic discrepancies."
                lines.append(
                    f"- **`{src}`** — Invoice `{inv_no}` | Vendor: **{vendor}** | PO: `{po}` | "
                    f"Total: **{curr} {float(tot):,.2f}** | Disposition: **{rec}**\n"
                    f"  - *Audit Detail:* {issue_summary}"
                )
            else:
                snippet = " ".join(ln.strip() for ln in c["text"].splitlines() if ln.strip())[:260]
                lines.append(f"- **`{src}`** — {snippet}")

        return "\n".join(lines)
