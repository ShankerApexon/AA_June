"""
ChromaDB Azure Remote Client
Connects to remote ChromaDB on Azure VM: 4.240.103.6:8000
"""

import json
from sentence_transformers import SentenceTransformer
import chromadb
from pathlib import Path

# ============================================================
# AZURE CHROMADB CONFIGURATION
# ============================================================
AZURE_HOST = "4.240.103.6"
AZURE_PORT = 8000
AZURE_URL = f"http://{AZURE_HOST}:{AZURE_PORT}"

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "data" / "knowledge_graph.json"

collection_name = "kg_nodes"
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

# ============================================================
# REMOTE CHROMADB CONNECTION
# ============================================================
def load_chroma_store_azure():
    """
    Connect to remote ChromaDB on Azure VM
    Returns: (client, collection)
    """
    print(f"🔗 Connecting to ChromaDB at {AZURE_URL}...")
    
    client = chromadb.HttpClient(
        host=AZURE_HOST,
        port=AZURE_PORT
    )
    
    collection = client.get_or_create_collection(
        name=collection_name,
        metadata={"hnsw:space": "cosine"}
    )
    
    print(f"✓ Connected to remote ChromaDB")
    print(f"  Host: {AZURE_HOST}")
    print(f"  Port: {AZURE_PORT}")
    print(f"  Collection: {collection_name}")
    
    return client, collection

# Legacy function name for compatibility
def load_chroma_store(use_remote=True):
    """Load ChromaDB store - uses remote by default"""
    if use_remote:
        return load_chroma_store_azure()
    else:
        # Fallback to local if needed
        persist_directory = BASE_DIR / "chroma_store"
        client = chromadb.PersistentClient(path=persist_directory)
        collection = client.get_or_create_collection(name=collection_name)
        return client, collection


def flatten_metadata(metadata: dict) -> dict:
    """Flatten metadata for ChromaDB compatibility"""
    flat = {}
    for k, v in metadata.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            flat[k] = v
        else:
            flat[k] = str(v)
    return flat


def insert_kg_into_chroma(kg, collection, embedding_model=embedding_model, batch_size=100):
    """
    Inserts KG nodes into remote ChromaDB.
    
    Args:
        kg: Knowledge graph dict with "nodes" key
        collection: ChromaDB collection
        embedding_model: Sentence transformer model
        batch_size: Batch size for insertion
    """
    print(f"\n📤 Inserting KG nodes into remote ChromaDB...")
    
    nodes_to_insert = []
    documents = []
    ids = []
    metadatas = []

    # Extract nodes from KG
    kg_nodes = kg.get("nodes", {})
    if isinstance(kg_nodes, dict):
        node_items = kg_nodes.items()
    else:
        node_items = [(node.get("id"), node) for node in kg_nodes]

    for node_id, node_data in node_items:
        try:
            # Extract node information
            if isinstance(node_data, dict):
                node_text = node_data.get("attributes", {}).get("name", str(node_id))
                node_type = node_data.get("type", "unknown")
                attrs = node_data.get("attributes", {})
            else:
                node_text = str(node_data)
                node_type = "node"
                attrs = {}

            documents.append(str(node_text))
            ids.append(str(node_id))
            
            # Prepare metadata
            metadata = {
                "node_type": str(node_type),
                "doc_type": "node"
            }
            metadata.update(flatten_metadata(attrs))
            metadatas.append(metadata)
            
            nodes_to_insert.append({
                "id": node_id,
                "text": node_text,
                "type": node_type
            })
        except Exception as e:
            print(f"⚠️  Error processing node {node_id}: {e}")
            continue

    # Insert in batches
    if documents:
        for i in range(0, len(documents), batch_size):
            batch_docs = documents[i:i + batch_size]
            batch_ids = ids[i:i + batch_size]
            batch_meta = metadatas[i:i + batch_size]
            
            try:
                collection.add(
                    documents=batch_docs,
                    ids=batch_ids,
                    metadatas=batch_meta
                )
                print(f"  ✓ Batch {i//batch_size + 1}: {len(batch_docs)} nodes inserted")
            except Exception as e:
                print(f"  ✗ Error inserting batch: {e}")

    print(f"✅ Total {len(nodes_to_insert)} KG nodes inserted into remote ChromaDB!")
    return len(nodes_to_insert), nodes_to_insert


def find_most_similar_node(query_text, collection, k=1):
    """
    Returns the most similar node(s) for a given query using remote ChromaDB.
    
    Args:
        query_text: Text to search for
        collection: ChromaDB collection
        k: Number of results to return
    
    Returns:
        Single match if k=1, list of matches otherwise
    """
    print(f"\n🔍 Searching for: '{query_text}'")
    
    query_embedding = embedding_model.encode(query_text, normalize_embeddings=True).tolist()

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=k
    )

    if not results["ids"] or not results["ids"][0]:
        print("   No results found")
        return None if k == 1 else []

    matches = []
    for i in range(len(results["ids"][0])):
        match = {
            "id": results["ids"][0][i],
            "score": results["distances"][0][i],
            "text": results["documents"][0][i],
            "metadata": results["metadatas"][0][i] if results["metadatas"] and results["metadatas"][0] else {}
        }
        matches.append(match)
        print(f"  {i+1}. [Score: {match['score']:.4f}] {match['text'][:80]}...")

    return matches[0] if k == 1 else matches


def retrieve_all_documents(collection):
    """
    Retrieves all documents from remote ChromaDB.
    """
    print("\n📥 Retrieving all documents from remote ChromaDB...")
    
    results = collection.get()
    documents = []

    for doc_id, doc_text, metadata in zip(results["ids"], results["documents"], results["metadatas"]):
        documents.append({
            "id": doc_id,
            "text": doc_text,
            "metadata": metadata
        })

    print(f"   Retrieved {len(documents)} documents")
    return documents


# ============================================================
# MAIN
# ============================================================

if __name__ == "__main__":
    print("=" * 70)
    print("CHROMADB AZURE REMOTE CLIENT - KNOWLEDGE GRAPH INGESTION")
    print("=" * 70)
    
    # Connect to remote ChromaDB
    client, collection = load_chroma_store_azure()
    
    # Load knowledge graph
    print(f"\n📖 Loading knowledge graph from: {file_path}")
    with open(file_path, "r", encoding="utf-8") as f:
        KG = json.load(f)
    print(f"   Loaded {len(KG.get('nodes', {}))} nodes")
    
    # Insert KG nodes
    total_nodes, all_nodes = insert_kg_into_chroma(KG, collection)
    
    # Test queries
    print("\n" + "=" * 70)
    print("TESTING QUERIES")
    print("=" * 70)
    
    test_queries = [
        "Login authentication",
        "Password reset",
        "Test cases"
    ]
    
    for query in test_queries:
        find_most_similar_node(query, collection, k=2)
    
    print("\n" + "=" * 70)
    print("✓ Operations complete")
    print("=" * 70)
    print(f"\n📊 Summary:")
    print(f"   Remote Host: {AZURE_HOST}:{AZURE_PORT}")
    print(f"   Collection: {collection_name}")
    print(f"   Total nodes: {total_nodes}")

