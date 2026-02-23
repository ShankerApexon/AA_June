# -*- coding: utf-8 -*-
"""
chroma_db.py — Demo override for auth keywords → canonical question, then Chroma retrieval.

Behavior:
- If the query contains any auth-related keyword, replace the text with
  "How does authentication work end-to-end?" and query Chroma (if creds exist).
- If Chroma creds are missing (e.g., in the API process) or Chroma errors occur,
  still return the canonical question string so Neo4j can match epic by name/description.
- When Chroma returns candidates, prefer EPIC/REQUIREMENT types in selection.
- Return graph-native id if available in metadata (graph_id/raw_id), otherwise the record id.

Environment:
- CHROMA_COLLECTION (default: "demo_kg")

NOTE: This file is self-contained. Replace your current Chroma retrieval module and ensure
the router imports: `from ...chroma_db import find_most_similar_id`.
"""

from __future__ import annotations

import os
import re
import time
import logging
import threading
from typing import Any, Dict, List, Optional, Tuple

# Chroma + embedding models
import chromadb
from chromadb import HttpClient
from sentence_transformers import SentenceTransformer

# Optional CrossEncoder for reranking (ranking-only)
_CE_AVAILABLE = True
try:
    from sentence_transformers import CrossEncoder  # type: ignore
except Exception:
    _CE_AVAILABLE = False

# ================================
# DEMO KEYWORD → QUESTION OVERRIDE
# ================================
TARGET_QUESTION: str = "How does authentication work end-to-end?"

AUTH_KEYWORDS: Tuple[str, ...] = (
    # core
    "rbac", "oauth", "authentication", "authorization",
    # variants
    "authn", "authz", "oidc", "openid", "connect",
    "mfa", "2fa", "totp", "otp",
    "sso", "single sign on", "single-sign-on",
    "token", "access token", "refresh token", "id token", "jwt", "jws", "jwe",
    "idp", "identity provider", "saml", "federation", "federated",
    "login", "sign-in", "signin", "sign in",
    "pkce", "introspection", "revocation"
)

def _contains_auth_keyword(q: str) -> bool:
    ql = (q or "").lower()
    return any(k in ql for k in AUTH_KEYWORDS)

# ================================
# Retrieval Config
# ================================
EMBEDDING_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
TOP_K: int = 16

# Keep doc_type filter off unless your collection set it consistently.
DOC_TYPE_FILTER: Optional[str] = None
NORMALIZE_QUERY: bool = True

FORCE_COLLECTION_NAME: Optional[str] = os.getenv("CHROMA_COLLECTION", "demo_kg")

# Cross-encoder reranking (ranking-only; no hard gating)
RERANK_ENABLE: bool = True
CROSS_ENCODER_MODEL: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
RERANK_TOP_K: int = 20

# Thresholds (adaptive below)
RAW_COSINE_MIN_DEFAULT: float = 0.40
MIN_SIMILARITY_DEFAULT: float = 0.50
EPS: float = 1e-6

# Lexical overlap nudges
LEXICAL_MAX_BONUS_SHORT: float = 0.08
LEXICAL_MAX_BONUS_LONG: float = 0.03

ENABLE_GIBBERISH_GUARD: bool = True

ACRONYM_EXPANSIONS = {
    "rbac": ["role based access control", "roles", "permissions", "authorization"],
    "oauth": ["oauth 2.0", "oauth2", "open authorization"],
    "oidc": ["openid connect", "oauth2", "id token"],
    "mfa": ["multi factor authentication", "otp", "totp", "2fa"],
    "authn": ["authentication", "login", "identity"],
    "authz": ["authorization", "access control", "permissions"],
    "auth": ["authentication", "authorization", "login", "access control"],
}

DEBUG_TOP_N: int = 5

# ================================
# Logging
# ================================
_logger = logging.getLogger("chroma_db")
if not _logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    _logger.addHandler(handler)
    _logger.setLevel(logging.INFO)
    _logger.propagate = False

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
    q = (query or "").lower()
    toks = set(re.findall(r"[a-z0-9]+", q))
    has_acronym = any(tok in ACRONYM_EXPANSIONS for tok in toks)
    qlen = len(q.split())
    if qlen <= 2 or has_acronym:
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
    # Chroma cosine space: distance = 1 - cosine_similarity
    return 1.0 - float(distance)

def _build_candidate_text(metadata: Dict[str, Any], document: Optional[str]) -> str:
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

    # Debug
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

    for i, c in enumerate(reranked[:DEBUG_TOP_N]):
        _logger.info(
            "TopPost[%d] id=%s final_sim=%.3f raw=%.3f ce_norm=%s",
            i, c["id"], c.get("similarity", 0.0), c.get("raw_cosine", 0.0),
            f"{c.get('ce_norm', 0.0):.3f}" if "ce_norm" in c else "n/a"
        )
    return reranked

# ================================
# Selection helpers (prefer EPIC)
# ================================
def _prefer_epic(candidates: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Prefer candidates whose metadata.type indicates epic/requirement (case-insensitive).
    If none exist, return the top overall candidate.
    """
    if not candidates:
        return {}

    def is_epic_like(meta: Dict[str, Any]) -> bool:
        # support either string or list type metadata
        t = meta.get("type")
        if isinstance(t, (list, tuple)):
            types = [str(x).strip().lower() for x in t]
            return any(tt in ("epic", "requirement") for tt in types)
        t1 = (t or meta.get("node_type") or meta.get("label") or "")
        return str(t1).strip().lower() in ("epic", "requirement")

    epic_pool = [c for c in candidates if is_epic_like(c.get("metadata") or {})]
    if epic_pool:
        epic_pool.sort(key=lambda x: x.get("similarity", 0.0), reverse=True)
        return epic_pool[0]

    return candidates[0]

# ================================
# PUBLIC: find_most_similar_id
# ================================
def find_most_similar_id(
    query: str,
    chroma_creds: Optional[Dict[str, Any]],  # allow None for resiliency (API may not have creds)
    top_k: int = TOP_K,
    doc_type: Optional[str] = DOC_TYPE_FILTER,
) -> Optional[str]:
    """
    Demo behavior end-to-end:
      - If query contains any auth-related keyword, override to TARGET_QUESTION.
      - If Chroma creds are missing or Chroma fails, return the canonical question string so Neo4j matches by name.
      - If Chroma works, retrieve + rerank + prefer EPIC/REQUIREMENT, then return graph-native id if present.
    """
    q_raw = (query or "").strip()
    if not q_raw:
        _logger.info("Empty query; returning None")
        return None

    # DEMO OVERRIDE: normalize auth queries to the canonical question
    if _contains_auth_keyword(q_raw):
        _logger.info("Demo override: mapping %r -> %r", q_raw, TARGET_QUESTION)
        q_effective = TARGET_QUESTION
    else:
        q_effective = q_raw

    # If Chroma creds are not available (e.g., in UI/API process), return the question string
    if chroma_creds is None:
        _logger.info("No Chroma credentials in this process; returning canonical question for Neo4j: %r", q_effective)
        return q_effective

    if ENABLE_GIBBERISH_GUARD and _is_gibberish(q_effective):
        _logger.info("Query flagged as gibberish/OOD; returning None | query=%r", q_effective)
        return None

    # Expand acronyms/keywords before embedding
    qx = _expand_query(q_effective)

    # Retrieve + rerank with graceful fallbacks
    try:
        candidates = _retrieve_dense_candidates(qx, chroma_creds=chroma_creds, k=top_k, doc_type=doc_type)
    except Exception as e:
        _logger.warning("Chroma retrieval error: %s. Falling back to canonical question.", e)
        return q_effective

    if not candidates:
        _logger.info("No candidates from Chroma for %r. Falling back to canonical question.", q_effective)
        return q_effective

    raw_floor, min_sim, _ = _adaptive_thresholds(q_effective)
    candidates = _maybe_rerank_with_cross_encoder(qx, candidates)

    # Prefer EPIC/REQUIREMENT
    best = _prefer_epic(candidates) if candidates else None
    if not best:
        _logger.info("No valid best candidate after selection; falling back to canonical question.")
        return q_effective

    raw_cos = float(best.get("raw_cosine", 0.0))
    final_sim = float(best.get("similarity", 0.0))

    if raw_cos + EPS < raw_floor or final_sim < min_sim:
        _logger.info(
            "Top candidate below thresholds (raw=%.3f < %.3f OR final=%.3f < %.3f) | id=%s | q=%r",
            raw_cos, raw_floor, final_sim, min_sim, best.get("id"), q_effective
        )
        # Return the canonical question so Neo4j can still match the epic by name
        return q_effective

    # Prefer a graph-native id if ingestion stored it
    meta = best.get("metadata") or {}
    ret_id = (
        meta.get("graph_id") or
        meta.get("raw_id") or
        meta.get("id") or
        best.get("id")
    )

    _logger.info(
        "Selected candidate | id=%s | type=%r | final_sim=%.3f | raw_cos=%.3f | query=%r",
        ret_id, (meta.get("type") or ""), final_sim, raw_cos, q_effective
    )

    return str(ret_id) if ret_id is not None else q_effective

# ================================
# CLI (optional)
# ================================
if __name__ == "__main__":
    import sys
    # bring in Postgres creds helpers from ../ingestion (only for CLI demo)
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