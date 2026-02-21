# -*- coding: utf-8 -*-
"""
ChromaDB UI Azure Remote Client (MPNet - NEW COLLECTION)
Creates a new collection and ingests the KG using MPNet (768-d) without touching the old one.

- Embedding: sentence-transformers/all-mpnet-base-v2
- New collection: "kg_nodes_mpnet" (versioned)
- Credentials (host/port/url) from Postgres (no env)
- Fresh collection creation (delete+create) is done ONLY for the *new* collection name
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Any, List

import chromadb
from sentence_transformers import SentenceTransformer


# ================================
# Config (edit if you want a different name/model)
# ================================
EMBEDDING_MODEL_NAME: str = "sentence-transformers/all-mpnet-base-v2"
TARGET_COLLECTION_NAME: str = "kg_nodes_mpnet"  # NEW collection name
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


def create_new_collection(client: chromadb.HttpClient, name: str):
    """
    Create a fresh *new* collection for MPNet. This will delete *that* new name if it already exists,
    but it does NOT touch your old collection (different name).
    """
    try:
        client.delete_collection(name=name)
        print(f"🗑️  Deleted existing collection (same name): {name}")
    except Exception:
        # OK if it didn't exist before
        pass

    collection = client.get_or_create_collection(
        name=name,
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": EMBEDDING_MODEL_NAME,
            "embedding_dim": 768,
        },
    )
    return collection


def load_chroma_store(chroma_creds: Dict[str, Any]):
    """
    Connect to remote ChromaDB on Azure and create the NEW versioned MPNet collection.
    Only the new collection name is created; the old name is not referenced here.
    """
    print(f"🔗 Connecting to ChromaDB at {chroma_creds['url']}...")

    client = chromadb.HttpClient(
        host=chroma_creds["host"],
        port=chroma_creds["port"],
    )

    # Force new, versioned collection name; this does not touch the old one
    new_name = TARGET_COLLECTION_NAME
    collection = create_new_collection(client, new_name)

    print("✓ Connected to remote ChromaDB on Azure")
    print(f"  Host: {chroma_creds['host']}:{chroma_creds['port']}")
    print(f"  NEW Collection (fresh): {new_name}")
    return collection


def insert_kg_into_chroma(kg: Dict[str, Any], collection, embedding_model: SentenceTransformer, batch_size: int = BATCH_SIZE):
    print("\n📤 Inserting KG nodes into NEW ChromaDB collection (MPNet 768-d)...")

    total_nodes = 0
    new_ids: List[str] = []
    new_documents: List[str] = []
    new_metadatas: List[Dict[str, Any]] = []
    new_embeddings: List[List[float]] = []

    for node in kg["nodes"]:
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
                collection.add(
                    ids=new_ids,
                    documents=new_documents,
                    metadatas=new_metadatas,
                    embeddings=new_embeddings,
                )
                total_nodes += len(new_ids)
                print(f"  ✓ Batch: {len(new_ids)} nodes inserted")
            except Exception as e:
                print(f"  ✗ Error inserting batch: {e}")
            new_ids, new_documents, new_metadatas, new_embeddings = [], [], [], []

    if new_ids:
        try:
            collection.add(
                ids=new_ids,
                documents=new_documents,
                metadatas=new_metadatas,
                embeddings=new_embeddings,
            )
            total_nodes += len(new_ids)
            print(f"  ✓ Final batch: {len(new_ids)} nodes inserted")
        except Exception as e:
            print(f"  ✗ Error inserting final batch: {e}")

    # Verify count
    try:
        count = collection.count()
    except Exception:
        count = len(collection.get(include=["ids"])["ids"])

    print(f"✅ Inserted: {total_nodes} | NEW Collection count now: {count}")
    return total_nodes, count


def process_kg_chroma_pipeline(chroma_creds: Dict[str, Any], KG: Dict[str, Any]):
    print("\n" + "=" * 60)
    print("🚀 Starting KG->ChromaDB pipeline (AZURE, NEW MPNet collection)")
    print("=" * 60)

    collection = load_chroma_store(chroma_creds)
    print(f"Collection object: {collection}")

    model = SentenceTransformer(EMBEDDING_MODEL_NAME)
    total_nodes, count = insert_kg_into_chroma(KG, collection, model)

    print("\n📊 Pipeline Summary:")
    print(f"  - Total nodes inserted: {total_nodes}")
    print(f"  - Total documents in NEW collection: {count}")
    return total_nodes, count


# ================================
# MAIN
# ================================
if __name__ == "__main__":
    from setup_credentials_postgres import get_postgres_connection, get_credentials

    print(f"Loading knowledge graph from {FILE_PATH}...")
    conn = get_postgres_connection()
    chroma_creds = get_credentials(conn, "chromadb")

    with open(FILE_PATH, "r", encoding="utf-8") as f:
        KG = json.load(f)

    total_nodes, all_nodes = process_kg_chroma_pipeline(chroma_creds, KG)
    print(f"\n✅ SUCCESS: Total nodes inserted: {total_nodes}, Total nodes in NEW collection: {all_nodes}")