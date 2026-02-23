# -*- coding: utf-8 -*-
"""
kg_ChromaDB_retrieval.py (MPNet, idempotent; acronym-aware; adaptive thresholds)

- Embedding: sentence-transformers/all-mpnet-base-v2 (768-d)
- ChromaDB HNSW (cosine)
- Optional Cross-Encoder re-ranking
- Hardened: OOD/gibberish guards; adaptive thresholds
- Self-heal: re-resolve collection by NAME and retry once if stale UUID (404)
- Keyword-aware: includes `keywords` + `id` in candidate text
"""

from __future__ import annotations

import os
import re
import time
import logging
import threading
from typing import Any, Dict, List, Optional, Tuple

import chromadb
from chromadb import HttpClient
from sentence_transformers import SentenceTransformer

# Optional CrossEncoder
_CE_AVAILABLE = True
try:
    from sentence_transformers import CrossEncoder  # type: ignore
except Exception:
    _CE_AVAILABLE = False

# ================================
# Config
# ================================
EMBEDDING_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
TOP_K: int = 16
DOC_TYPE_FILTER: Optional[str] = "node"
NORMALIZE_QUERY: bool = True

# If you always use a single collection, pin it
FORCE_COLLECTION_NAME: Optional[str] = "demo_kg"

# Cross-encoder reranking (optional)
RERANK_ENABLE: bool = True
CROSS_ENCODER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANK_TOP_K: int = 20
RERANK_MIN_NORM_SCORE: float = 0.15  # 0..1 normalized

# Thresholds (adaptive in code below)
RAW_COSINE_MIN_DEFAULT: float = 0.40
MIN_SIMILARITY_DEFAULT: float = 0.50
EPS: float = 1e-6

# Light lexical nudge (for ranking only)
LEXICAL_MAX_BONUS_SHORT: float = 0.08   # higher for 1-2 word queries
LEXICAL_MAX_BONUS_LONG: float = 0.03

# Simple gibberish detection toggle
ENABLE_GIBBERISH_GUARD: bool = True

# Known acronym expansions for short queries
ACRONYM_EXPANSIONS = {
    "rbac": ["role based access control", "roles", "permissions", "authorization"],
    "oauth": ["oauth 2.0", "oauth2", "open authorization"],
    "oidc": ["openid connect", "oauth2", "id token"],
    "mfa": ["multi factor authentication", "otp", "totp", "2fa"],
    "authn": ["authentication", "login", "identity"],
    "authz": ["authorization", "access control", "permissions"],
}

# Debug: log top N
DEBUG_TOP_N: int = 5

# ================================
# Logging (FIXED)
# ================================
_logger = logging.getLogger("chromdb_retrival")
if not _logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    _logger.addHandler(handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False  # avoid double-logging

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

def _lexical_overlap_score(query: str, candidate_text: str, max_bonus: float) -> float:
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
    return min(max_bonus, max_bonus * jacc)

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

def _expand_query(q: str) -> str:
    base = (q or "").strip()
    toks = set(re.findall(r"[A-Za-z0-9]+", base.lower()))
    extras: List[str] = []
    for tok in toks:
        if tok in ACRONYM_EXPANSIONS:
            extras.extend(ACRONYM_EXPANSIONS[tok])
    return base + (" " + " ".join(extras) if extras else "")

def _adaptive_thresholds(query: str) -> Tuple[float, float, float]:
    """Return (raw_floor, final_min_similarity, lexical_max_bonus) depending on query length."""
    qlen = len((query or "").strip().split())
    if qlen <= 2:
        # Short/acronym: lower raw floor, a bit lower min sim, larger lexical bonus
        return 0.30, 0.45, LEXICAL_MAX_BONUS_SHORT
    return RAW_COSINE_MIN_DEFAULT, MIN_SIMILARITY_DEFAULT, LEXICAL_MAX_BONUS_LONG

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
    if not _CE_AVAILABLE:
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
    """
    Build text used for lexical overlap and CE re-ranking.
    Includes keywords and id to help with acronyms.
    """
    parts: List[str] = []
    for k in (
        "id", "title", "name", "label", "node_type", "type", "feature", "epic",
        "summary", "description", "keywords"
    ):
        v = metadata.get(k)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
        elif isinstance(v, (list, tuple)) and v:
            parts.append(" ".join(str(x).strip() for x in v if str(x).strip()))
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

    # Decide lexical bonus based on query length
    _, _, lexical_bonus = _adaptive_thresholds(query)

    candidates: List[Dict[str, Any]] = []
    for i, _id in enumerate(ids):
        dist = float(dists[i])
        raw_cos = _to_similarity_from_distance(dist)
        meta = metas[i] if i < len(metas) else {}
        doc = docs[i] if i < len(docs) else None
        text = _build_candidate_text(meta, doc)
        sim = raw_cos + _lexical_overlap_score(query, text, max_bonus=lexical_bonus)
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

    # Debug log top N before rerank
    for i, c in enumerate(sorted(candidates, key=lambda x: x["similarity"], reverse=True)[:DEBUG_TOP_N]):
        snippet = (c.get("text") or "")[:160].replace("\n", " ")
        _logger.info("TopPre[%d] id=%s raw=%.3f sim=%.3f | %s", i, c["id"], c.get("raw_cosine", 0.0), c.get("similarity", 0.0), snippet)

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

    # Debug log top N after rerank
    for i, c in enumerate(reranked[:DEBUG_TOP_N]):
        _logger.info(
            "TopPost[%d] id=%s final_sim=%.3f raw=%.3f ce_norm=%s",
            i, c["id"], c.get("similarity", 0.0), c.get("raw_cosine", 0.0),
            f"{c.get('ce_norm', 0.0):.3f}" if "ce_norm" in c else "n/a"
        )
    return reranked

def find_most_similar_id(
    query: str,
    chroma_creds: Dict[str, Any],
    top_k: int = TOP_K,
    doc_type: Optional[str] = DOC_TYPE_FILTER,
) -> Optional[str]:
    q_raw = (query or "").strip()
    if not q_raw:
        _logger.info("Empty query; returning None")
        return None

    if ENABLE_GIBBERISH_GUARD and _is_gibberish(q_raw):
        _logger.info("Query flagged as gibberish/OOD; returning None | query=%r", q_raw)
        return None

    # Expand acronyms/keywords before embedding
    qx = _expand_query(q_raw)

    candidates = _retrieve_dense_candidates(qx, chroma_creds=chroma_creds, k=top_k, doc_type=doc_type)
    if not candidates:
        _logger.info("No candidates retrieved for query: %r", q_raw)
        return None

    raw_floor, min_sim, _ = _adaptive_thresholds(q_raw)

    # Allow reranking BEFORE raw cosine floor to save borderline acronyms
    candidates = _maybe_rerank_with_cross_encoder(qx, candidates)

    # Final selection on adaptive thresholds
    best = candidates[0]
    raw_cos = float(best.get("raw_cosine", 0.0))
    final_sim = float(best.get("similarity", 0.0))
    dist = float(best.get("distance", 0.0))
    ce_norm = best.get("ce_norm", None)

    if RERANK_ENABLE and _CE_AVAILABLE and ce_norm is not None:
        if float(ce_norm) < float(RERANK_MIN_NORM_SCORE):
            _logger.info(
                "Top candidate CE score below floor (ce=%.3f < %.3f) | id=%s | raw=%.3f | dist=%.3f | q=%r",
                float(ce_norm), float(RERANK_MIN_NORM_SCORE), best.get("id"), raw_cos, dist, q_raw
            )
            return None

    if raw_cos + EPS < raw_floor or final_sim < min_sim:
        _logger.info(
            "Top candidate below thresholds (raw=%.3f < %.3f OR final=%.3f < %.3f) | id=%s | q=%r",
            raw_cos, raw_floor, final_sim, min_sim, best.get("id"), q_raw
        )
        return None

    _logger.info(
        "Top candidate | id=%s | final_sim=%.3f | raw_cos=%.3f | dist=%.3f | ce_norm=%s | query=%r",
        best.get("id"), final_sim, raw_cos, dist,
        f"{float(ce_norm):.3f}" if ce_norm is not None else "n/a",
        q_raw,
    )

    return str(best.get("id")) if best.get("id") is not None else None

# ================================
# MAIN (CLI)
# ================================
if __name__ == "__main__":
    import sys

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