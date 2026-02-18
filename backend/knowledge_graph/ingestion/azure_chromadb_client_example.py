"""
Remote ChromaDB Client - Complete Usage Example
Connected to Azure VM: 4.240.103.6:8000
"""

import chromadb
from chromadb.config import Settings

print("=" * 60)
print("CHROMADB REMOTE CLIENT - AZURE VM")
print("=" * 60)

# ============================================================
# 1. CONNECT TO REMOTE CHROMADB
# ============================================================
print("\n1. Connecting to remote ChromaDB...")

client = chromadb.HttpClient(
    host="4.240.103.6",
    port=8000
)

print("✓ Connected to ChromaDB")
print(f"  Host: 4.240.103.6")
print(f"  Port: 8000")

# ============================================================
# 2. LIST EXISTING COLLECTIONS
# ============================================================
print("\n2. Listing collections...")
collections = client.list_collections()
print(f"✓ Found {len(collections)} collections:")
for collection in collections:
    print(f"  - {collection.name}")

# ============================================================
# 3. CREATE A TEST COLLECTION
# ============================================================
print("\n3. Creating a test collection...")
collection_name = "test_kg_nodes"

# Delete if exists
try:
    client.delete_collection(name=collection_name)
    print(f"  Deleted existing collection: {collection_name}")
except:
    pass

# Create new collection
collection = client.create_collection(
    name=collection_name,
    metadata={"hnsw:space": "cosine"}
)
print(f"✓ Created collection: {collection_name}")

# ============================================================
# 4. ADD SAMPLE DATA
# ============================================================
print("\n4. Adding sample data to collection...")

documents = [
    "User story: Login feature",
    "Test case: Verify login with valid credentials",
    "Bug: Password field accepts special characters",
    "Feature: Two-factor authentication",
    "Test: Mobile app responsiveness",
]

metadatas = [
    {"type": "user_story", "priority": "high"},
    {"type": "test_case", "priority": "high"},
    {"type": "bug", "priority": "medium"},
    {"type": "feature", "priority": "high"},
    {"type": "test", "priority": "medium"},
]

ids = [f"doc_{i}" for i in range(len(documents))]

collection.add(
    documents=documents,
    metadatas=metadatas,
    ids=ids
)

print(f"✓ Added {len(documents)} documents to collection")
for i, doc in enumerate(documents):
    print(f"  - {ids[i]}: {doc}")

# ============================================================
# 5. QUERY THE COLLECTION
# ============================================================
print("\n5. Querying collection...")

query_text = "authentication and login"
results = collection.query(
    query_texts=[query_text],
    n_results=3
)

print(f"✓ Query: '{query_text}'")
print(f"✓ Top 3 results:")
for i, (id_, doc, distance) in enumerate(zip(
    results['ids'][0],
    results['documents'][0],
    results['distances'][0]
), 1):
    print(f"  {i}. {doc}")
    print(f"     ID: {id_}, Distance: {distance:.4f}")

# ============================================================
# 6. COLLECTION STATISTICS
# ============================================================
print("\n6. Collection statistics...")
count = collection.count()
print(f"✓ Total documents in collection: {count}")

# ============================================================
# 7. DISCONNECT
# ============================================================
print("\n7. Disconnecting...")
print("✓ ChromaDB client operations complete")

print("\n" + "=" * 60)
print("SUMMARY")
print("=" * 60)
print("\nYou can now use this client to:")
print("  - Create/manage collections")
print("  - Add and query documents")
print("  - Perform semantic search")
print("  - Manage embeddings")
print("\nUsage in your code:")
print("  from chromadb import HttpClient")
print("  client = HttpClient(host='4.240.103.6', port=8000)")
print("  collection = client.get_collection(name='your_collection')")
print("  results = collection.query(query_texts=['search term'], n_results=5)")
print("\n" + "=" * 60)
