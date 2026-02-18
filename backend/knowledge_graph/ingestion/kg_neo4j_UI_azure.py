from neo4j import GraphDatabase
import json
from pathlib import Path

# ============================================================
# AZURE NEO4J CONFIGURATION
# ============================================================

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "kg_data" / "knowledge_graph.json"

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

    with driver.session(database="neo4j") as session:
        session.execute_write(clear_database)

    print("✅ Database cleared successfully!")

    try:
        with driver.session(database="neo4j") as session:
            session.execute_write(create_graph, kg_data)
        print("✅ Full knowledge graph loaded successfully into Neo4j!")
    except Exception as e:
        print("❌ Error:", e)

    with driver.session() as session:
        all_nodes = session.execute_read(get_all_nodes)
        print("✅ Total nodes in Neo4j!", len(all_nodes))
        print(all_nodes)
        
    driver.close()
    return {"total_nodes_kg": len(all_nodes), "all_nodes_kg": all_nodes}


if __name__ == "__main__":
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            kg_data = json.load(f)
        print(f"✓ Loaded knowledge graph with {len(kg_data.get('nodes', []))} nodes")
    except FileNotFoundError:
        print(f"⚠️  Knowledge graph file not found at {file_path}")
        kg_data = {"nodes": [], "edges": []}
    
    # NEO4J_HOST = ""
    # NEO4J_PORT = 
    # NEO4J_URI = f"bolt://{NEO4J_HOST}:{NEO4J_PORT}"
    # NEO4J_USER = ""
    # NEO4J_PASSWORD = ""

    # neo4j_creds = {
    #     "host":     NEO4J_HOST,
    #     "port":     NEO4J_PORT,
    #     "uri":      NEO4J_URI,
    #     "user":     NEO4J_USER,
    #     "password": NEO4J_PASSWORD
    # }
    
    from setup_credentials_postgres import get_postgres_connection,get_credentials
    print(f"Loading knowledge graph from {file_path}...")
    conn = get_postgres_connection()
    neo4j_creds = get_credentials(conn, "neo4j")
    
    resp = ingestion_neo4j(neo4j_creds, kg_data)
    print(resp)
