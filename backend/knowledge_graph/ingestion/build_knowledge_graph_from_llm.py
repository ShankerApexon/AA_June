import json
import uuid
from datetime import datetime
from typing import Dict, List, Any


def generate_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def normalize_text(text: str) -> str:
    return text.strip().replace("\n", " ")


def build_user_story_nodes(llm_output: Dict[str, Any], nodes: List[Dict], edges: List[Dict]):
    user_story_map = {}

    for story in llm_output.get("user_stories", []):
        us_id = story.get("user_story_id") or generate_id("US")

        user_story_node = {
            "id": us_id,
            "type": "UserStory",
            "title": normalize_text(story.get("title", "")),
            "description": normalize_text(story.get("description", "")),
            "attributes": {}
        }
        nodes.append(user_story_node)
        user_story_map[us_id] = story

        # Acceptance Criteria Nodes
        for idx, ac in enumerate(story.get("acceptance_criteria", []), start=1):
            ac_id = f"AC_{us_id}_{idx}"
            ac_node = {
                "id": ac_id,
                "type": "AcceptanceCriteria",
                "description": normalize_text(ac)
            }
            nodes.append(ac_node)
            edges.append({
                "source": us_id,
                "relationship": "HAS_ACCEPTANCE_CRITERIA",
                "target": ac_id,
                "attributes": {}
            })

        # Functional Test Scenarios
        for idx, scenario in enumerate(story.get("functional_test_scenarios", []), start=1):
            fs_id = f"FS_{us_id}_{idx}"
            fs_node = {
                "id": fs_id,
                "type": "FunctionalScenario",
                "scenario": normalize_text(scenario.get("scenario", "")),
                "expected_result": normalize_text(scenario.get("expected_result", "")),
                "steps": scenario.get("steps", [])
            }
            nodes.append(fs_node)
            edges.append({
                "source": us_id,
                "relationship": "HAS_FUNCTIONAL_SCENARIO",
                "target": fs_id,
                "attributes": {}
            })

        # Security Test Scenarios
        for idx, scenario in enumerate(story.get("security_test_scenarios", []), start=1):
            sec_id = f"SEC_{us_id}_{idx}"
            sec_node = {
                "id": sec_id,
                "type": "SecurityScenario",
                "scenario": normalize_text(scenario.get("scenario", "")),
                "expected_result": normalize_text(scenario.get("expected_result", "")),
                "steps": scenario.get("steps", [])
            }
            nodes.append(sec_node)
            edges.append({
                "source": us_id,
                "relationship": "HAS_SECURITY_SCENARIO",
                "target": sec_id,
                "attributes": {}
            })

        # API Integration Validation
        for idx, scenario in enumerate(story.get("api_integration_validation", []), start=1):
            api_id = f"API_{us_id}_{idx}"
            api_node = {
                "id": api_id,
                "type": "APIScenario",
                "scenario": normalize_text(scenario.get("scenario", "")),
                "expected_result": normalize_text(scenario.get("expected_result", "")),
                "steps": scenario.get("steps", [])
            }
            nodes.append(api_node)
            edges.append({
                "source": us_id,
                "relationship": "HAS_API_SCENARIO",
                "target": api_id,
                "attributes": {}
            })

        # Usability / Accessibility Checks
        for idx, ux_rule in enumerate(story.get("usability_accessibility_checks", []), start=1):
            ux_id = f"UX_{us_id}_{idx}"
            ux_node = {
                "id": ux_id,
                "type": "UXRule",
                "description": normalize_text(ux_rule)
            }
            nodes.append(ux_node)
            edges.append({
                "source": us_id,
                "relationship": "HAS_UX_RULE",
                "target": ux_id,
                "attributes": {}
            })

    return user_story_map


def build_test_case_nodes(llm_output: Dict[str, Any], nodes: List[Dict], edges: List[Dict]):
    for story in llm_output.get("user_stories", []):
        us_id = story.get("user_story_id")

        for test_case in story.get("test_cases", []):
            tc_id = test_case.get("test_case_id") or generate_id("TC")

            tc_node = {
                "id": tc_id,
                "type": "TestCase",
                "title": normalize_text(test_case.get("test_case_title", "")),
                "description": normalize_text(test_case.get("test_case_description", "")),
                "priority": test_case.get("test_priority"),
                "test_type": test_case.get("test_type"),
                "sub_type": test_case.get("sub_type"),
                "tags": test_case.get("test_tag"),
                "status": test_case.get("status"),
                "preconditions": test_case.get("preconditions", []),
                "test_data": test_case.get("test_data", {}),
                "expected_result": normalize_text(test_case.get("expected_result", "")),
                "actual_result": normalize_text(test_case.get("actual_result", ""))
            }
            nodes.append(tc_node)

            if us_id:
                edges.append({
                    "source": us_id,
                    "relationship": "HAS_TEST_CASE",
                    "target": tc_id,
                    "attributes": {}
                })

            # Test Steps - Plain English
            steps_plain = test_case.get("test_steps", {}).get("plain_english", [])
            for idx, step in enumerate(steps_plain, start=1):
                ts_id = f"TS_{tc_id}_{idx}"
                ts_node = {
                    "id": ts_id,
                    "type": "TestStep",
                    "step_number": idx,
                    "description": normalize_text(step)
                }
                nodes.append(ts_node)
                edges.append({
                    "source": tc_id,
                    "relationship": "HAS_TEST_STEP",
                    "target": ts_id,
                    "attributes": {}
                })

            # BDD Steps
            steps_bdd = test_case.get("test_steps", {}).get("bdd", [])
            for idx, bdd_step in enumerate(steps_bdd, start=1):
                bdd_id = f"BDD_{tc_id}_{idx}"
                keyword = bdd_step.split(" ")[0] if bdd_step else "STEP"
                description = bdd_step.replace(keyword, "", 1).strip()

                bdd_node = {
                    "id": bdd_id,
                    "type": "BDDStep",
                    "keyword": keyword,
                    "description": normalize_text(description)
                }
                nodes.append(bdd_node)
                edges.append({
                    "source": tc_id,
                    "relationship": "HAS_BDD_STEP",
                    "target": bdd_id,
                    "attributes": {}
                })


def build_knowledge_graph(llm1_output: Dict[str, Any], llm2_output: Dict[str, Any]) -> Dict[str, Any]:
    nodes = []
    edges = []

    # Build from LLM #1
    build_user_story_nodes(llm1_output, nodes, edges)

    # Build from LLM #2
    build_test_case_nodes(llm2_output, nodes, edges)

    kg = {
        "metadata": {
            "generated_by": "build_knowledge_graph_from_llm.py",
            "generated_at": datetime.utcnow().isoformat() + "Z",
            "node_count": len(nodes),
            "edge_count": len(edges),
            "graph_style": "llm_response_based"
        },
        "nodes": nodes,
        "edges": edges
    }

    return kg


def main():
    # Example file paths — replace with your real runtime inputs
    llm1_file = r"C:\r\assurealpha\backend\user_story.json"
    llm2_file = r"C:\r\assurealpha\backend\final_testcase_output.json"
    output_file = "knowledge_graph_llm.json"

    with open(llm1_file, "r", encoding="utf-8") as f:
        llm1_output = json.load(f)

    with open(llm2_file, "r", encoding="utf-8") as f:
        llm2_output = json.load(f)

    kg = build_knowledge_graph(llm1_output, llm2_output)

    with open(output_file, "w", encoding="utf-8") as f:
        json.dump(kg, f, indent=2)

    print(f"Knowledge Graph generated successfully → {output_file}")
    print(f"Nodes: {kg['metadata']['node_count']}, Edges: {kg['metadata']['edge_count']}")


if __name__ == "__main__":
    main()
