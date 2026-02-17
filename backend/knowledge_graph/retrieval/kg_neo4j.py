from neo4j import GraphDatabase
import json
from pathlib import Path


NEO4J_URI = "neo4j://127.0.0.1:7687"   # or bolt://localhost:7688 if second instance
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "Deep@141095"

BASE_DIR = Path(__file__).resolve().parent.parent
file_path = BASE_DIR / "data" / "knowledge_graph.json"

driver = GraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USER, NEO4J_PASSWORD))
with open(file_path, "r", encoding="utf-8") as f:
    kg_data = json.load(f)


def get_paths_containing_node(tx, node_id):
    query = """
    MATCH p = (start)-[*1..5]->(end)
    WHERE 
        any(n IN nodes(p) WHERE n.id = $node_id)
        AND (
            (end:Defect) OR
            (end:TestCase AND NOT (end)--(:Defect))
        )
        AND NOT ( ()-->(start) )   // start must have no incoming relationships
    RETURN DISTINCT [n IN nodes(p) | n.id] AS path;
    """
    return [record["path"] for record in tx.run(query, node_id=node_id)]

def get_node_name_by_id(node_id):
    for node in kg_data["nodes"]:
        if node["id"] == node_id:
            return node["name"]
    return None  # if not found

def load_test_steps_map(json_path):
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    tc_map = {}
    for us in data["user_stories"]:
        for tc in us["test_cases"]:
            tc_map[tc["id"]] = {
                "title": tc["title"],
                "steps": tc["steps"]
            }
    return tc_map

def get_node_details(tx, node_id):
    query = """
    MATCH (n {id: $node_id})
    RETURN n.id AS id, n.name AS name, n.type AS type
    """
    result = tx.run(query, node_id=node_id)
    record = result.single()
    return dict(record) if record else None

def get_full_paths_containing_node(tx, node_id):
    query = """
    MATCH p = (start)-[*]->(end)
    WHERE any(n IN nodes(p) WHERE n.id = $node_id)
    AND NOT EXISTS {
        MATCH (prev)-[*]->(start)
    }
    AND NOT EXISTS {
        MATCH (end)-[*]->(next)
    }
    RETURN [n IN nodes(p) | n.id] AS path
    """
    result = tx.run(query, node_id=node_id)
    return [record["path"] for record in result]

def build_llm_context(paths, node_details_lookup, test_steps_map):
    contexts = []

    for path in paths:
        context = {
            "requirement": None,
            "user_story": None,
            "test_case": None,
            "defect": None,
            "test_steps": None
        }

        for node_id in path:
            node = node_details_lookup[node_id]
            ntype = node["type"].lower()

            if ntype == "requirement":
                context["requirement"] = f"{node_id}: {node['name']}"
            elif ntype == "userstory":
                context["user_story"] = f"{node_id}: {node['name']}"
            elif ntype == "testcase":
                context["test_case"] = f"{node_id}: {node['name']}"
                if node_id in test_steps_map:
                    context["test_steps"] = test_steps_map[node_id]["steps"]
            elif ntype == "defect":
                context["defect"] = f"{node_id}: {node['name']}"

        contexts.append(context)

    return contexts

def format_context_for_llm(contexts):
    output_blocks = []

    for ctx in contexts:
        block = []

        if ctx["requirement"]:
            block.append(f"Requirement:\n- {ctx['requirement']}")

        if ctx["user_story"]:
            block.append(f"\nUser Story:\n- {ctx['user_story']}")

        if ctx["test_case"]:
            block.append(f"\nTest Case:\n- {ctx['test_case']}")

        if ctx["test_steps"]:
            block.append("\nTest Steps:")
            for i, step in enumerate(ctx["test_steps"], 1):
                block.append(f"  {i}. {step}")

        if ctx["defect"]:
            block.append(f"\nDefect:\n- {ctx['defect']}")

        output_blocks.append("\n".join(block))

    return "\n\n---\n\n".join(output_blocks)



def main(node_id):
    from pathlib import Path

    # Get the script's parent directory (retrieval/)
    script_dir = Path(__file__).parent

    # Go up one level to knowledge_graph/, then into data/
    data_path = script_dir.parent / 'data' / 'test_steps.json'

    test_steps_map = load_test_steps_map(data_path)

    with driver.session() as session:
        paths = session.execute_read(get_full_paths_containing_node, node_id)
        print(f"Found {len(paths)} paths containing node {node_id}",paths)
        # Build lookup once
        unique_node_ids = set(nid for path in paths for nid in path)
        node_details_lookup = {}

        for nid in unique_node_ids:
            node_details_lookup[nid] = session.execute_read(get_node_details, nid)
    print(f"Node details lookup: {node_details_lookup}")
    contexts = build_llm_context(paths, node_details_lookup, test_steps_map)
    context_text =  format_context_for_llm(contexts)
    print(context_text)
    driver.close()
    return context_text

    # with driver.session(database="neo4j") as session:
    #     results = session.execute_read(get_paths_containing_node, node_id)

    # for nodes in results:
    #     print(" -> ".join(nodes))
    # final_path = []
    # for nodes in results:
    #     for node in nodes:
    #         final_path.append(get_node_name_by_id(node))
    # print(" -> ".join(final_path))
    
        
    # driver.close()

# if __name__ == "__main__":
#     main()
