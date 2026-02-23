from neo4j import GraphDatabase
import json
from pathlib import Path

# ============================================================
# AZURE NEO4J CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "kg_data" / "knowledge_graph.json"

# Toggle: clear database before ingest (default False for idempotency)
CLEAR_DB = False

def get_driver(neo4j_creds):
    print(f"🔗 Connecting to Neo4j at {neo4j_creds['uri']}...")
    driver = GraphDatabase.driver(neo4j_creds['uri'], auth=(neo4j_creds['user'], neo4j_creds['password']))
    print(f"✓ Connected to Neo4j on Azure VM")
    return driver

def clear_database(tx):
    tx.run("MATCH (n) DETACH DELETE n;")

def flatten_attributes(prefix, attrs):
    """
    Convert nested dict into flat Neo4j-safe properties.
    Example:
    {"mapped_user_stories": ["AD-1", "AD-2"]} ->
    {"attr_mapped_user_stories": ["AD-1", "AD-2"]}
    """
    flat = {}
    for k, v in attrs.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            flat.update(flatten_attributes(key + "_", v))
        else:
            flat[key] = v
    return flat


def create_graph(tx, kg_data):
    # ---- Create Nodes ----
    for node in kg_data["nodes"]:
        node_id = node["id"]
        node_type = node["type"]
        name = node.get("name", "")
        description = node.get("description", "")
        attributes = node.get("attributes", {})

        flat_attrs = flatten_attributes("attr_", attributes)

        query = f"""
            MERGE (n:{node_type} {{id: $id}})
            SET n.name = $name,
                n.description = $description,
                n.type = $type
        """
        # Dynamically add attribute setters
        for key in flat_attrs:
            query += f", n.{key} = ${key}"

        params = {"id": node_id, "name": name, "description": description, "type": node_type}
        params.update(flat_attrs)

        tx.run(query, **params)

    # ---- Create Relationships ----
    for edge in kg_data["edges"]:
        source = edge["source"]
        target = edge["target"]
        relationship = edge["relationship"]
        attributes = edge.get("attributes", {})

        flat_attrs = flatten_attributes("attr_", attributes)

        query = f"""
            MATCH (a {{id: $source}})
            MATCH (b {{id: $target}})
            MERGE (a)-[r:{relationship}]->(b)
        """
        for key in flat_attrs:
            query += f" SET r.{key} = ${key}"

        params = {"source": source, "target": target}
        params.update(flat_attrs)

        tx.run(query, **params)


def get_all_nodes(tx):
    query = """
    MATCH (n)
    RETURN n.id AS id
    ORDER BY id
    """
    result = tx.run(query)
    return [record["id"] for record in result]


def ingestion_neo4j(neo4j_creds, kg_data):
    driver = get_driver(neo4j_creds)

    if CLEAR_DB:
        with driver.session(database="neo4j") as session:
            session.execute_write(clear_database)
        print("✅ Database cleared successfully!")
    else:
        print("ℹ️ Skipping database clear (CLEAR_DB=False). Using MERGE for idempotent upserts.")

    try:
        with driver.session(database="neo4j") as session:
            session.execute_write(create_graph, kg_data)
        print("✅ Knowledge graph upserted into Neo4j!")
    except Exception as e:
        print("❌ Error:", e)

    with driver.session() as session:
        all_nodes = session.execute_read(get_all_nodes)
        print("✅ Total nodes in Neo4j!", len(all_nodes))
        print(all_nodes)

    driver.close()
    return {"total_nodes_kg": len(all_nodes), "all_nodes_kg": all_nodes}

# kg_ing_neo.py  (runner script under knowledge_graph/retrieval)

import json
from pathlib import Path
import sys

# -------------------------------
# Resolve paths
# -------------------------------
THIS_DIR = Path(__file__).resolve().parent                  # .../knowledge_graph/retrieval
BASE_DIR = THIS_DIR.parent                                  # .../knowledge_graph
INGESTION_DIR = BASE_DIR / "ingestion"                      # .../knowledge_graph/ingestion
KG_FILE = BASE_DIR / "kg_data" / "knowledge_graph.json"     # .../knowledge_graph/kg_data/knowledge_graph.json

# Make 'ingestion' importable (for setup_credentials_postgres and neo4j_ingestion)
sys.path.insert(0, str(INGESTION_DIR))

# -------------------------------
# Import creds + ingestion entrypoint
# -------------------------------
from setup_credentials_postgres import get_postgres_connection, get_credentials
# from neo4j_ingestion import ingestion_neo4j  # <-- your actual Neo4j ingestion function

def main():
    # Load KG JSON
    try:
        with open(KG_FILE, "r", encoding="utf-8") as f:
            kg_data = json.load(f)
        print(f"✓ Loaded knowledge graph with {len(kg_data.get('nodes', []))} nodes")
    except FileNotFoundError:
        print(f"⚠️  Knowledge graph file not found at {KG_FILE}")
        kg_data = {"nodes": [], "edges": []}

    # DB creds from Postgres
    print(f"Loading knowledge graph from {KG_FILE} ...")
    conn = get_postgres_connection()
    neo4j_creds = get_credentials(conn, "neo4j")

    # Run the ingestion (idempotent MERGE inside neo4j_ingestion.py)
    resp = ingestion_neo4j(neo4j_creds, kg_data)
    print(resp)

if __name__ == "__main__":
    main()