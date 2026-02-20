#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
KG Retrieval (Neo4j, hybrid: strict + augmentation)
---------------------------------------------------
- Neighborhood (0..5 hops) from a seed node.
- Buckets: Epic (Requirement treated as Epic), Feature, UserStory, TestCase, Defect.
- Coalesces test steps from n.test_steps or n.attributes.test_steps.
- If buckets are empty or incomplete, augment based on seed type:
  * From UserStory: infer TestCases mentioning the story key in name/description; pull Defects.
  * From TestCase: climb up to Stories/Epics; gather sibling tests/defects.
  * From Defect: climb up to TestCases -> Stories -> Epics.
- Always returns present types; others are empty arrays.

CLI:
  python kg_neo4j_retrieval.py CAD-63 --uri bolt://HOST:7687 --user neo4j --password "PWD"
or set env:
  NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD
"""

from neo4j import GraphDatabase
from typing import Dict, List, Tuple, Any, Optional
import html
import sys
import os
import argparse

# ============================================================
# GLOBAL DRIVER (Singleton)
# ============================================================

_driver = None

def get_driver(neo4j_creds: dict):
    """
    Create/reuse a singleton driver.
    neo4j_creds = {"uri": "...", "user": "...", "password": "..."}
    """
    global _driver

    if _driver is None:
        print(f"🔗 Connecting to Neo4j at {neo4j_creds['uri']}...")
        _driver = GraphDatabase.driver(
            neo4j_creds["uri"],
            auth=(neo4j_creds["user"], neo4j_creds["password"]),
        )
        print("✓ Connected to Neo4j")

    return _driver

# ============================================================
# CYPHER (Neo4j 5+ safe)
# - Uses IS NOT NULL (no deprecated exists())
# - Treats Requirement as Epic-equivalent
# - Includes seed in neighborhood
# ============================================================

SUBGRAPH_QUERY = """
MATCH (seed)
WHERE toString(seed.id) = toString($node_id)
   OR toLower(trim(seed.name)) = toLower(trim($node_id))
WITH DISTINCT seed

OPTIONAL MATCH (seed)-[*0..5]-(x)
WITH seed, collect(DISTINCT x) + seed AS nodes

WITH
  [n IN nodes
     WHERE ((n.type IS NOT NULL AND n.type IN ['Epic','Requirement'])
            OR 'Epic' IN labels(n) OR 'Requirement' IN labels(n))
   | {id: n.id, name: coalesce(n.name, n.id)}] AS epics_raw,

  [n IN nodes
     WHERE ((n.type IS NOT NULL AND n.type = 'Feature')
            OR 'Feature' IN labels(n))
   | {id: n.id, name: coalesce(n.name, n.id)}] AS features_raw,

  [n IN nodes
     WHERE ((n.type IS NOT NULL AND n.type = 'UserStory')
            OR 'UserStory' IN labels(n))
   | {id: n.id, name: coalesce(n.name, n.id)}] AS userstories_raw,

  [n IN nodes
     WHERE ((n.type IS NOT NULL AND n.type = 'TestCase')
            OR 'TestCase' IN labels(n)
            OR 'TestCaseWithSteps' IN labels(n))
   | {
       id: n.id,
       name: coalesce(n.name, n.id),
       test_steps: coalesce(n.test_steps, n.attributes.test_steps, [])
     }] AS testcases_raw,

  [n IN nodes
     WHERE ((n.type IS NOT NULL AND n.type = 'Defect')
            OR 'Defect' IN labels(n))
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

# Minimal seed fetch (no type filtering)
SEED_MIN_QUERY = """
MATCH (n)
WHERE toString(n.id) = toString($node_id)
   OR toLower(trim(n.name)) = toLower(trim($node_id))
RETURN n.id AS id, coalesce(n.name, n.id) AS name, n.type AS type, labels(n) AS labels, n.description AS description
LIMIT 1
"""

# -------- Augmentation Queries (fixed grouping for Neo4j 5) --------

# From a UserStory seed: bring Epics/Requirements, testcases (explicit + text-inferred), defects
AUGMENT_FROM_STORY = """
MATCH (seed)
WHERE toString(seed.id) = toString($node_id)
   OR toLower(trim(seed.name)) = toLower(trim($node_id))
WITH DISTINCT seed

// Up: epics/requirements
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(seed)
WHERE (r.type IS NOT NULL AND r.type IN ['Requirement','Epic'])
   OR 'Requirement' IN labels(r) OR 'Epic' IN labels(r) OR r.id='UNCATEGORIZED'
WITH seed, collect(DISTINCT {id:r.id, name: coalesce(r.name, r.id)}) AS epics_raw

// Explicit test cases
OPTIONAL MATCH (seed)-[:HAS_TEST_CASE]->(tc_exp)
WITH seed, epics_raw, collect(DISTINCT tc_exp) AS tc_explicit

// Text-linked testcases
OPTIONAL MATCH (tc_txt)
WHERE (tc_txt.type='TestCase' OR 'TestCase' IN labels(tc_txt) OR 'TestCaseWithSteps' IN labels(tc_txt))
  AND (toString(tc_txt.description) CONTAINS toString(seed.id) OR toString(tc_txt.name) CONTAINS toString(seed.id))
WITH seed, epics_raw, tc_explicit, collect(DISTINCT tc_txt) AS tc_text_list

// Merge lists correctly (no mixed aggregation)
WITH epics_raw, tc_explicit, tc_text_list
WITH epics_raw, tc_explicit + tc_text_list AS tcs_all
UNWIND tcs_all AS t

WITH epics_raw,
     collect(DISTINCT {
       id: t.id,
       name: coalesce(t.name,t.id),
       test_steps: coalesce(t.test_steps, t.attributes.test_steps, [])
     }) AS testcases,
     tcs_all

UNWIND tcs_all AS t2
OPTIONAL MATCH (t2)-[:HAS_DEFECT]->(d)

RETURN epics_raw AS epics,
       testcases,
       collect(DISTINCT {id:d.id, name:coalesce(d.name,d.id)}) AS defects
"""

# From a TestCase seed: climb to Stories/Epics, pull sibling tests, defects
AUGMENT_FROM_TESTCASE = """
MATCH (seed)
WHERE toString(seed.id) = toString($node_id)
   OR toLower(trim(seed.name)) = toLower(trim($node_id))
WITH DISTINCT seed

// Up: find stories that own this test
OPTIONAL MATCH (s)-[:HAS_TEST_CASE]->(seed)
WITH seed, collect(DISTINCT s) AS stories

// Up: epics/requirements pointing to those stories
UNWIND stories AS s
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(s)
WHERE (r.type IS NOT NULL AND r.type IN ['Requirement','Epic'])
   OR 'Requirement' IN labels(r) OR 'Epic' IN labels(r) OR r.id='UNCATEGORIZED'
WITH seed, collect(DISTINCT {id:r.id, name: coalesce(r.name,r.id)}) AS epics_raw, collect(DISTINCT s) AS stories2

// Down: explicit test cases under those stories
UNWIND stories2 AS s2
OPTIONAL MATCH (s2)-[:HAS_TEST_CASE]->(tc)
WITH seed, epics_raw, collect(DISTINCT tc) AS tc_list

// Merge with seed as a testcase
WITH seed, epics_raw, tc_list
WITH epics_raw, tc_list + [seed] AS tcs_all
UNWIND tcs_all AS t

WITH epics_raw,
     collect(DISTINCT {
        id: t.id,
        name: coalesce(t.name,t.id),
        test_steps: coalesce(t.test_steps, t.attributes.test_steps, [])
     }) AS testcases,
     tcs_all

UNWIND tcs_all AS tn
OPTIONAL MATCH (tn)-[:HAS_DEFECT]->(d)

RETURN epics_raw AS epics,
       testcases,
       collect(DISTINCT {id:d.id, name:coalesce(d.name,d.id)}) AS defects
"""

# From a Defect seed: climb to TestCases -> Stories -> Epics
AUGMENT_FROM_DEFECT = """
MATCH (seed)
WHERE toString(seed.id) = toString($node_id)
   OR toLower(trim(seed.name)) = toLower(trim($node_id))
WITH DISTINCT seed

// Up: tests that raise this defect
OPTIONAL MATCH (t)-[:HAS_DEFECT]->(seed)
WITH seed, collect(DISTINCT t) AS t_nodes

// Up: stories over these tests
UNWIND t_nodes AS tn
OPTIONAL MATCH (s)-[:HAS_TEST_CASE]->(tn)
WITH seed, collect(DISTINCT s) AS stories, collect(DISTINCT tn) AS t_all

// Up: epics/requirements over those stories
UNWIND stories AS s2
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(s2)
WHERE (r.type IS NOT NULL AND r.type IN ['Requirement','Epic'])
   OR 'Requirement' IN labels(r) OR 'Epic' IN labels(r) OR r.id='UNCATEGORIZED'
WITH seed, collect(DISTINCT {id:r.id, name: coalesce(r.name,r.id)}) AS epics_raw, t_all

UNWIND t_all AS t
WITH epics_raw,
     collect(DISTINCT {
        id: t.id,
        name: coalesce(t.name,t.id),
        test_steps: coalesce(t.test_steps, t.attributes.test_steps, [])
     }) AS testcases,
     seed

RETURN epics_raw AS epics,
       testcases,
       [{id: seed.id, name: coalesce(seed.name, seed.id)}] AS defects
"""

# Generic inbound parents (type-agnostic) to treat as Epic-equivalent
PARENTS_GENERIC = """
MATCH (seed)
WHERE toString(seed.id) = toString($node_id)
   OR toLower(trim(seed.name)) = toLower(trim($node_id))
WITH DISTINCT seed
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(seed)
RETURN collect(DISTINCT {id: r.id, name: coalesce(r.name, r.id)}) AS parents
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

def _fetch_seed_minimal(tx, node_id: str) -> Optional[Dict[str, Any]]:
    rec = tx.run(SEED_MIN_QUERY, node_id=node_id).single()
    if not rec:
        return None
    return {
        "id": rec.get("id"),
        "name": rec.get("name"),
        "type": (rec.get("type") or "").strip(),
        "labels": rec.get("labels") or [],
        "description": rec.get("description") or "",
    }

def _augment_from_story(tx, node_id: str):
    rec = tx.run(AUGMENT_FROM_STORY, node_id=node_id).single()
    if not rec:
        return {"epics": [], "testcases": [], "defects": []}
    return {
        "epics": rec.get("epics") or [],
        "testcases": rec.get("testcases") or [],
        "defects": rec.get("defects") or [],
    }

def _augment_from_testcase(tx, node_id: str):
    rec = tx.run(AUGMENT_FROM_TESTCASE, node_id=node_id).single()
    if not rec:
        return {"epics": [], "testcases": [], "defects": []}
    return {
        "epics": rec.get("epics") or [],
        "testcases": rec.get("testcases") or [],
        "defects": rec.get("defects") or [],
    }

def _augment_from_defect(tx, node_id: str):
    rec = tx.run(AUGMENT_FROM_DEFECT, node_id=node_id).single()
    if not rec:
        return {"epics": [], "testcases": [], "defects": []}
    return {
        "epics": rec.get("epics") or [],
        "testcases": rec.get("testcases") or [],
        "defects": rec.get("defects") or [],
    }

def _fetch_parents_generic(tx, node_id: str) -> List[Dict[str, Any]]:
    rec = tx.run(PARENTS_GENERIC, node_id=node_id).single()
    if not rec:
        return []
    return rec.get("parents") or []

def _unescape(s: Optional[str]) -> str:
    return html.unescape(str(s)) if s else ""

def _dedupe_names_keep_order(names: List[str]) -> List[str]:
    seen = set()
    out = []
    for n in names:
        k = (n or "").strip()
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

def _dedupe_by_id(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out = []
    for it in items or []:
        iid = (it or {}).get("id")
        if not iid:
            continue
        if iid in seen:
            continue
        seen.add(iid)
        out.append(it)
    return out

def _build_trace_from_buckets(buckets: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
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

def _format_context(trace: Dict[str, Any]) -> str:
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
    """
    Returns (trace_dict, context_str).
    trace_dict keys:
      epic (str|None), features (List[str]), user_stories (List[str]),
      test_cases (List[str]), test_steps (List[str]), defects (List[str])
    """
    driver = get_driver(neo4j_creds)

    try:
        with driver.session(database="neo4j") as session:
            # 1) Neighborhood buckets
            buckets = session.execute_read(_fetch_subgraph, node_id)

            # 2) Augment (hybrid) if missing epics or tests
            need_epic = not buckets.get("epics")
            need_tests = not buckets.get("testcases")

            if need_epic or need_tests:
                seed = session.execute_read(_fetch_seed_minimal, node_id)
                if seed:
                    stype = (seed.get("type") or "").lower()
                    slabels = [s.lower() for s in seed.get("labels", [])]

                    # From story (also if we just need tests)
                    if stype == "userstory" or "userstory" in slabels or need_tests:
                        aug = session.execute_read(_augment_from_story, node_id)
                        if need_epic and aug.get("epics"):
                            buckets["epics"] = (buckets.get("epics") or []) + aug["epics"]
                        if need_tests and aug.get("testcases"):
                            buckets["testcases"] = (buckets.get("testcases") or []) + aug["testcases"]
                        if aug.get("defects"):
                            buckets["defects"] = (buckets.get("defects") or []) + aug["defects"]

                    # From testcase
                    if stype == "testcase" or "testcase" in slabels or "testcasewithsteps" in slabels:
                        aug = session.execute_read(_augment_from_testcase, node_id)
                        if need_epic and aug.get("epics"):
                            buckets["epics"] = (buckets.get("epics") or []) + aug["epics"]
                        if need_tests and aug.get("testcases"):
                            buckets["testcases"] = (buckets.get("testcases") or []) + aug["testcases"]
                        if aug.get("defects"):
                            buckets["defects"] = (buckets.get("defects") or []) + aug["defects"]

                    # From defect
                    if stype == "defect" or "defect" in slabels:
                        aug = session.execute_read(_augment_from_defect, node_id)
                        if need_epic and aug.get("epics"):
                            buckets["epics"] = (buckets.get("epics") or []) + aug["epics"]
                        if need_tests and aug.get("testcases"):
                            buckets["testcases"] = (buckets.get("testcases") or []) + aug["testcases"]
                        if aug.get("defects"):
                            buckets["defects"] = (buckets.get("defects") or []) + aug["defects"]

            # 3) Always include the seed itself in the right bucket; bring generic parents as Epic-equivalent
            seed = session.execute_read(_fetch_seed_minimal, node_id)
            if seed:
                sid = seed.get("id")
                sname = seed.get("name") or sid
                stype = (seed.get("type") or "").lower()
                slabels = [s.lower() for s in seed.get("labels", [])]

                # Seed → UserStory bucket
                if stype == "userstory" or "userstory" in slabels:
                    buckets["userstories"] = _dedupe_by_id((buckets.get("userstories") or []) + [{"id": sid, "name": sname}])

                    # If still no epic, fetch generic parents and treat as Epic-equivalent
                    if not buckets.get("epics"):
                        parents = session.execute_read(_fetch_parents_generic, node_id)
                        if parents:
                            buckets["epics"] = _dedupe_by_id((buckets.get("epics") or []) + parents)

                # Seed → TestCase bucket
                elif stype == "testcase" or "testcase" in slabels or "testcasewithsteps" in slabels:
                    buckets["testcases"] = _dedupe_by_id((buckets.get("testcases") or []) + [{
                        "id": sid,
                        "name": sname,
                        "test_steps": []
                    }])
                    if not buckets.get("epics"):
                        parents = session.execute_read(_fetch_parents_generic, node_id)
                        if parents:
                            buckets["epics"] = _dedupe_by_id((buckets.get("epics") or []) + parents)

                # Seed → Defect bucket
                elif stype == "defect" or "defect" in slabels:
                    buckets["defects"] = _dedupe_by_id((buckets.get("defects") or []) + [{"id": sid, "name": sname}])

                # Seed → Requirement/UNCATEGORIZED → treat as Epic
                elif sid == "UNCATEGORIZED" or stype == "requirement" or "requirement" in slabels:
                    buckets["epics"] = _dedupe_by_id((buckets.get("epics") or []) + [{"id": sid, "name": sname}])

                # Otherwise, default to UserStory (so valid seed always returns something)
                else:
                    buckets["userstories"] = _dedupe_by_id((buckets.get("userstories") or []) + [{"id": sid, "name": sname}])

    except Exception as e:
        print(f"❌ Neo4j error: {e}")
        raise

    # Build final trace + context
    trace = _build_trace_from_buckets(buckets)
    context = _format_context(trace)
    return trace, context

def get_traceability_cloud_payload(node_id: str, neo4j_creds: dict) -> Dict[str, Any]:
    """
    Returns { "graph": <trace_dict>, "graph_context": <string> }
    """
    trace, context = get_traceability_cloud(node_id, neo4j_creds)

    # Unescape defensively
    trace = {
        **trace,
        "features": [html.unescape(x) for x in trace.get("features", [])],
        "user_stories": [html.unescape(x) for x in trace.get("user_stories", [])],
        "test_cases": [html.unescape(x) for x in trace.get("test_cases", [])],
        "defects": [html.unescape(x) for x in trace.get("defects", [])],
        "epic": html.unescape(trace.get("epic") or "") or None,
        "test_steps": [html.unescape(x) for x in trace.get("test_steps", [])],
    }
    context = html.unescape(context or "")

    return {
        "graph": trace,
        "graph_context": context,
    }

# ============================================================
# CLI
# ============================================================

if __name__ == "__main__":
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'ingestion')))
    from setup_credentials_postgres import get_postgres_connection, get_credentials

    conn = get_postgres_connection()
    neo4j_creds = get_credentials(conn, "neo4j")

    node_id = sys.argv[1] if len(sys.argv) > 1 else input("Enter node ID or name to trace: ").strip()

    print("\n== TRACEABILITY ==")
    payload = get_traceability_cloud_payload(node_id, neo4j_creds)

    import pprint
    pprint.pprint(payload)

    print("\nGRAPH_CONTEXT:\n")
    print(payload["graph_context"])