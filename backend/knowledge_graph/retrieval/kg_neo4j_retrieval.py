# kg_neo4j_retrieval.py
# -*- coding: utf-8 -*-
"""
KG Retrieval (Neo4j, hybrid exact/partial + full-text fallback)
- Buckets: Epic/Requirement, Feature, UserStory, TestCase, Defect
- Test steps pulled safely via keys(n) guards to avoid warnings
- Partial search via CONTAINS on name/description/keywords
- Full-text fallback using Neo4j full-text index (nameFulltext)

Usage:
    python kg_neo4j_retrieval.py "EPIC-001"
    python kg_neo4j_retrieval.py "Implement Authentication Module with RBAC and OAUTH"
    python kg_neo4j_retrieval.py "How does authentication work end-to-end?"

Credentials:
    Reads Neo4j creds via existing repo utilities:
        setup_credentials_postgres.get_postgres_connection
        setup_credentials_postgres.get_credentials(conn, "neo4j")

Output:
    Prints a payload dict and a human-readable GRAPH_CONTEXT section.
"""
from __future__ import annotations

from typing import Dict, List, Tuple, Any, Optional
from neo4j import GraphDatabase
import html
import sys
import os

# ============================================================
# GLOBAL DRIVER (Singleton)
# ============================================================
_driver = None

def get_driver(neo4j_creds: dict):
    """Create/return a singleton Neo4j driver."""
    global _driver
    if _driver is None:
        uri = neo4j_creds["uri"]
        user = neo4j_creds["user"]
        pwd = neo4j_creds["password"]
        print(f"\U0001F517 Connecting to Neo4j at {uri}...")
        _driver = GraphDatabase.driver(uri, auth=(user, pwd))
        print("✓ Connected to Neo4j")
    return _driver

# ============================================================
# CYPHER QUERIES (Neo4j 5+)
# Notes:
# - Seed matching uses exact OR partial matches (CONTAINS) on name/description/keywords.
# - Type checks are tolerant: coalesce(n.type, n.attributes.type, '').
# - TestCase steps safe access via keys(n).
# - Avoid deprecated exists() function; use IS NOT NULL checks.
# ============================================================

SEED_PREDICATE = """
(toString(seed.id) = toString($node_id))
OR (toLower(trim(seed.name)) = toLower(trim($node_id)))
OR (toLower(seed.name) CONTAINS toLower($node_id))
OR (toLower(coalesce(seed.description, '')) CONTAINS toLower($node_id))
OR ((seed.keywords IS NOT NULL) AND any(k IN seed.keywords WHERE toLower(k) CONTAINS toLower($node_id)))
"""

SUBGRAPH_QUERY = f"""
MATCH (seed)
WHERE {SEED_PREDICATE}
WITH DISTINCT seed

OPTIONAL MATCH (seed)-[*0..5]-(x)
WITH seed, collect(DISTINCT x) + seed AS nodes

WITH
  [n IN nodes
     WHERE (toLower(coalesce(n.type, coalesce(n.attributes.type, ''))) IN ['epic','requirement'])
        OR 'Epic' IN labels(n) OR 'Requirement' IN labels(n)
   | {{id: n.id, name: coalesce(n.name, n.id)}}] AS epics_raw,

  [n IN nodes
     WHERE (toLower(coalesce(n.type, coalesce(n.attributes.type, ''))) = 'feature')
        OR 'Feature' IN labels(n)
   | {{id: n.id, name: coalesce(n.name, n.id)}}] AS features_raw,

  [n IN nodes
     WHERE (toLower(coalesce(n.type, coalesce(n.attributes.type, ''))) = 'userstory')
        OR 'UserStory' IN labels(n)
   | {{id: n.id, name: coalesce(n.name, n.id)}}] AS userstories_raw,

  [n IN nodes
     WHERE (toLower(coalesce(n.type, coalesce(n.attributes.type, ''))) = 'testcase')
        OR 'TestCase' IN labels(n) OR 'TestCaseWithSteps' IN labels(n)
   | {{
       id: n.id,
       name: coalesce(n.name, n.id),
       test_steps: CASE
         WHEN 'test_steps' IN keys(n) THEN n['test_steps']
         WHEN 'attr_test_steps' IN keys(n) THEN n['attr_test_steps']
         WHEN (n.attributes IS NOT NULL AND n.attributes.test_steps IS NOT NULL) THEN n.attributes.test_steps
         ELSE []
       END
     }}] AS testcases_raw,

  [n IN nodes
     WHERE (toLower(coalesce(n.type, coalesce(n.attributes.type, ''))) = 'defect')
        OR 'Defect' IN labels(n)
   | {{id: n.id, name: coalesce(n.name, n.id)}}] AS defects_raw

UNWIND testcases_raw AS t
WITH epics_raw, features_raw, userstories_raw, defects_raw, collect(DISTINCT t) AS testcases

UNWIND defects_raw AS d
WITH epics_raw, features_raw, userstories_raw, testcases, collect(DISTINCT d) AS defects

RETURN epics_raw AS epics,
       features_raw AS features,
       userstories_raw AS userstories,
       testcases,
       defects
"""

SEED_MIN_QUERY = f"""
MATCH (n)
WHERE {SEED_PREDICATE.replace('seed', 'n')}
RETURN n.id AS id,
       coalesce(n.name, n.id) AS name,
       coalesce(n.type, coalesce(n.attributes.type, '')) AS type,
       labels(n) AS labels,
       n.description AS description
ORDER BY name
LIMIT 1
"""

AUGMENT_FROM_STORY = f"""
MATCH (seed)
WHERE {SEED_PREDICATE}
WITH DISTINCT seed

// Up: epics/requirements
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(seed)
WHERE (toLower(coalesce(r.type, coalesce(r.attributes.type, ''))) IN ['requirement','epic'])
   OR 'Requirement' IN labels(r) OR 'Epic' IN labels(r) OR r.id='UNCATEGORIZED'
WITH seed, collect(DISTINCT {{id:r.id, name: coalesce(r.name, r.id)}}) AS epics_raw

// Explicit test cases
OPTIONAL MATCH (seed)-[:HAS_TEST_CASE]->(tc_exp)
WITH seed, epics_raw, collect(DISTINCT tc_exp) AS tc_explicit

// Text-linked testcases
OPTIONAL MATCH (tc_txt)
WHERE (toLower(coalesce(tc_txt.type, coalesce(tc_txt.attributes.type, ''))) = 'testcase'
       OR 'TestCase' IN labels(tc_txt) OR 'TestCaseWithSteps' IN labels(tc_txt))
  AND (toString(tc_txt.description) CONTAINS toString(seed.id) OR toString(tc_txt.name) CONTAINS toString(seed.id))
WITH seed, epics_raw, tc_explicit, collect(DISTINCT tc_txt) AS tc_text_list

// Merge and expand
WITH epics_raw, tc_explicit + tc_text_list AS tcs_all
UNWIND tcs_all AS t

WITH epics_raw,
     collect(DISTINCT {{
       id: t.id,
       name: coalesce(t.name,t.id),
       test_steps: CASE
         WHEN 'test_steps' IN keys(t) THEN t['test_steps']
         WHEN 'attr_test_steps' IN keys(t) THEN t['attr_test_steps']
         WHEN (t.attributes IS NOT NULL AND t.attributes.test_steps IS NOT NULL) THEN t.attributes.test_steps
         ELSE []
       END
     }}) AS testcases,
     tcs_all

UNWIND tcs_all AS t2
OPTIONAL MATCH (t2)-[:HAS_DEFECT]->(d)

RETURN epics_raw AS epics,
       testcases,
       collect(DISTINCT {{id:d.id, name:coalesce(d.name,d.id)}}) AS defects
"""

AUGMENT_FROM_TESTCASE = f"""
MATCH (seed)
WHERE {SEED_PREDICATE}
WITH DISTINCT seed

OPTIONAL MATCH (s)-[:HAS_TEST_CASE]->(seed)
WITH seed, collect(DISTINCT s) AS stories

UNWIND stories AS s
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(s)
WHERE (toLower(coalesce(r.type, coalesce(r.attributes.type, ''))) IN ['requirement','epic'])
   OR 'Requirement' IN labels(r) OR 'Epic' IN labels(r) OR r.id='UNCATEGORIZED'
WITH seed, collect(DISTINCT {{id:r.id, name: coalesce(r.name,r.id)}}) AS epics_raw, collect(DISTINCT s) AS stories2

UNWIND stories2 AS s2
OPTIONAL MATCH (s2)-[:HAS_TEST_CASE]->(tc)
WITH seed, epics_raw, collect(DISTINCT tc) AS tc_list

WITH seed, epics_raw, tc_list
WITH epics_raw, tc_list + [seed] AS tcs_all
UNWIND tcs_all AS t

WITH epics_raw,
     collect(DISTINCT {{
         id: t.id,
         name: coalesce(t.name,t.id),
         test_steps: CASE
           WHEN 'test_steps' IN keys(t) THEN t['test_steps']
           WHEN 'attr_test_steps' IN keys(t) THEN t['attr_test_steps']
           WHEN (t.attributes IS NOT NULL AND t.attributes.test_steps IS NOT NULL) THEN t.attributes.test_steps
           ELSE []
         END
     }}) AS testcases,
     tcs_all

UNWIND tcs_all AS tn
OPTIONAL MATCH (tn)-[:HAS_DEFECT]->(d)

RETURN epics_raw AS epics,
       testcases,
       collect(DISTINCT {{id:d.id, name:coalesce(d.name,d.id)}}) AS defects
"""

AUGMENT_FROM_DEFECT = f"""
MATCH (seed)
WHERE {SEED_PREDICATE}
WITH DISTINCT seed

OPTIONAL MATCH (t)-[:HAS_DEFECT]->(seed)
WITH seed, collect(DISTINCT t) AS t_nodes

UNWIND t_nodes AS tn
OPTIONAL MATCH (s)-[:HAS_TEST_CASE]->(tn)
WITH seed, collect(DISTINCT s) AS stories, collect(DISTINCT tn) AS t_all

UNWIND stories AS s2
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(s2)
WHERE (toLower(coalesce(r.type, coalesce(r.attributes.type, ''))) IN ['requirement','epic'])
   OR 'Requirement' IN labels(r) OR 'Epic' IN labels(r) OR r.id='UNCATEGORIZED'
WITH seed, collect(DISTINCT {{id:r.id, name: coalesce(r.name,r.id)}}) AS epics_raw, t_all

UNWIND t_all AS t
WITH epics_raw,
     collect(DISTINCT {{
        id: t.id,
        name: coalesce(t.name,t.id),
        test_steps: CASE
          WHEN 'test_steps' IN keys(t) THEN t['test_steps']
          WHEN 'attr_test_steps' IN keys(t) THEN t['attr_test_steps']
          WHEN (t.attributes IS NOT NULL AND t.attributes.test_steps IS NOT NULL) THEN t.attributes.test_steps
          ELSE []
        END
     }}) AS testcases,
     seed

RETURN epics_raw AS epics,
       testcases,
       [{{id: seed.id, name: coalesce(seed.name, seed.id)}}] AS defects
"""

PARENTS_GENERIC = f"""
MATCH (seed)
WHERE {SEED_PREDICATE}
WITH DISTINCT seed
OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(seed)
RETURN collect(DISTINCT {{id: r.id, name: coalesce(r.name, r.id)}}) AS parents
"""

SEED_FT_QUERY = """
CALL db.index.fulltext.queryNodes('nameFulltext', $q) YIELD node, score
RETURN node.id AS id,
       coalesce(node.name, node.id) AS name,
       coalesce(node.type, coalesce(node.attributes.type, '')) AS type,
       labels(node) AS labels
ORDER BY score DESC
LIMIT 1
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

def _fetch_seed_fulltext(tx, q: str) -> Optional[Dict[str, Any]]:
    try:
        rec = tx.run(SEED_FT_QUERY, q=q).single()
    except Exception:
        return None
    if not rec:
        return None
    return {
        "id": rec.get("id"),
        "name": rec.get("name"),
        "type": (rec.get("type") or "").strip(),
        "labels": rec.get("labels") or []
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
    out: List[str] = []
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
    parts: List[str] = []
    for token in s.replace("\r", "").split("\n"):
        for piece in token.split(";"):
            piece = piece.strip(" •-").strip()
            if piece:
                parts.append(piece)
    return parts

def _dedupe_by_id(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    seen = set()
    out: List[Dict[str, Any]] = []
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

    steps_agg: List[str] = []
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
    lines: List[str] = []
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

def get_traceability_cloud(node_id: str, neo4j_creds: dict, database: str = "neo4j") -> Tuple[Dict[str, Any], str]:
    driver = get_driver(neo4j_creds)

    try:
        with driver.session(database=database) as session:
            # Try exact/partial first
            buckets = session.execute_read(_fetch_subgraph, node_id)
            need_epic = not buckets.get("epics")
            need_tests = not buckets.get("testcases")

            # If nothing meaningful, try to resolve a seed
            if need_epic and need_tests:
                seed = session.execute_read(_fetch_seed_minimal, node_id)
                if not seed:
                    # Full-text fallback with the raw query (free text)
                    seed = session.execute_read(_fetch_seed_fulltext, node_id)
                    if seed:
                        node_id = seed["id"]
                        buckets = session.execute_read(_fetch_subgraph, node_id)
                        need_epic = not buckets.get("epics")
                        need_tests = not buckets.get("testcases")

            # Augment using rules depending on seed type
            seed2 = session.execute_read(_fetch_seed_minimal, node_id)
            if seed2:
                stype = (seed2.get("type") or "").lower()
                slabels = [s.lower() for s in seed2.get("labels", [])]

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

            # Include seed in bucket + generic parents if needed
            seed = session.execute_read(_fetch_seed_minimal, node_id)
            if seed:
                sid = seed.get("id")
                sname = seed.get("name") or sid
                stype = (seed.get("type") or "").lower()
                slabels = [s.lower() for s in seed.get("labels", [])]

                if stype == "userstory" or "userstory" in slabels:
                    buckets["userstories"] = _dedupe_by_id((buckets.get("userstories") or []) + [{"id": sid, "name": sname}])
                    if not buckets.get("epics"):
                        parents = session.execute_read(_fetch_parents_generic, node_id)
                        if parents:
                            buckets["epics"] = _dedupe_by_id((buckets.get("epics") or []) + parents)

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

                elif stype == "defect" or "defect" in slabels:
                    buckets["defects"] = _dedupe_by_id((buckets.get("defects") or []) + [{"id": sid, "name": sname}])

                elif sid == "UNCATEGORIZED" or stype == "requirement" or "requirement" in slabels or stype == "epic" or "epic" in slabels:
                    buckets["epics"] = _dedupe_by_id((buckets.get("epics") or []) + [{"id": sid, "name": sname}])

                else:
                    # Default bucket as user story-like seed
                    buckets["userstories"] = _dedupe_by_id((buckets.get("userstories") or []) + [{"id": sid, "name": sname}])

    except Exception as e:
        print(f"❌ Neo4j error: {e}")
        raise

    trace = _build_trace_from_buckets(buckets)
    context = _format_context(trace)
    return trace, context

def get_traceability_cloud_payload(node_id: str, neo4j_creds: dict, database: str = "neo4j") -> Dict[str, Any]:
    trace, context = get_traceability_cloud(node_id, neo4j_creds, database=database)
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
    return {"graph": trace, "graph_context": context}

# ============================================================
# CLI
# ============================================================
if __name__ == "__main__":
    # Keep your repo-relative import path for credentials
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'ingestion')))
    try:
        from setup_credentials_postgres import get_postgres_connection, get_credentials
    except Exception as e:
        print("⚠️ Could not import credential helpers. Ensure repo structure is intact.")
        raise

    conn = get_postgres_connection()
    neo4j_creds = get_credentials(conn, "neo4j")

    # Accept optional database name as env or default to 'neo4j'
    db_name = os.environ.get("NEO4J_DATABASE", "neo4j")

    # Node id or free-text query
    node_id = sys.argv[1] if len(sys.argv) > 1 else input("Enter node ID or query: ").strip()

    print("\n== TRACEABILITY ==")
    payload = get_traceability_cloud_payload(node_id, neo4j_creds, database=db_name)

    import pprint
    pprint.pprint(payload)

    print("\nGRAPH_CONTEXT:\n")
    print(payload["graph_context"])
