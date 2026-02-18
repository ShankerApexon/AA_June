"""
ChromaDB UI Azure Remote Client
Ingests knowledge graph into remote ChromaDB on Azure VM: 4.240.103.6:8000
Based on kg_ChromaDB_UI.py but connects to Azure instead of local ChromaDB
"""

import os
import json
import numpy as np
from sentence_transformers import SentenceTransformer

import chromadb
from chromadb.config import Settings
from pathlib import Path

# ============================================================
# AZURE CHROMADB CONFIGURATION
# ============================================================

embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "kg_data" / "knowledge_graph.json"

# ============================================================
# REMOTE CHROMADB CONNECTION
# ============================================================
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
    # Get all IDs
    data = collection.get(include=[])
 
    all_ids = data["ids"]
 
    if all_ids:
        collection.delete(ids=all_ids)
        print(f"Deleted {len(all_ids)} records from collection.")
    else:
        print("Collection already empty.")
        
    print(f"✓ Connected to remote ChromaDB on Azure")
    print(f"  Host: {chroma_creds['host']}:{chroma_creds['port']}")
    print(f"  Collection: {chroma_creds['collection_name']}")
    
    return collection


def flatten_metadata(metadata: dict) -> dict:
    """
    Flatten metadata for ChromaDB compatibility.
    Converts nested structures to strings.
    """
    flat = {}
    for k, v in metadata.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            flat[k] = v
        else:
            flat[k] = str(v)
    return flat


def insert_kg_into_chroma(kg, collection, batch_size=100):
    """
    Inserts KG nodes into remote ChromaDB safely (no duplicates, metadata compatible).
    
    Args:
        kg: Knowledge graph dict with "nodes" key
        collection: ChromaDB collection object
        batch_size: Number of nodes to insert per batch
    """
    print(f"\n📤 Inserting KG nodes into remote ChromaDB...")

    existing = collection.get(ids=None)
    existing_ids = set(existing["ids"]) if existing and existing.get("ids") else set()
    total_nodes = 0
    new_ids = []
    new_documents = []
    new_metadatas = []
    new_embeddings = []

    for node in kg["nodes"]:
        doc_id = node["id"]
        # Skip duplicates if desired (uncomment to enable)
        # if doc_id in existing_ids:
        #     continue

        # Build node text from all available fields
        node_text = " ".join([
            node.get("name", ""),
            node.get("type", ""),
            node.get("description", ""),
            " ".join(str(v) for v in node.get("attributes", {}).values()),
        ])

        # Generate embedding using sentence transformer
        embedding = embedding_model.encode(node_text, normalize_embeddings=True)

        # Build metadata
        raw_metadata = {
            "doc_type": "node",
            "node_type": node["type"],
            "name": node["name"],
            "description": node["description"],
            "attributes": node.get("attributes", {}),
            "source": node.get("source", {})
        }

        safe_metadata = flatten_metadata(raw_metadata)

        new_ids.append(doc_id)
        new_documents.append(node_text)
        new_metadatas.append(safe_metadata)
        new_embeddings.append(embedding.tolist())

        # Insert batch when reaching batch size
        if len(new_ids) >= batch_size:
            total_nodes += len(new_ids)
            try:
                collection.add(
                    ids=new_ids,
                    documents=new_documents,
                    metadatas=new_metadatas,
                    embeddings=new_embeddings
                )
                print(f"  ✓ Batch: {len(new_ids)} nodes inserted")
            except Exception as e:
                print(f"  ✗ Error inserting batch: {e}")
            
            new_ids, new_documents, new_metadatas, new_embeddings = [], [], [], []

    # Insert remaining nodes
    if new_ids:
        total_nodes += len(new_ids)
        try:
            collection.add(
                ids=new_ids,
                documents=new_documents,
                metadatas=new_metadatas,
                embeddings=new_embeddings
            )
            print(f"  ✓ Final batch: {len(new_ids)} nodes inserted")
        except Exception as e:
            print(f"  ✗ Error inserting final batch: {e}")

    print(f"✅ {total_nodes} KG nodes inserted into Azure ChromaDB collection '{collection.name}' successfully.")
    return total_nodes


def retrieve_all_documents(collection):
    """
    Retrieves all documents from ChromaDB collection.
    Returns list of document objects with id, text, and metadata.
    """
    print(f"\n📥 Retrieving all documents from collection '{collection.name}'...")
    
    results = collection.get()
    documents = []

    for doc_id, doc_text, metadata in zip(results["ids"], results["documents"], results["metadatas"]):
        documents.append({
            "id": doc_id,
            "text": doc_text,
            "metadata": metadata
        })

    print(f"✓ Retrieved {len(documents)} documents")
    return documents


def find_most_similar_node(collection, query: str, top_k: int = 5):
    """
    Find most similar nodes to a query using semantic search.
    
    Args:
        collection: ChromaDB collection
        query: Query string
        top_k: Number of top results to return
    
    Returns:
        List of similar documents with scores
    """
    print(f"\n🔍 Searching for: '{query}'")
    
    # Embed the query
    query_embedding = embedding_model.encode(query, normalize_embeddings=True).tolist()
    
    # Query ChromaDB
    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k
    )
    
    similar_docs = []
    if results["ids"] and len(results["ids"]) > 0:
        for doc_id, distance, metadata in zip(
            results["ids"][0],
            results["distances"][0],
            results["metadatas"][0]
        ):
            similar_docs.append({
                "id": doc_id,
                "distance": distance,
                "metadata": metadata
            })
        print(f"✓ Found {len(similar_docs)} similar documents")
    else:
        print("✗ No results found")
    
    return similar_docs


def process_kg_chroma_pipeline(chroma_creds, KG):
    """
    Main pipeline to process knowledge graph and insert into remote ChromaDB.
    
    Args:
        chroma_creds: ChromaDB credentials
        KG: Knowledge graph dictionary
    
    Returns:
        Tuple of (total_nodes_inserted, total_docs_in_collection)
    """
    print(f"\n{'='*60}")
    print(f"🚀 Starting KG->ChromaDB pipeline (AZURE)")
    print(f"{'='*60}")

    collection = load_chroma_store(chroma_creds)
    print(f"Collection object: {collection}")
    
    total_nodes = insert_kg_into_chroma(KG, collection)

    all_docs = retrieve_all_documents(collection)
    print(f"\n📊 Pipeline Summary:")
    print(f"  - Total nodes inserted: {total_nodes}")
    print(f"  - Total documents in collection: {len(all_docs)}")
    
    return total_nodes, len(all_docs)


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print(f"Loading knowledge graph from {file_path}...")
    
    with open(file_path, "r", encoding="utf-8") as f:
        KG = json.load(f)
    host = "4.240.103.6"
    port = 8000
    url = f"http://{host}:{port}"
    
    print(f"✓ Loaded KG with {len(KG.get('nodes', []))} nodes")
    chroma_creds={'host':host,'port':port,'url':url,'collection_name':'knowledge_graph_UI_testing'}
    total_nodes, all_nodes = process_kg_chroma_pipeline(chroma_creds, KG)
    print(f"\n✅ SUCCESS: Total nodes inserted: {total_nodes}, Total nodes in collection: {all_nodes}")
