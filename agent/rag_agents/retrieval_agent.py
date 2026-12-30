import pickle
import re
from typing import List, Dict, Any
import faiss
import numpy as np
from configs.settings import VECTORSTORE_DIR
from agent.rag_agents.indexing_agent import compute_embedding_vector
from agent.telemetry import observe


class RetrievalAgent:
    """Retrieves top-matching invoice audit chunks from the FAISS vector index."""

    @observe(name="Semantic-Retriever Tool Execution")
    def semantic_retriever_tool(self, query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        index_path = VECTORSTORE_DIR / "invoice_index.faiss"
        pkl_path = VECTORSTORE_DIR / "documents.pkl"
        if not index_path.exists() or not pkl_path.exists():
            return []

        with open(pkl_path, "rb") as f:
            documents = pickle.load(f)
        if not documents:
            return []

        index = faiss.read_index(str(index_path))
        q_vec = np.expand_dims(compute_embedding_vector(query), axis=0).astype(np.float32)
        k = min(top_k, len(documents))
        scores, indices = index.search(q_vec, k)

        q_tokens = set(re.findall(r"[a-z0-9_-]{2,}", query.lower()))
        results: List[Dict[str, Any]] = []
        for score, idx in zip(scores[0], indices[0]):
            if 0 <= idx < len(documents):
                doc = documents[idx]
                txt = doc.get("text", "") if isinstance(doc, dict) else str(doc)
                src = doc.get("source", "unknown_source") if isinstance(doc, dict) else "unknown_source"
                meta = doc.get("metadata", {}) if isinstance(doc, dict) else {}
                doc_tokens = set(re.findall(r"[a-z0-9_-]{2,}", txt.lower()))
                overlap = len(q_tokens & doc_tokens) / max(1, len(q_tokens))
                combined = float(score) * 0.65 + overlap * 0.35
                results.append(
                    {
                        "text": txt,
                        "score": round(combined, 4),
                        "source": src,
                        "metadata": meta,
                    }
                )

        # If the user explicitly named an invoice ID, PO number, or filename, prioritize exact matches
        explicit_ids = [m.lower() for m in re.findall(r"\b(?:po-\d+|inv[-_a-z0-9]+|fac[-_a-z0-9]+|vend-\d+|sku-\d+)\b", query, re.I)]
        if explicit_ids:
            exact = [
                r for r in results
                if any(eid in r["text"].lower() or eid in r["source"].lower() for eid in explicit_ids)
            ]
            if exact:
                return sorted(exact, key=lambda x: x["score"], reverse=True)

        return sorted(results, key=lambda x: x["score"], reverse=True)
