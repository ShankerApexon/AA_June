from neo4j import GraphDatabase
import json
from pathlib import Path

# ============================================================
# AZURE NEO4J CONFIGURATION
# ============================================================
NEO4J_HOST = "4.240.103.6"
NEO4J_PORT = 7687
NEO4J_URI = f"bolt://{NEO4J_HOST}:{NEO4J_PORT}"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "Assurealpha@123"

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "data" / "knowledge_graph.json"

print(f"🔗 Connecting to Neo4j at {NEO4J_URI}...")
driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
print(f"✓ Connected to Neo4j on Azure VM")

try:
    with open(file_path, "r", encoding="utf-8") as f:
        kg_data = json.load(f)
    print(f"✓ Loaded knowledge graph with {len(kg_data.get('nodes', []))} nodes")
except FileNotFoundError:
    print(f"⚠️  Knowledge graph file not found at {file_path}")
    kg_data = {"nodes": [], "edges": []}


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

def create_graph(tx):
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


def main():
    with driver.session(database="neo4j") as session:
        session.execute_write(clear_database)

    print("✅ Database cleared successfully!")

    try:
        with driver.session(database="neo4j") as session:
            session.execute_write(create_graph)
        print("✅ Full knowledge graph loaded successfully into Neo4j!")
    except Exception as e:
        print("❌ Error:", e)

    with driver.session() as session:
        all_nodes = session.execute_read(get_all_nodes)
        print("✅ Total nodes in Neo4j!",len(all_nodes))
        print(all_nodes)

    driver.close()

        

if __name__ == "__main__":
    main()
