import os
import json
import numpy as np
from sentence_transformers import SentenceTransformer

import chromadb
from chromadb.config import Settings
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "data" / "knowledge_graph_llm.json"
persist_directory = BASE_DIR / "chroma_store"

collection_name = "kg_nodes_llm"
embedding_model = SentenceTransformer("all-MiniLM-L6-v2")

def load_chroma_store(persist_directory=persist_directory):
    client = chromadb.PersistentClient(path=persist_directory)
    collection = client.get_or_create_collection(name=collection_name)
    return client, collection


def find_most_similar_node(query_text, collection, k=1):
    """
    Returns the most similar node(s) for a given query using ChromaDB.
    """

    query_embedding = embedding_model.encode(query_text, normalize_embeddings=True).tolist()

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=k,
        include=["documents", "metadatas", "distances", "embeddings"]
        # where={"node_type": "node"}  # filter only nodes
    )

    matches = []
    for i in range(len(results["ids"][0])):
        matches.append({
            "id": results["ids"][0][i],
            "score": results["distances"][0][i],
            "text": results["documents"][0][i],
            "metadata": results["metadatas"][0][i],
            "embeddings": results["embeddings"][0][i]
        })
        # print(matches[0]['embeddings']==np.array(query_embedding) )
    return matches[0] if k == 1 else matches

# -------------------------------
# MAIN
# -------------------------------

if __name__ == "__main__":

    client, collection = load_chroma_store(persist_directory)


    # query = "Which test cases cover login security?"
    # query = "Password reset succeeds even when an outdated OTP is entered"
    # query = "We're seeing a production issue in password reset — do we have any tests for that?"
    # query = "what are the defects related to OTP?"
    query = "How does the system works for no order founds?"
    # query  = "How does authentication work in this system?"

    result = find_most_similar_node(
        query_text=query,
        collection=collection
    )

    print(result)
   
