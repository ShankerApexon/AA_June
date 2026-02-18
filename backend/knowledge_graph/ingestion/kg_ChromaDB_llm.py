import os
import json
import numpy as np
from sentence_transformers import SentenceTransformer

import chromadb
from chromadb.config import Settings
from pathlib import Path

collection_name = "kg_nodes_llm"
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "data" / "knowledge_graph_llm.json"
persist_directory = BASE_DIR / "chroma_store"

def load_chroma_store(persist_directory=persist_directory):
    client = chromadb.PersistentClient(path=persist_directory)
    collection = client.get_or_create_collection(name=collection_name)
    return client, collection

def clean_metadata(metadata: dict) -> dict:
    """
    Make metadata fully compatible with ChromaDB.
    Allowed types: str, int, float, bool
    Remove None values.
    Convert lists/dicts to JSON string.
    """
    import json

    cleaned = {}

    for key, value in metadata.items():

        # ❌ Skip None completely
        if value is None:
            continue

        # ✅ Primitive types allowed
        if isinstance(value, (str, int, float, bool)):
            cleaned[key] = value

        # ✅ Convert list/dict → JSON string
        elif isinstance(value, (list, dict)):
            cleaned[key] = json.dumps(value)

        # ✅ Everything else → string
        else:
            cleaned[key] = str(value)

    return cleaned

def flatten_metadata(metadata: dict) -> dict:
    flat = {}
    for k, v in metadata.items():
        if isinstance(v, (str, int, float, bool)) or v is None:
            flat[k] = v
        else:
            flat[k] = str(v)
    return flat

def insert_kg_into_chroma(kg, embedding_model, collection, batch_size=100):
    documents = []
    metadatas = []
    ids = []

    for node in kg["nodes"]:
        node_id = node["id"]
        node_type = node.get("type", "UNKNOWN")

        # Build document text
        text_parts = []
        for k, v in node.items():
            if k not in ["id", "type"]:
                text_parts.append(f"{v}")

        document_text = "\n".join(text_parts)
        print('document_text: ', document_text)
        metadata = {
            "node_id": node_id,
            "node_type": node_type,
        }

        metadata = clean_metadata(metadata)

        documents.append(document_text)
        metadatas.append(metadata)
        ids.append(node_id)

    # Batch insert
    for i in range(0, len(documents), batch_size):
        batch_docs = documents[i:i+batch_size]
        batch_meta = metadatas[i:i+batch_size]
        batch_ids = ids[i:i+batch_size]

        embeddings = embedding_model.encode(batch_docs).tolist()


        collection.add(
            documents=batch_docs,
            metadatas=batch_meta,
            ids=batch_ids,
            embeddings=embeddings
        )

    print(f"✅ Inserted {len(documents)} nodes into Chroma safely.")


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



# -------------------------------
# MAIN
# -------------------------------

if __name__ == "__main__":

    with open(file_path, "r", encoding="utf-8") as f:
        KG = json.load(f)
    # with open("test_steps_for_astra.json", "r", encoding="utf-8") as f:
    #     KG_steps = json.load(f)

    client, collection = load_chroma_store(persist_directory)

    insert_kg_into_chroma(KG, embedding_model, collection)

    all_docs = retrieve_all_documents(collection)
    print(f"Total docs: {len(all_docs)}")
    for doc in all_docs:
        doc_id = doc.get("id")
        metadata = doc.get("metadata", {})
        node_type = metadata.get("node_type", "UNKNOWN")

        print(f"ID: {doc_id} | Type: {node_type}")
