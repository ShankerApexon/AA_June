# cloud_traceability.py
from __future__ import annotations

from neo4j import GraphDatabase
from typing import Dict, List, Tuple, Any, Optional
import html
import sys
import os

# ============================================================
# GLOBAL DRIVER (Singleton - Production Safe)
# ============================================================

_driver = None


def get_driver(neo4j_creds: dict):
    global _driver

    if _driver is None:
        print(f"🔗 Connecting to Neo4j at {neo4j_creds['uri']}...")
        _driver = GraphDatabase.driver(
            neo4j_creds["uri"],
            auth=(neo4j_creds["user"], neo4j_creds["password"]),
        )
        print("✓ Connected to Neo4j")

    return _driver


# def close_driver():
#     global _driver
#     if _driver:
#         _driver.close()
#         _driver = None
#         print("🔒 Neo4j driver closed.")


# ============================================================
# CYPHER QUERY
# ============================================================

SUBGRAPH_QUERY = """
MATCH (seed)
WHERE toString(seed.id) = toString($node_id)
   OR toLower(trim(seed.name)) = toLower(trim($node_id))
   OR toString(seed.code) = toString($node_id)
   OR toString(seed.attr_id) = toString($node_id)
WITH DISTINCT seed

OPTIONAL MATCH (seed)-[*0..5]-(x)
WITH seed, collect(DISTINCT x) + seed AS nodes

WITH
  [n IN nodes WHERE 'Epic' IN labels(n) OR n.type = 'Epic'
   | {id: n.id, name: coalesce(n.name, n.id)}] AS epics_raw,

  [n IN nodes WHERE 'Feature' IN labels(n) OR n.type = 'Feature'
   | {id: n.id, name: coalesce(n.name, n.id)}] AS features_raw,

  [n IN nodes WHERE 'UserStory' IN labels(n) OR n.type = 'UserStory'
   | {id: n.id, name: coalesce(n.name, n.id)}] AS userstories_raw,

  [n IN nodes WHERE 'TestCase' IN labels(n)
                 OR 'TestCaseWithSteps' IN labels(n)
                 OR n.type = 'TestCase'
   | {id: n.id, name: coalesce(n.name, n.id),
      test_steps: coalesce(n.test_steps, n.attr_test_steps, [])}] AS testcases_raw,

  [n IN nodes WHERE 'Defect' IN labels(n) OR n.type = 'Defect'
   | {id: n.id, name: coalesce(n.name, n.id)}] AS defects_raw

UNWIND testcases_raw AS t
WITH epics_raw, features_raw, userstories_raw, defects_raw,
     collect(DISTINCT t) AS testcases

UNWIND defects_raw AS d
WITH epics_raw, features_raw, userstories_raw, testcases,
     collect(DISTINCT d) AS defects

RETURN epics_raw AS epics,
       features_raw AS features,
       userstories_raw AS userstories,
       testcases,
       defects
"""


# ============================================================
# HELPERS
# ============================================================

def _fetch_subgraph(tx, node_id: str):
    rec = tx.run(SUBGRAPH_QUERY, node_id=node_id).single()
    if not rec:
        return {"epics": [], "features": [], "userstories": [], "testcases": [], "defects": []}

    return {
        "epics": rec.get("epics") or [],
        "features": rec.get("features") or [],
        "userstories": rec.get("userstories") or [],
        "testcases": rec.get("testcases") or [],
        "defects": rec.get("defects") or [],
    }


def _unescape(s: Optional[str]) -> str:
    return html.unescape(str(s)) if s else ""


def _dedupe_names_keep_order(names: List[str]) -> List[str]:
    seen = set()
    out = []
    for n in names:
        k = n.strip()
        if k and k not in seen:
            seen.add(k)
            out.append(k)
    return out


def _normalize_steps(steps_val: Any) -> List[str]:
    if steps_val is None:
        return []

    if isinstance(steps_val, (list, tuple)):
        return [str(s).strip() for s in steps_val if str(s).strip()]

    s = str(steps_val).strip()
    if not s:
        return []

    parts = []
    for token in s.replace("\r", "").split("\n"):
        for piece in token.split(";"):
            piece = piece.strip(" •-").strip()
            if piece:
                parts.append(piece)
    return parts


def _build_trace(buckets: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
    epics = sorted(buckets.get("epics", []), key=lambda x: str(x.get("id") or ""))
    features = sorted(buckets.get("features", []), key=lambda x: str(x.get("id") or ""))
    userstories = sorted(buckets.get("userstories", []), key=lambda x: str(x.get("id") or ""))
    testcases = sorted(buckets.get("testcases", []), key=lambda x: str(x.get("id") or ""))
    defects = sorted(buckets.get("defects", []), key=lambda x: str(x.get("id") or ""))

    epic_name = _unescape(epics[0].get("name")) if epics else None

    feature_names = _dedupe_names_keep_order([_unescape(x.get("name")) for x in features])
    us_names = _dedupe_names_keep_order([_unescape(x.get("name")) for x in userstories])
    tc_names = _dedupe_names_keep_order([_unescape(x.get("name")) for x in testcases])
    defect_names = _dedupe_names_keep_order([_unescape(x.get("name")) for x in defects])

    steps_agg = []
    seen_steps = set()
    for t in testcases:
        for s in _normalize_steps(t.get("test_steps")):
            if s not in seen_steps:
                seen_steps.add(s)
                steps_agg.append(s)

    return {
        "epic": epic_name,
        "features": feature_names,
        "user_stories": us_names,
        "test_cases": tc_names,
        "test_steps": steps_agg,
        "defects": defect_names,
    }


def _format_graph_context_lines(trace: Dict[str, Any]) -> str:
    lines = []

    if trace.get("epic"):
        lines.append(f"Epic: {trace['epic']}")

    for section, label in [
        ("features", "Features"),
        ("user_stories", "User Stories"),
        ("test_cases", "Test Cases"),
        ("defects", "Defects"),
    ]:
        if trace.get(section):
            lines.append(f"{label}:")
            for item in trace[section]:
                lines.append(f"  • {item}")

    if trace.get("test_steps"):
        lines.append("Test Steps:")
        for i, step in enumerate(trace["test_steps"], start=1):
            lines.append(f"  {i}. {step}")

    return "\n".join(lines)


# ============================================================
# PUBLIC API
# ============================================================

def get_traceability_cloud(node_id: str, neo4j_creds: dict) -> Tuple[Dict[str, Any], str]:
    driver = get_driver(neo4j_creds)

    try:
        with driver.session(database="neo4j") as session:
            buckets = session.execute_read(_fetch_subgraph, node_id)
    except Exception as e:
        print(f"❌ Neo4j error: {e}")
        raise

    if not any(buckets.values()):
        return {
            "epic": None,
            "features": [],
            "user_stories": [],
            "test_cases": [],
            "test_steps": [],
            "defects": [],
        }, ""

    trace = _build_trace(buckets)
    context = _format_graph_context_lines(trace)
    driver.close()
    return trace, context



# ============================================================
# CLI TEST
# ============================================================

if __name__ == "__main__":
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'ingestion')))
    from setup_credentials_postgres import get_postgres_connection, get_credentials

    conn = get_postgres_connection()
    neo4j_creds = get_credentials(conn, "neo4j")

    node_id = sys.argv[1] if len(sys.argv) > 1 else "US-1"

    print("\n== TRACEABILITY ==")
    trace, context = get_traceability_cloud(node_id, neo4j_creds)

    import pprint
    pprint.pprint(trace)

    print("\nCONTEXT:\n")
    print(context)

