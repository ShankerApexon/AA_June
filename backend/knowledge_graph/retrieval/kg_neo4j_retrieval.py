# -*- coding: utf-8 -*-
"""
KG Retrieval (Neo4j)
- Returns a structured UI bundle with all required fields and relationships:
  epic{id,name,description},
  features[{id,name,description}],
  user_stories[{id,name,description,feature_id}],
  test_cases[{id,name,description,test_steps,expected_result,story_id}],
  defects[{id,name,description,lined_workitem,attributes{severity,status}}]

- AUTH-prefixed re-ID + reference rewrites (feature_id, story_id, lined_workitem).
- HTML entities unescaped in all names/descriptions and test steps/results.
- Deduplicates entities discovered through multiple graph paths.
- No FastAPI/router code. CLI prints only the dict.

Notes:
- Pure-Cypher (no APOC).
- Avoids querying non-existent 'keywords' to reduce warnings.
- 'test_steps'/'expected_result' are probed via keys() guards; Neo4j may still warn if the properties
  aren't present globally (safe to ignore).
"""

from __future__ import annotations
from typing import Dict, List, Any, Optional
from neo4j import GraphDatabase
from neo4j.exceptions import ServiceUnavailable, SessionExpired, Neo4jError
import sys
import os
import html
import json

# ============================================================
# GLOBAL DRIVER (Singleton) + Resiliency
# ============================================================

_driver = None

def _reset_driver():
    """Close and clear the global driver (used on defunct connection retry)."""
    global _driver
    try:
        if _driver is not None:
            _driver.close()
    except Exception:
        pass
    _driver = None

def get_driver(neo4j_creds: dict):
    """
    Returns a global singleton driver with hardened settings.
    Reuses if already initialized.
    """
    global _driver
    if _driver is None:
        uri = neo4j_creds["uri"]    # e.g., bolt://host:7687  (or neo4j:// for routing)
        user = neo4j_creds["user"]
        pwd  = neo4j_creds["password"]
        print(f"🔗 Connecting to Neo4j at {uri}...")
        # NOTE: The following kwargs are safe across neo4j-driver 4.x/5.x
        _driver = GraphDatabase.driver(
            uri,
            auth=(user, pwd),
            max_connection_lifetime=120,  # seconds; keep lower than LB idle timeout
            max_connection_pool_size=50,
            connection_timeout=15.0,
        )
        # Verify once to fail fast if creds/URI are wrong
        _driver.verify_connectivity()
        print("✓ Connected to Neo4j")
    return _driver

# ============================================================
# CYPHER QUERIES
# ============================================================

# Conservative predicate (no 'keywords' to avoid noisy warnings)
SEED_PREDICATE = """
(toString(seed.id) = toString($node_id))
OR (toLower(trim(seed.name)) = toLower(trim($node_id)))
OR (toLower(seed.name) CONTAINS toLower($node_id))
OR (toLower(coalesce(seed.description, '')) CONTAINS toLower($node_id))
"""

# Use a template string (NOT an f-string) and inject the predicate via replace
EPIC_BUNDLE_QUERY_TEMPLATE = """
MATCH (seed)
WHERE {SEED_PREDICATE}
WITH DISTINCT seed

// Resolve epic/requirement root if seed isn't one
OPTIONAL MATCH (e)
WHERE seed = e AND (
  toLower(coalesce(e.type, '')) IN ['epic','requirement']
  OR 'Epic' IN labels(e) OR 'Requirement' IN labels(e)
)

OPTIONAL MATCH (r)-[:HAS_USER_STORY]->(seed)
WHERE (toLower(coalesce(r.type, '')) IN ['epic','requirement']
   OR 'Epic' IN labels(r) OR 'Requirement' IN labels(r))

OPTIONAL MATCH (s_tc)-[:HAS_TEST_CASE]->(seed)
OPTIONAL MATCH (r2)-[:HAS_USER_STORY]->(s_tc)
WHERE (toLower(coalesce(r2.type, '')) IN ['epic','requirement']
   OR 'Epic' IN labels(r2) OR 'Requirement' IN labels(r2))

OPTIONAL MATCH (t_def)-[:HAS_DEFECT]->(seed)
OPTIONAL MATCH (s_tc2)-[:HAS_TEST_CASE]->(t_def)
OPTIONAL MATCH (r3)-[:HAS_USER_STORY]->(s_tc2)
WHERE (toLower(coalesce(r3.type, '')) IN ['epic','requirement']
   OR 'Epic' IN labels(r3) OR 'Requirement' IN labels(r3))

WITH coalesce(e, r, r2, r3, seed) AS epic

// Features directly under epic
OPTIONAL MATCH (epic)-[:HAS_FEATURE]->(f)
WITH epic, collect(DISTINCT f) AS f_list

// Stories directly under epic
OPTIONAL MATCH (epic)-[:HAS_USER_STORY]->(us_from_epic)
WITH epic, f_list, collect(DISTINCT us_from_epic) AS us_from_epic_list

// Stories under each feature
UNWIND f_list AS fx
OPTIONAL MATCH (fx)-[:HAS_USER_STORY]->(us_from_feat)
WITH epic, f_list, us_from_epic_list, collect(DISTINCT us_from_feat) AS us_from_feat_list

// Combine story lists
WITH epic, f_list, us_from_epic_list + us_from_feat_list AS us_list

// Deduplicate & compact stories
UNWIND us_list AS us
WITH epic, f_list, collect(DISTINCT us) AS userstories

// Build story-feature pairs for feature_id (if any)
UNWIND userstories AS us
OPTIONAL MATCH (f2)-[:HAS_USER_STORY]->(us)
WITH epic, f_list, userstories, collect(DISTINCT {us: us, f: f2}) AS us_pairs

// Test cases and their owning story
UNWIND userstories AS us2
OPTIONAL MATCH (us2)-[:HAS_TEST_CASE]->(tc)
WITH epic, f_list, userstories, us_pairs, collect(DISTINCT {tc: tc, us: us2}) AS tc_pairs

// Defects attached to those test cases
UNWIND tc_pairs AS p
WITH epic, f_list, userstories, us_pairs, tc_pairs, p, p.tc AS tc
OPTIONAL MATCH (tc)-[:HAS_DEFECT]->(d)
WITH epic, f_list, userstories, us_pairs, tc_pairs, collect(DISTINCT {d: d, tc: tc}) AS defect_pairs

RETURN
  epic{ .id, .name, .description } AS epic,
  [x IN f_list WHERE x IS NOT NULL |
    x{ .id, .name, .description }
  ] AS features,
  [up IN us_pairs |
    {
      id: up.us.id,
      name: coalesce(up.us.name, up.us.id),
      description: coalesce(up.us.description, ''),
      feature_id: CASE WHEN up.f IS NULL THEN null ELSE up.f.id END
    }
  ] AS userstories,
  [p IN tc_pairs WHERE p.tc IS NOT NULL |
    {
      id: p.tc.id,
      name: coalesce(p.tc.name, p.tc.id),
      description: coalesce(p.tc.description, ''),
      test_steps: CASE
        WHEN 'test_steps' IN keys(p.tc) THEN p.tc['test_steps']
        WHEN 'attr_test_steps' IN keys(p.tc) THEN p.tc['attr_test_steps']
        WHEN (p.tc.attributes IS NOT NULL AND p.tc.attributes.test_steps IS NOT NULL) THEN p.tc.attributes.test_steps
        ELSE []
      END,
      expected_result: CASE
        WHEN 'expected_result' IN keys(p.tc) THEN p.tc['expected_result']
        WHEN 'attr_expected_result' IN keys(p.tc) THEN p.tc['attr_expected_result']
        WHEN (p.tc.attributes IS NOT NULL AND p.tc.attributes.expected_result IS NOT NULL) THEN p.tc.attributes.expected_result
        ELSE []
      END,
      story_id: p.us.id
    }
  ] AS testcases,
  [dp IN defect_pairs WHERE dp.d IS NOT NULL |
    {
      id: dp.d.id,
      name: coalesce(dp.d.name, dp.d.id),
      description: coalesce(dp.d.description, ''),
      lined_workitem: dp.tc.id
    }
  ] AS defects
"""

EPIC_BUNDLE_QUERY = EPIC_BUNDLE_QUERY_TEMPLATE.replace("{SEED_PREDICATE}", SEED_PREDICATE)

# ============================================================
# HELPERS
# ============================================================

def _normalize_steps(val) -> List[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    out = []
    for line in str(val).replace("\r", "").split("\n"):
        line = line.strip()
        if line:
            out.append(line)
    return out

def _normalize_list(val) -> List[str]:
    if not val:
        return []
    if isinstance(val, list):
        return [str(x).strip() for x in val if str(x).strip()]
    out = []
    for line in str(val).replace("\r", "").split("\n"):
        line = line.strip()
        if line:
            out.append(line)
    return out

def _unescape_text(s: Optional[str]) -> str:
    return html.unescape(s or "")

def _merge_user_stories(stories: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge duplicate stories by id, prefer non-null feature_id and non-empty description."""
    acc: Dict[str, Dict[str, Any]] = {}
    for s in stories:
        k = s.get("id")
        if not k:
            continue
        prev = acc.get(k)
        if not prev:
            acc[k] = s
            continue
        if not prev.get("feature_id") and s.get("feature_id"):
            prev["feature_id"] = s["feature_id"]
        if not prev.get("description") and s.get("description"):
            prev["description"] = s["description"]
    return list(acc.values())

def _merge_test_cases(tcs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge duplicate test cases by id, choose a single story_id (min), merge steps/results, prefer non-empty description."""
    acc: Dict[str, Dict[str, Any]] = {}
    for t in tcs:
        k = t.get("id")
        if not k:
            continue
        prev = acc.get(k)
        if not prev:
            acc[k] = t
            continue
        sid = t.get("story_id")
        if sid and (not prev.get("story_id") or sid < prev["story_id"]):
            prev["story_id"] = sid
        if not prev.get("description") and t.get("description"):
            prev["description"] = t["description"]
        # merge steps
        prev_steps = prev.get("test_steps", []) or []
        for step in t.get("test_steps", []) or []:
            if step not in prev_steps:
                prev_steps.append(step)
        prev["test_steps"] = prev_steps
        # merge expected_result
        prev_er = prev.get("expected_result", []) or []
        for er in t.get("expected_result", []) or []:
            if er not in prev_er:
                prev_er.append(er)
        prev["expected_result"] = prev_er
    return list(acc.values())

def _merge_defects(defs: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Merge duplicate defects by id, pick a single lined_workitem (min), prefer non-empty description, keep severity/status."""
    acc: Dict[str, Dict[str, Any]] = {}
    for d in defs:
        k = d.get("id")
        if not k:
            continue
        prev = acc.get(k)
        if not prev:
            acc[k] = d
            continue
        lw = d.get("lined_workitem")
        if lw and (not prev.get("lined_workitem") or lw < prev["lined_workitem"]):
            prev["lined_workitem"] = lw
        if not prev.get("description") and d.get("description"):
            prev["description"] = d["description"]
        prev_attrs = prev.get("attributes", {})
        attrs = d.get("attributes", {})
        for k2 in ("severity", "status"):
            if k2 in attrs and k2 not in prev_attrs:
                prev_attrs[k2] = attrs[k2]
        prev["attributes"] = prev_attrs
    return list(acc.values())

def _apply_auth_ids(bundle: dict, prefix: str = "AUTH") -> dict:
    """
    Remap ids to FEAT/US/TC/DEF-AUTH-### and rewrite references:
      - user_stories[*].feature_id -> FEAT-AUTH-###
      - test_cases[*].story_id -> US-AUTH-###
      - defects[*].lined_workitem -> TC-AUTH-###
    Also include defect attributes without 'type' (keep severity/status only).
    """
    out = {
        "epic": bundle.get("epic"),
        "features": bundle.get("features") or [],
        "user_stories": bundle.get("user_stories") or [],
        "test_cases": bundle.get("test_cases") or [],
        "defects": bundle.get("defects") or [],
    }

    # Stable ordering by name for deterministic numbering
    feats = sorted(out["features"], key=lambda x: (x.get("name") or "").lower())
    stories = sorted(out["user_stories"], key=lambda x: (x.get("name") or "").lower())
    tcs = sorted(out["test_cases"], key=lambda x: (x.get("name") or "").lower())
    defs = sorted(out["defects"], key=lambda x: (x.get("name") or "").lower())

    fmap, smap, tcmap, dmap = {}, {}, {}, {}

    def mkid(kind: str, i: int) -> str:
        return f"{kind}-{prefix}-{i:03d}"

    for i, f in enumerate(feats, start=1):
        fmap[f["id"]] = mkid("FEAT", i)
    for i, s in enumerate(stories, start=1):
        smap[s["id"]] = mkid("US", i)
    for i, t in enumerate(tcs, start=1):
        tcmap[t["id"]] = mkid("TC", i)
    for i, d in enumerate(defs, start=1):
        dmap[d["id"]] = mkid("DEF", i)

    # Apply feature ids
    out["features"] = [{**f, "id": fmap.get(f["id"], f["id"])} for f in feats]

    # Apply user story ids
    out["user_stories"] = [{**s, "id": smap.get(s["id"], s["id"])} for s in stories]

    # Apply test case ids and rewrite story_id
    new_tcs = []
    for t in tcs:
        new_t = dict(t)
        new_t["id"] = tcmap.get(t["id"], t["id"])
        if t.get("story_id"):
            new_t["story_id"] = smap.get(t["story_id"], t["story_id"])
        new_tcs.append(new_t)
    out["test_cases"] = new_tcs

    # Apply defect ids and rewrite lined_workitem; add attributes (no 'type')
    new_defs = []
    for d in defs:
        new_d = dict(d)
        new_d["id"] = dmap.get(d["id"], d["id"])
        if d.get("lined_workitem"):
            new_d["lined_workitem"] = tcmap.get(d["lined_workitem"], d["lined_workitem"])
        attrs = dict(new_d.get("attributes") or {})
        if "type" in attrs:
            del attrs["type"]
        attrs.setdefault("severity", attrs.get("severity", "Medium"))
        attrs.setdefault("status", attrs.get("status", "Open"))
        new_d["attributes"] = attrs
        new_defs.append(new_d)
    out["defects"] = new_defs

    # Rewrite user_story.feature_id to remapped FEAT ids (if present)
    for s in out["user_stories"]:
        fid = s.get("feature_id")
        if fid:
            s["feature_id"] = fmap.get(fid, fid)

    return out

def _fetch_features_by_ids(session, ids: List[str]) -> List[Dict[str, Any]]:
    if not ids:
        return []
    q = """
    MATCH (f)
    WHERE f.id IN $ids
    RETURN f.id AS id, coalesce(f.name, f.id) AS name, coalesce(f.description, '') AS description
    """
    rows = session.run(q, ids=ids).data()
    out = [{"id": r["id"], "name": r["name"], "description": r["description"]} for r in rows]
    # Unescape here for consistency
    for f in out:
        f["name"] = _unescape_text(f["name"])
        f["description"] = _unescape_text(f["description"])
    return out

# ============================================================
# PUBLIC: Epic bundle (UI-ready) with defunct-connection retry
# ============================================================

def get_epic_bundle(node_id: str, neo4j_creds: dict, database: str = "neo4j") -> Dict[str, Any]:
    """
    Returns UI-ready dictionary with all descriptions + relationship fields:
      - epic: {id,name,description}
      - features: [{id,name,description}]
      - user_stories: [{id,name,description,feature_id}]
      - test_cases: [{id,name,description,test_steps,expected_result,story_id}]
      - defects: [{id,name,description,lined_workitem,attributes{severity,status}}]
    IDs are remapped to FEAT/US/TC/DEF-AUTH-### and references updated.

    Retries once by resetting the driver if the connection is defunct/closed.
    """
    def _is_transient_conn_error(exc: Exception) -> bool:
        msg = (str(exc) or "").lower()
        return (
            isinstance(exc, (ServiceUnavailable, SessionExpired, Neo4jError, OSError, ConnectionResetError))
            and ("defunct" in msg or "closed by the remote host" in msg or "reset" in msg)
        )

    for attempt in range(2):  # try once; on failure due to defunct socket, reset and retry
        try:
            driver = get_driver(neo4j_creds)
            with driver.session(database=database) as session:
                rec = session.run(EPIC_BUNDLE_QUERY, node_id=node_id).single()
                if not rec:
                    return {"epic": None, "features": [], "user_stories": [], "test_cases": [], "defects": []}

                bundle = {
                    "epic": rec.get("epic"),
                    "features": rec.get("features") or [],
                    "user_stories": rec.get("userstories") or [],
                    "test_cases": rec.get("testcases") or [],
                    "defects": rec.get("defects") or []
                }

                # Normalize and unescape steps & expected_result
                for t in bundle["test_cases"]:
                    t["test_steps"] = _normalize_steps(t.get("test_steps"))
                    t["test_steps"] = [_unescape_text(s) for s in t["test_steps"]]

                    t["expected_result"] = _normalize_list(t.get("expected_result"))
                    t["expected_result"] = [_unescape_text(s) for s in t["expected_result"]]

                # Unescape names/descriptions BEFORE mapping (safe to do twice)
                if bundle["epic"]:
                    bundle["epic"]["name"] = _unescape_text(bundle["epic"]["name"])
                    bundle["epic"]["description"] = _unescape_text(bundle["epic"]["description"])
                for arr in ["features", "user_stories", "test_cases", "defects"]:
                    for item in bundle[arr]:
                        if "name" in item:
                            item["name"] = _unescape_text(item["name"])
                        if "description" in item:
                            item["description"] = _unescape_text(item["description"])

                # Ensure features include any feature_id referenced by stories (even if not directly under epic)
                have = {f["id"] for f in bundle["features"]}
                needed = {s["feature_id"] for s in bundle["user_stories"] if s.get("feature_id")}
                missing = list(needed - have)
                if missing:
                    extra = _fetch_features_by_ids(session, missing)
                    bundle["features"].extend(extra)
                    # Dedupe features by id
                    uniq = {}
                    for f in bundle["features"]:
                        uniq[f["id"]] = f
                    bundle["features"] = list(uniq.values())

                # Ensure defect attributes shell exists (we'll keep only severity/status after mapping)
                for d in bundle["defects"]:
                    d.setdefault("attributes", {})

                # AUTH id mapping + reference rewriting
                bundle = _apply_auth_ids(bundle, prefix="AUTH")

                # Deduplicate by id (after mapping) and reconcile references
                bundle["user_stories"] = _merge_user_stories(bundle["user_stories"])
                bundle["test_cases"]  = _merge_test_cases(bundle["test_cases"])
                bundle["defects"]     = _merge_defects(bundle["defects"])

                # Optional: sort for stable output (by id)
                for k in ["features", "user_stories", "test_cases", "defects"]:
                    bundle[k] = sorted(bundle[k], key=lambda x: x.get("id", ""))

                return bundle

        except Exception as e:
            if attempt == 0 and _is_transient_conn_error(e):
                # Close and recreate the driver, then retry once on fresh connection
                _reset_driver()
                continue
            raise

# ============================================================
# CLI — print ONLY DICT (no text)
# ============================================================

if __name__ == "__main__":
    # Read creds via your existing helpers
    sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..', 'ingestion')))
    from setup_credentials_postgres import get_postgres_connection, get_credentials

    conn = get_postgres_connection()
    neo4j_creds = get_credentials(conn, "neo4j")

    node_id = sys.argv[1] if len(sys.argv) > 1 else input("Enter node ID or query: ").strip()

    out = get_epic_bundle(node_id, neo4j_creds)

    print(json.dumps(out, indent=2))