import hashlib
import os
import pickle
import re
from typing import List, Dict, Any
import faiss
import litellm
import numpy as np
from configs.settings import VECTORSTORE_DIR, LITELLM_EMBED_MODEL, AWS_REGION
from agent.telemetry import observe

EMBED_DIM = 384


def compute_embedding_vector(text: str) -> np.ndarray:
    """Uses AWS Bedrock Cohere embeddings when configured, or deterministic 384-d lexical+trigram vectors offline."""
    if os.getenv("AWS_ACCESS_KEY_ID") and os.getenv("AWS_SECRET_ACCESS_KEY"):
        try:
            res = litellm.embedding(
                model=LITELLM_EMBED_MODEL,
                input=[text],
                aws_region_name=AWS_REGION,
            )
            vec = np.array(res["data"][0]["embedding"][:EMBED_DIM], dtype=np.float32)
            norm = np.linalg.norm(vec)
            return vec / norm if norm > 0 else vec
        except Exception:
            pass

    vec = np.zeros(EMBED_DIM, dtype=np.float32)
    tokens = re.findall(r"[a-z0-9_-]{2,}", (text or "").lower())
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % EMBED_DIM
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        weight = 2.2 if re.match(r"^(?:po|inv|fac|vend|sku)-", tok) else 1.0
        vec[idx] += sign * weight
        # Character 3-grams for partial/fuzzy matching
        for i in range(max(0, len(tok) - 2)):
            tri = tok[i : i + 3]
            td = hashlib.blake2b(tri.encode("utf-8"), digest_size=4).digest()
            t_idx = int.from_bytes(td, "little") % EMBED_DIM
            vec[t_idx] += 0.35

    norm = np.linalg.norm(vec)
    if norm > 0:
        vec /= norm
    return vec


class IndexingAgent:
    """Splits verified invoice audit context and persists vectors + metadata in FAISS."""

    @observe(name="Vector-Indexer Tool Execution")
    def vector_indexer_tool(self, text: str, file_name: str = "unknown_source", metadata: Dict[str, Any] = None) -> str:
        if not text or not isinstance(text, str) or not text.strip():
            return "Empty text payload provided. Indexing aborted."

        VECTORSTORE_DIR.mkdir(parents=True, exist_ok=True)
        index_path = VECTORSTORE_DIR / "invoice_index.faiss"
        pkl_path = VECTORSTORE_DIR / "documents.pkl"

        chunk_size = 900
        overlap = 150
        raw_chunks = [text[i : i + chunk_size] for i in range(0, len(text), chunk_size - overlap)]

        existing_docs: List[Dict[str, Any]] = []
        if pkl_path.exists():
            with open(pkl_path, "rb") as f:
                loaded = pickle.load(f)
                existing_docs = [d for d in loaded if isinstance(d, dict) and d.get("source") != file_name]

        for chunk in raw_chunks:
            entry = {"text": chunk, "source": file_name}
            if metadata:
                entry["metadata"] = metadata
            existing_docs.append(entry)

        matrix = np.vstack([compute_embedding_vector(d["text"]) for d in existing_docs]).astype(np.float32)
        index = faiss.IndexFlatIP(EMBED_DIM)
        index.add(matrix)

        faiss.write_index(index, str(index_path))
        with open(pkl_path, "wb") as f:
            pickle.dump(existing_docs, f)

        return f"Indexed {len(raw_chunks)} chunk(s) for {file_name} ({len(existing_docs)} total chunks in FAISS)."

    def index_document(self, text: str, file_name: str) -> str:
        return self.vector_indexer_tool(text, file_name)
