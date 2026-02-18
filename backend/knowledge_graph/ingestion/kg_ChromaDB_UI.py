import os
import json
import numpy as np
from sentence_transformers import SentenceTransformer

import chromadb
from chromadb.config import Settings
from pathlib import Path

# collection_name = "kg_nodes"
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

BASE_DIR = Path(__file__).resolve().parent.parent
# file_path = BASE_DIR / "data" / "knowledge_graph.json"
persist_directory = BASE_DIR / "chroma_store"

def load_chroma_store(collection_name):
    client = chromadb.PersistentClient(path=persist_directory)
    collection = client.get_or_create_collection(name=collection_name)
    # client.delete_collection(name=collection_name)
    return collection


def flatten_metadata(metadata: dict) -> dict:
    flat = {}
    for k, v in metadata.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            flat[k] = v
        else:
            flat[k] = str(v)
    return flat


def insert_kg_into_chroma(kg, collection, batch_size=100):
    """
    Inserts KG nodes into ChromaDB safely (no duplicates, metadata compatible).
    """

    existing = collection.get(ids=None)
    existing_ids = set(existing["ids"]) if existing and existing.get("ids") else set()
    total_nodes = 0
    new_ids = []
    new_documents = []
    new_metadatas = []
    new_embeddings = []

    for node in kg["nodes"]:
        doc_id = node["id"]
        # if doc_id in existing_ids:
        #     continue

        node_text = " ".join([
            node.get("name", ""),
            node.get("type", ""),
            node.get("description", ""),
            " ".join(str(v) for v in node.get("attributes", {}).values()),
        ])

        embedding = embedding_model.encode(node_text, normalize_embeddings=True)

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

        if len(new_ids) >= batch_size:
            total_nodes += len(new_ids)
            collection.add(
                ids=new_ids,
                documents=new_documents,
                metadatas=new_metadatas,
                embeddings=new_embeddings
            )
            new_ids, new_documents, new_metadatas, new_embeddings = [], [], [], []

    if new_ids:
        total_nodes += len(new_ids)
        collection.add(
            ids=new_ids,
            documents=new_documents,
            metadatas=new_metadatas,
            embeddings=new_embeddings
        )

    print(f"✅ {total_nodes} KG nodes inserted into ChromaDB colection name {collection} successfully.")
    return total_nodes

def retrieve_all_documents(collection):
    """
    Retrieves all documents from ChromaDB.
    """
    results = collection.get()
    documents = []

    for doc_id, doc_text, metadata in zip(results["ids"], results["documents"], results["metadatas"]):
        documents.append({
            "id": doc_id,
            "text": doc_text,
            "metadata": metadata
        })

    return documents


def process_kg_chroma_pipeline(collection_name,KG):

    collection = load_chroma_store(collection_name)
    print(collection)
    total_nodes = insert_kg_into_chroma(KG, collection)

    all_docs = retrieve_all_documents(collection)
    print(f"Total nodes: {len(all_docs)}")
    return total_nodes,len(all_docs)

# -------------------------------
# MAIN
# -------------------------------

if __name__ == "__main__":
    file_path = BASE_DIR / "data" / "knowledge_graph.json"
    with open(file_path, "r", encoding="utf-8") as f:
        KG = json.load(f)
    total_nodes,all_nodes = process_kg_chroma_pipeline('kg_nodes_jira', KG)
    print(f"Total nodes inserted: {total_nodes}, Total nodes in collection: {all_nodes}")
    # with open(file_path, "r", encoding="utf-8") as f:
    #     KG = json.load(f)
    # with open("test_steps_for_astra.json", "r", encoding="utf-8") as f:
    #     KG_steps = json.load(f)
