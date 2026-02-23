# -*- coding: utf-8 -*-
"""
ChromaDB ingestion (idempotent, no delete)
- Embedding: sentence-transformers/all-mpnet-base-v2
- Collection name: "kg_nodes_mpnet"
- Idempotent writes: upsert if available; else update existing + add new
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Any, List, Optional

import chromadb
from sentence_transformers import SentenceTransformer

# ================================
# Config
# ================================
EMBEDDING_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
TARGET_COLLECTION_NAME: str = "demo_kg"
BATCH_SIZE: int = 100
NORMALIZE: bool = True

# Paths
BASE_DIR = Path(__file__).resolve().parent.parent
FILE_PATH = BASE_DIR / "kg_data" / "knowledge_graph.json"


# ================================
# Helpers
# ================================
def flatten_metadata(metadata: Dict[str, Any]) -> Dict[str, Any]:
    flat: Dict[str, Any] = {}
    for k, v in metadata.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            flat[k] = v
        else:
            flat[k] = str(v)
    return flat


def load_chroma_store(chroma_creds: Dict[str, Any]):
    """
    Connect to ChromaDB and get/create the collection by NAME (no delete).
    """
    print(f"🔗 Connecting to ChromaDB at {chroma_creds['host']}:{chroma_creds['port']} ...")
    client = chromadb.HttpClient(
        host=chroma_creds["host"],
        port=chroma_creds["port"],
    )

    collection = client.get_or_create_collection(
        name=TARGET_COLLECTION_NAME,
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": EMBEDDING_MODEL_NAME,
            "embedding_dim": 768,
        },
    )
    print("✓ Connected to remote ChromaDB")
    print(f"  Collection (idempotent): {TARGET_COLLECTION_NAME}")
    return collection


def _safe_get_ids(collection, ids: List[str]) -> List[str]:
    """
    Returns the list of ids that currently EXIST in the collection.
    """
    if not ids:
        return []
    got = collection.get(ids=ids)
    # API returns {"ids":[...], "metadatas":[...], "documents":[...], ...}
    # Some versions return list, others list-of-lists. Normalize:
    raw_ids = got.get("ids") or []
    if raw_ids and isinstance(raw_ids[0], list):
        flat = []
        for sub in raw_ids:
            flat.extend(sub or [])
        return flat
    return raw_ids


def _upsert_batch(collection, ids, documents, metadatas, embeddings):
    """
    Use collection.upsert if available. If not, do update+add.
    """
    upsert = getattr(collection, "upsert", None)
    if callable(upsert):
        collection.upsert(
            ids=ids,
            documents=documents,
            metadatas=metadatas,
            embeddings=embeddings,
        )
        return len(ids), 0, len(ids)  # added=?, updated=?, total affected=ids
    else:
        # Fallback: split into existing vs new
        existing_ids = set(_safe_get_ids(collection, ids))
        new_ids, new_docs, new_metas, new_embs = [], [], [], []
        upd_ids, upd_docs, upd_metas, upd_embs = [], [], [], []

        for i, iid in enumerate(ids):
            if iid in existing_ids:
                upd_ids.append(iid)
                upd_docs.append(documents[i])
                upd_metas.append(metadatas[i])
                upd_embs.append(embeddings[i])
            else:
                new_ids.append(iid)
                new_docs.append(documents[i])
                new_metas.append(metadatas[i])
                new_embs.append(embeddings[i])

        added_count = 0
        updated_count = 0
        if new_ids:
            collection.add(
                ids=new_ids,
                documents=new_docs,
                metadatas=new_metas,
                embeddings=new_embs,
            )
            added_count = len(new_ids)
        if upd_ids:
            # Many Chroma clients provide update()
            collection.update(
                ids=upd_ids,
                documents=upd_docs,
                metadatas=upd_metas,
                embeddings=upd_embs,
            )
            updated_count = len(upd_ids)
        return added_count, updated_count, added_count + updated_count


def insert_kg_into_chroma(kg: Dict[str, Any], collection, embedding_model: SentenceTransformer, batch_size: int = BATCH_SIZE):
    print("\n📤 Upserting KG nodes into ChromaDB collection (MPNet 768-d, idempotent)...")

    total_nodes = 0
    total_added = 0
    total_updated = 0

    new_ids: List[str] = []
    new_documents: List[str] = []
    new_metadatas: List[Dict[str, Any]] = []
    new_embeddings: List[List[float]] = []

    for node in kg.get("nodes", []):
        doc_id = node["id"]
        print(doc_id)

        node_text = " ".join([
            node.get("name", ""),
            node.get("type", ""),
            node.get("description", ""),
            " ".join(str(v) for v in node.get("attributes", {}).values()),
        ])

        emb = embedding_model.encode(node_text, normalize_embeddings=NORMALIZE)
        raw_metadata = {
            "doc_type": "node",
            "node_type": node.get("type", ""),
            "name": node.get("name", ""),
            "description": node.get("description", ""),
            "attributes": node.get("attributes", {}),
            "source": node.get("source", {}),
        }
        safe_metadata = flatten_metadata(raw_metadata)

        new_ids.append(doc_id)
        new_documents.append(node_text)
        new_metadatas.append(safe_metadata)
        new_embeddings.append(emb.tolist())

        if len(new_ids) >= batch_size:
            try:
                added, updated, affected = _upsert_batch(collection, new_ids, new_documents, new_metadatas, new_embeddings)
                total_nodes += affected
                total_added += added
                total_updated += updated
                print(f"  ✓ Batch affected: {affected} (added={added}, updated={updated})")
            except Exception as e:
                print(f"  ✗ Error upserting batch: {e}")
            new_ids, new_documents, new_metadatas, new_embeddings = [], [], [], []

    if new_ids:
        try:
            added, updated, affected = _upsert_batch(collection, new_ids, new_documents, new_metadatas, new_embeddings)
            total_nodes += affected
            total_added += added
            total_updated += updated
            print(f"  ✓ Final batch affected: {affected} (added={added}, updated={updated})")
        except Exception as e:
            print(f"  ✗ Error upserting final batch: {e}")

    # Verify count
    try:
        count = collection.count()
    except Exception:
        count = len(collection.get(include=["ids"])["ids"])

    print(f"✅ Upsert complete | affected: {total_nodes} | added: {total_added} | updated: {total_updated} | collection count: {count}")
    return total_nodes, count


def process_kg_chroma_pipeline(chroma_creds: Dict[str, Any], KG: Dict[str, Any]):
    print("\n" + "=" * 60)
    print("🚀 Starting KG->ChromaDB pipeline (AZURE, MPNet collection, idempotent)")
    print("=" * 60)

    collection = load_chroma_store(chroma_creds)
    print(f"Collection object: {collection}")

    model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    total_nodes, count = insert_kg_into_chroma(KG, collection, model)

    print("\n📊 Pipeline Summary:")
    print(f"  - Nodes affected: {total_nodes}")
    print(f"  - Total documents in collection: {count}")
    return total_nodes, count


# ================================
# MAIN
# ================================
if __name__ == "__main__":
    import os, sys, json
    from pathlib import Path

    # 👇 Correct path to ingestion (not retrieval)
    THIS_DIR = Path(__file__).resolve().parent
    INGESTION_DIR = THIS_DIR.parent / "ingestion"
    sys.path.insert(0, str(INGESTION_DIR))

    from setup_credentials_postgres import get_postgres_connection, get_credentials

    # Load Chroma creds
    conn = get_postgres_connection()
    chroma_creds = get_credentials(conn, "chromadb")

    # Load KG file
    BASE_DIR = THIS_DIR.parent
    FILE_PATH = BASE_DIR / "kg_data" / "knowledge_graph.json"
    with open(FILE_PATH, "r", encoding="utf-8") as f:
        KG = json.load(f)

    process_kg_chroma_pipeline(chroma_creds, KG)