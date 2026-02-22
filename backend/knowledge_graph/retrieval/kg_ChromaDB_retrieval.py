# # -*- coding: utf-8 -*-
"""
kg_ChromaDB_retrieval.py (MPNet, idempotent; "no-match => None")

- Embedding: sentence-transformers/all-mpnet-base-v2 (768-d)
- ChromaDB HNSW (cosine)
- Optional Cross-Encoder re-ranking
- Hardened: OOD/gibberish guards; thresholds
- Self-heal: re-resolve collection by NAME and retry once if stale UUID (404)
"""

from __future__ import annotations

import os
import re
import time
import logging
import threading
from typing import Any, Dict, List, Optional

import chromadb
from chromadb import HttpClient
from sentence_transformers import SentenceTransformer

# Optional CrossEncoder
_CROSS_ENCODER_AVAILABLE = True
try:
    from sentence_transformers import CrossEncoder  # type: ignore
except Exception:
    _CROSS_ENCODER_AVAILABLE = False

# ================================
# Config
# ================================
EMBEDDING_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
TOP_K: int = 16
DOC_TYPE_FILTER: Optional[str] = "node"
NORMALIZE_QUERY: bool = True

FORCE_COLLECTION_NAME: Optional[str] = "demo_kg"

# Cross-encoder reranking (optional)
RERANK_ENABLE: bool = True
CROSS_ENCODER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANK_TOP_K: int = 20
RERANK_MIN_NORM_SCORE: float = 0.15

# Thresholds
RAW_COSINE_MIN: float = 0.40
MIN_SIMILARITY: float = 0.50

# Light lexical nudge (for ranking only)
LEXICAL_MAX_BONUS: float = 0.03

# Simple gibberish detection toggle
ENABLE_GIBBERISH_GUARD: bool = True

# ================================
# Logging (FIXED)
# ================================
_logger = logging.getLogger("chromdb_retrival")
if not _logger.handlers:
    handler = logging.StreamHandler()
    # Use asctime + datefmt; do NOT put %m/%d in fmt directly.
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    _logger.addHandler(handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False  # avoid double-logging in some environments

# ================================
# Singletons
# ================================
__embedding_model_lock = threading.Lock()
__embedding_model: Optional[SentenceTransformer] = None
__collection_lock = threading.Lock()
__collection = None
__cross_encoder_lock = threading.Lock()
__cross_encoder = None

# ================================
# Helpers
# ================================
def _tokenize(text: str) -> List[str]:
    return re.findall(r"\w+", (text or "").lower())

def _lexical_overlap_score(query: str, candidate_text: str) -> float:
    q_tokens = set(_tokenize(query))
    if not q_tokens:
        return 0.0
    c_tokens = set(_tokenize(candidate_text))
    if not c_tokens:
        return 0.0
    inter = len(q_tokens & c_tokens)
    union = len(q_tokens | c_tokens)
    if union == 0:
        return 0.0
    jacc = inter / union
    return min(LEXICAL_MAX_BONUS, LEXICAL_MAX_BONUS * jacc)

def _is_gibberish(q: str) -> bool:
    q = (q or "").strip()
    if len(q) < 3:
        return True
    if " " not in q and len(q) > 10:
        vowels = re.findall(r"[aeiouAEIOU]", q)
        if len(vowels) <= 1:
            return True
    if re.search(r"(.)\1{3,}", q):
        return True
    alphas = re.findall(r"[A-Za-z]", q)
    if len(alphas) / max(1, len(q)) < 0.2 and not any(ch.isalnum() for ch in q):
        return True
    return False

def _get_embedding_model() -> SentenceTransformer:
    global __embedding_model
    if __embedding_model is None:
        with __embedding_model_lock:
            if __embedding_model is None:
                _logger.info("Loading embedding model: %s", EMBEDDING_MODEL_NAME)
                __embedding_model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    return __embedding_model

def _get_cross_encoder():
    global __cross_encoder
    if not RERANK_ENABLE:
        return None
    if not _CROSS_ENCODER_AVAILABLE:
        _logger.warning("CrossEncoder package not available; skipping rerank")
        return None
    if __cross_encoder is None:
        with __cross_encoder_lock:
            if __cross_encoder is None:
                try:
                    _logger.info("Loading CrossEncoder model: %s", CROSS_ENCODER_MODEL)
                    __cross_encoder = CrossEncoder(CROSS_ENCODER_MODEL)
                except Exception as e:
                    _logger.warning("Failed to load CrossEncoder (%s); skipping rerank", e)
                    __cross_encoder = None
    return __cross_encoder

def _connect_chroma_with_retries(
    host: str, port: int, collection_name: str, retries: int = 5, backoff: float = 0.8
):
    last_err: Optional[Exception] = None
    for attempt in range(1, retries + 1):
        try:
            _logger.info(
                "Connecting to ChromaDB at %s:%d (attempt %d/%d) | collection=%s",
                host, port, attempt, retries, collection_name
            )
            client: HttpClient = chromadb.HttpClient(host=host, port=port)
            collection = client.get_or_create_collection(
                name=collection_name,
                metadata={"hnsw:space": "cosine"},
            )
            _logger.info(
                "Connected to ChromaDB | host=%s port=%d collection=%s",
                host, port, collection_name
            )
            return collection
        except Exception as e:
            last_err = e
            _logger.warning("Failed to connect to ChromaDB: %s", e)
            time.sleep(min(5.0, backoff * attempt))
    raise RuntimeError(
        f"Unable to connect to ChromaDB at {host}:{port} after {retries} attempts: {last_err}"
    )

def _load_chroma_collection(chroma_creds: Dict[str, Any]):
    global __collection
    if __collection is None:
        with __collection_lock:
            if __collection is None:
                host = chroma_creds["host"]
                port = int(chroma_creds["port"])
                collection_name = FORCE_COLLECTION_NAME or chroma_creds["collection_name"]
                __collection = _connect_chroma_with_retries(host, port, collection_name)
    return __collection

def _refresh_chroma_collection(chroma_creds: Dict[str, Any]):
    global __collection
    with __collection_lock:
        __collection = None
    return _load_chroma_collection(chroma_creds)

def _to_similarity_from_distance(distance: float) -> float:
    # When using cosine space in Chroma, distance = 1 - cosine_similarity
    return 1.0 - float(distance)

def _build_candidate_text(metadata: Dict[str, Any], document: Optional[str]) -> str:
    parts: List[str] = []
    for k in ("title", "name", "label", "node_type", "type", "feature", "epic", "summary", "description"):
        v = metadata.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    if document and document.strip():
        parts.append(document.strip())
    return " \n".join(parts)

# ================================
# Core retrieval
# ================================
def _retrieve_dense_candidates(
    query: str,
    chroma_creds: Dict[str, Any],
    k: int = TOP_K,
    doc_type: Optional[str] = DOC_TYPE_FILTER,
) -> List[Dict[str, Any]]:
    query = (query or "").strip()
    if not query:
        return []

    model = _get_embedding_model()
    collection = _load_chroma_collection(chroma_creds)

    try:
        q_emb = model.encode(query, normalize_embeddings=NORMALIZE_QUERY).tolist()
    except Exception as e:
        _logger.error("Embedding failed for query '%s': %s", query, e)
        return []

    where_filter = {"doc_type": doc_type} if doc_type else None

    def _do_query(col):
        return col.query(
            query_embeddings=[q_emb],
            n_results=max(k, 8),
            where=where_filter,
            include=["metadatas", "documents", "distances"],
        )

    try:
        res = _do_query(collection)
    except Exception as e:
        msg = str(e)
        # Self-heal on stale collection handle / 404
        if ("Collection [" in msg and "does not exist" in msg) or ("404" in msg and "Collection" in msg):
            _logger.warning("Stale Chroma collection handle. Re-resolving by NAME and retrying once...")
            try:
                collection = _refresh_chroma_collection(chroma_creds)
                res = _do_query(collection)
            except Exception as e2:
                _logger.error("Retry after collection refresh failed for '%s': %s", query, e2)
                return []
        else:
            _logger.error("Chroma query failed for '%s': %s", query, e)
            return []

    ids = (res.get("ids") or [[]])[0]
    if not ids:
        return []
    dists = (res.get("distances") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]

    candidates: List[Dict[str, Any]] = []
    for i, _id in enumerate(ids):
        dist = float(dists[i])
        raw_cos = _to_similarity_from_distance(dist)
        meta = metas[i] if i < len(metas) else {}
        doc = docs[i] if i < len(docs) else None
        text = _build_candidate_text(meta, doc)
        sim = raw_cos + _lexical_overlap_score(query, text)
        sim = max(0.0, min(1.0, sim))
        candidates.append({
            "id": _id,
            "raw_cosine": raw_cos,
            "similarity": sim,
            "distance": dist,
            "metadata": meta,
            "document": doc,
            "text": text,
        })

    candidates.sort(key=lambda x: x["similarity"], reverse=True)
    return candidates

def _maybe_rerank_with_cross_encoder(query: str, candidates: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    if not candidates:
        return candidates
    ce = _get_cross_encoder()
    if ce is None:
        return candidates

    pool = candidates[: min(RERANK_TOP_K, len(candidates))]
    pairs = [(query, c.get("text") or "") for c in pool]

    try:
        scores = ce.predict(pairs)
    except Exception as e:
        _logger.warning("CrossEncoder scoring failed: %s", e)
        return candidates

    min_s, max_s = float(min(scores)), float(max(scores))
    denom = (max_s - min_s) if (max_s - min_s) > 1e-6 else 1.0

    reranked = []
    for c, s in zip(pool, scores):
        ce_norm = (float(s) - min_s) / denom  # 0..1
        combined = 0.85 * ce_norm + 0.15 * c["similarity"]
        cc = dict(c)
        cc["ce_norm"] = ce_norm
        cc["similarity"] = combined
        reranked.append(cc)

    reranked.sort(key=lambda x: x["similarity"], reverse=True)

    if len(candidates) > len(reranked):
        tail = candidates[len(reranked):]
        reranked.extend(tail)
    return reranked

def find_most_similar_id(
    query: str,
    chroma_creds: Dict[str, Any],
    min_similarity: float = MIN_SIMILARITY,
    top_k: int = TOP_K,
    doc_type: Optional[str] = DOC_TYPE_FILTER,
) -> Optional[str]:
    query = (query or "").strip()
    if not query:
        _logger.info("Empty query; returning None")
        return None

    if ENABLE_GIBBERISH_GUARD and _is_gibberish(query):
        _logger.info("Query flagged as gibberish/OOD; returning None | query=%r", query)
        return None

    candidates = _retrieve_dense_candidates(query, chroma_creds=chroma_creds, k=top_k, doc_type=doc_type)
    if not candidates:
        _logger.info("No candidates retrieved for query: %r", query)
        return None

    # Filter by RAW cosine floor
    strong = [c for c in candidates if c.get("raw_cosine", 0.0) >= float(RAW_COSINE_MIN)]
    if not strong:
        top = candidates[0]
        _logger.info(
            "All candidates below RAW cosine floor (%.3f). Best | id=%s | raw_cos=%.3f | dist=%.3f | query=%r",
            float(RAW_COSINE_MIN), top.get("id"), top.get("raw_cosine", 0.0), top.get("distance", 0.0), query
        )
        return None

    # Optional reranking
    strong = _maybe_rerank_with_cross_encoder(query, strong)

    best = strong[0]
    final_sim = float(best.get("similarity", 0.0))
    raw_cos = float(best.get("raw_cosine", 0.0))
    dist = float(best.get("distance", 0.0))
    ce_norm = float(best.get("ce_norm", 0.0)) if "ce_norm" in best else None

    if RERANK_ENABLE and _CROSS_ENCODER_AVAILABLE and ce_norm is not None:
        if ce_norm < float(RERANK_MIN_NORM_SCORE):
            _logger.info(
                "Top candidate CE score below floor (ce=%.3f < %.3f) | id=%s | raw_cos=%.3f | dist=%.3f | query=%r",
                ce_norm, float(RERANK_MIN_NORM_SCORE), best.get("id"), raw_cos, dist, query
            )
            return None

    _logger.info(
        "Top candidate | id=%s | final_sim=%.3f | raw_cos=%.3f | dist=%.3f | ce_norm=%s | query=%r",
        best.get("id"), final_sim, raw_cos, dist,
        f"{ce_norm:.3f}" if ce_norm is not None else "n/a",
        query,
    )

    if raw_cos < float(RAW_COSINE_MIN) or final_sim < float(min_similarity):
        _logger.info(
            "Top candidate below thresholds (raw_cos=%.3f < %.3f OR final_sim=%.3f < %.3f) | id=%s | query=%r",
            raw_cos, float(RAW_COSINE_MIN), final_sim, float(min_similarity), best.get("id"), query
        )
        return None

    return str(best.get("id")) if best.get("id") is not None else None

# ================================
# MAIN (CLI)
# ================================
if __name__ == "__main__":
    import sys
    from pathlib import Path

    # So we can import Postgres creds helpers from ../ingestion
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "ingestion")))
    try:
        from setup_credentials_postgres import get_postgres_connection, get_credentials
    except Exception as e:
        print("❌ Failed to import Postgres credential helpers:", e)
        raise

    conn = get_postgres_connection()
    chroma_creds = get_credentials(conn, "chromadb")
    if FORCE_COLLECTION_NAME:
        chroma_creds["collection_name"] = FORCE_COLLECTION_NAME

    q = " ".join(sys.argv[1:]) if len(sys.argv) > 1 else input("Query: ").strip()
    print(f"🔍 Querying for: {q!r}")
    best_id = find_most_similar_id(q, chroma_creds=chroma_creds)
    print("Best ID:", best_id)