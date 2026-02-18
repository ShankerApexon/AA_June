
from __future__ import annotations

from typing import List, Optional, Union
from pathlib import Path
import threading

import chromadb
from chromadb.config import Settings
from sentence_transformers import SentenceTransformer


# -------------------------------
# Config
# -------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent  # adjust if needed
PERSIST_DIR = BASE_DIR / "chroma_store"
COLLECTION_NAME = "kg_nodes"

# Internal singletons (lazy init)
__embedding_model_lock = threading.Lock()
__collection_lock = threading.Lock()
__embedding_model: Optional[SentenceTransformer] = None
__collection = None


def _get_embedding_model() -> SentenceTransformer:
    global __embedding_model
    if __embedding_model is None:
        with __embedding_model_lock:
            if __embedding_model is None:
                # Loads HF model (first time may take a moment)
                __embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
    return __embedding_model


def load_chroma_store(chroma_creds):
    """
    Connect to remote ChromaDB on Azure VM.
    Returns collection object.
    """
    print(f"🔗 Connecting to ChromaDB at {chroma_creds['url']}...")
   
    client = chromadb.HttpClient(
        host=chroma_creds['host'],
        port=chroma_creds['port']
    )
   
    collection = client.get_or_create_collection(
        name=chroma_creds['collection_name'],
        metadata={"hnsw:space": "cosine"}
    )
   
    print(f"✓ Connected to remote ChromaDB on Azure")
    print(f"  Host: {chroma_creds['host']}:{chroma_creds['port']}")
    print(f"  Collection: {chroma_creds['collection_name']}")
   
    return collection


def find_most_similar_id(query: str,chroma_creds, k: int = 1,) -> Union[str, List[str], None]:
    """
    Return ONLY the id(s) of the most similar KG node(s) from local persistent ChromaDB.

    Args:
        query: natural language text
        k: number of ids to return (1 returns a single string or None)

    Returns:
        - if k == 1: str (best id) or None if no match
        - if k > 1: List[str] (possibly empty)
    """
    query = (query or "").strip()
    if not query:
        return None if k == 1 else []

    model = _get_embedding_model()
    collection = load_chroma_store(chroma_creds)

    query_embedding = model.encode(query, normalize_embeddings=True).tolist()

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=k,
        where={"doc_type": "node"},     # filter to only node docs
        include=["metadatas"],          # ids are always returned; no need for docs
    )

    if not results or not results.get("ids") or not results["ids"][0]:
        return None if k == 1 else []

    ids = results["ids"][0]
    return ids[0] if k == 1 else ids


# -------------------------------
# Optional: quick test
# -------------------------------
if __name__ == "__main__":

    import sys
    import os 
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'ingestion')))
    from setup_credentials_postgres import get_postgres_connection,get_credentials
    conn = get_postgres_connection()
    chroma_creds = get_credentials(conn, "chromadb")
    
    
    q = "How does authentication work in this system?"
    best = find_most_similar_id(q,chroma_creds, k=1)
    print("Best ID:", best)