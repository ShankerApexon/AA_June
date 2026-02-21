#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Build Knowledge Graph from Jira CSV (All fields)
------------------------------------------------
Output JSON schema:

{
  "metadata": {
    "generated_by": "build_kg_from_jira_csv.py",
    "node_count": N,
    "edge_count": M,
    "graph_style": "epic_feature_story_testcase_defect"
  },
  "nodes": [
    {
      "id": "CAD-123",
      "name": "As a user, I want ...",
      "type": "UserStory",  // Epic | Feature | UserStory | TestCase | Defect
      "description": "...",
      "attributes": {
        "owner": "assignee or reporter",
        "status": "To Do",
        "priority": "High",
        "labels": ["foo","bar"],

        // For UserStory
        "acceptance_criteria": ["Given... When... Then...", "- bullet ..."],

        // For TestCase
        "belongs_to_user_story": "CAD-9",
        "test_steps": ["Step 1 ...", "Step 2 ..."],

        // For Epic
        "epic_name": "My Epic"
      }
    }
  ],
  "edges": [
    {"source":"EPIC-1","relationship":"HAS_FEATURE","target":"FEAT-1","attributes":{}},
    {"source":"FEAT-1","relationship":"HAS_USER_STORY","target":"CAD-123","attributes":{}},
    {"source":"CAD-123","relationship":"HAS_TEST_CASE","target":"TC-456","attributes":{}},
    {"source":"TC-456","relationship":"HAS_DEFECT","target":"BUG-789","attributes":{}}
  ]
}
"""

import os
import re
import json
import argparse
import itertools
import pandas as pd

ISSUEKEY_RE = re.compile(r"\b[A-Z][A-Z0-9]+-\d+\b")

# -----------------------------
# Column helpers
# -----------------------------
def find_col(df, candidates):
    """
    Find a column in df by trying multiple candidate names, case-insensitive and
    forgiving about spaces/slashes.
    """
    cols_lower = {c.lower(): c for c in df.columns}
    for cand in candidates:
        if cand.lower() in cols_lower:
            return cols_lower[cand.lower()]
    # Normalize spaces and slashes
    norm = {re.sub(r'[\s/]+', '', c.lower()): c for c in df.columns}
    for cand in candidates:
        key = re.sub(r'[\s/]+', '', cand.lower())
        if key in norm:
            return norm[key]
    return None

def normalize_text(x):
    if pd.isna(x):
        return ""
    return str(x).strip()

def as_list_from_cell(val):
    s = normalize_text(val)
    if not s:
        return []
    # Split by comma/semicolon
    parts = re.split(r"[;,]", s)
    return [p.strip() for p in parts if p.strip()]

def collect_labels(df: pd.DataFrame):
    """
    Merge Labels, Labels.1, Labels.2, ... into one synthetic column __LABELS_COMBINED__
    """
    label_cols = [c for c in df.columns if c == "Labels" or c.startswith("Labels.")]
    if not label_cols:
        return None, []
    def row_to_labels(row):
        vals = []
        for c in label_cols:
            v = str(row.get(c, "") or "").strip()
            if v:
                vals.append(v)
        return ", ".join(sorted(set(vals)))
    df["__LABELS_COMBINED__"] = df.apply(row_to_labels, axis=1)
    return "__LABELS_COMBINED__", label_cols

def collect_linked_issues(df: pd.DataFrame):
    """
    Merge all 'Linked Issues' and granular 'Inward/Outward issue link (...)' columns
    into one synthetic column __LINKED_COMBINED__ (just the issue keys).
    """
    link_cols = [c for c in df.columns
                 if c.lower().startswith("linked issues")
                 or c.startswith("Inward issue link (")
                 or c.startswith("Outward issue link (")]
    def row_to_keys(row):
        keys = set()
        for c in link_cols:
            val = str(row.get(c, "") or "")
            if not val:
                continue
            keys.update(ISSUEKEY_RE.findall(val))
        return ", ".join(sorted(keys))
    df["__LINKED_COMBINED__"] = df.apply(row_to_keys, axis=1)
    return "__LINKED_COMBINED__", link_cols

# -----------------------------
# Parsing helpers
# -----------------------------
def parse_acceptance_criteria(desc: str):
    if not desc:
        return []
    lines = desc.splitlines()
    out = []
    for ln in lines:
        s = ln.strip()
        low = s.lower()
        if low.startswith(("acceptance criteria", "ac:")):
            continue
        if s.startswith(("-", "*", "•")) or s.startswith(("Given", "When", "Then")):
            out.append(s)
    return out[:20]

def parse_test_steps(desc: str):
    if not desc:
        return []
    lines = desc.splitlines()
    out = []
    inside_steps = False
    for ln in lines:
        s = ln.strip()
        low = s.lower()
        if "test steps" in low:
            inside_steps = True
            continue
        if inside_steps:
            if not s:
                # blank line ends explicit test steps block
                break
            if s.startswith(("-", "*", "•")) or re.match(r"^\d+[\.\)]\s*", s):
                out.append(s)
        # also collect common patterns even if no heading
        if s.startswith(("Step", "Given", "When", "Then", "•", "-", "*")):
            out.append(s)
    # Deduplicate while preserving order
    seen = set()
    dedup = []
    for t in out:
        if t not in seen:
            seen.add(t)
            dedup.append(t)
    return dedup[:50]

def classify_issue_type(issue_type: str, extra_test_types=None):
    t = (issue_type or "").strip().lower()
    extra_test_types = extra_test_types or []
    if t == "epic": return "Epic"
    if t in ("feature", "capability"): return "Feature"
    if t in ("story", "user story", "user-story", "task"): return "UserStory"
    if t in ("bug", "defect"): return "Defect"
    if t in ("sub-task", "subtask"): return "SubTask"
    test_aliases = {"test", "test case", "testcase", "qa test", "test scenario"}
    test_aliases.update({x.strip().lower() for x in extra_test_types})
    if t in test_aliases: return "TestCase"
    return "Other"

# -----------------------------
# Graph builder
# -----------------------------
def build_graph_from_csv(
    csv_path: str,
    out_path: str = None,
    extra_test_types=None,
    enable_inferred=False,
    enable_mentions=True,
    enable_label_edges=False,
    enable_sprint_edges=False,
    enable_component_edges=False,
    enable_fixversion_edges=False,
    max_infer_edges=20000,
):
    if not os.path.isfile(csv_path):
        raise SystemExit(f"CSV not found: {csv_path}")

    df = pd.read_csv(csv_path, encoding="utf-8-sig")

    # Core columns
    COL_KEY         = find_col(df, ["Issue key", "Key", "Issue Key"])
    COL_SUMMARY     = find_col(df, ["Summary"])
    COL_TYPE        = find_col(df, ["Issue Type", "Type", "Issue type"])
    COL_DESCRIPTION = find_col(df, ["Description"])
    COL_STATUS      = find_col(df, ["Status"])
    COL_ASSIGNEE    = find_col(df, ["Assignee"])
    COL_REPORTER    = find_col(df, ["Reporter"])
    COL_PRIORITY    = find_col(df, ["Priority"])

    # Hierarchy
    COL_PARENT      = find_col(df, ["Parent key", "Parent", "Parent Issue Key"])
    COL_EPIC_LINK   = find_col(df, ["Epic Link", "Parent Epic", "Epic/Theme", "Epic Link (Parent)"])
    COL_EPIC_NAME   = find_col(df, ["Epic Name", "Custom field (Epic Name)"])

    # Metadata
    COL_SPRINT      = find_col(df, ["Sprint"])
    COL_COMPONENTS  = find_col(df, ["Component/s", "Components"])
    COL_FIXVERS     = find_col(df, ["Fix Version/s", "Fix Versions"])

    # Aggregated helpers
    COL_LABELS, label_cols       = collect_labels(df)
    COL_LINKED, link_cols        = collect_linked_issues(df)

    # Required minimal
    missing = [n for n, v in {"Issue key": COL_KEY, "Summary": COL_SUMMARY, "Issue Type": COL_TYPE}.items() if v is None]
    if missing:
        raise SystemExit(f"Missing required columns: {', '.join(missing)}")

    # Normalize key columns
    for col in [COL_DESCRIPTION, COL_STATUS, COL_ASSIGNEE, COL_REPORTER, COL_PRIORITY,
                COL_PARENT, COL_EPIC_LINK, COL_EPIC_NAME, COL_LABELS, COL_LINKED,
                COL_SPRINT, COL_COMPONENTS, COL_FIXVERS]:
        if col and col in df.columns:
            df[col] = df[col].apply(normalize_text)

    df[COL_KEY] = df[COL_KEY].apply(normalize_text)
    df[COL_SUMMARY] = df[COL_SUMMARY].apply(normalize_text)
    df[COL_TYPE] = df[COL_TYPE].apply(normalize_text)

    # Build index of issues
    index = {}       # key -> dict
    order_keys = []  # preserve CSV order

    for _, r in df.iterrows():
        key = r[COL_KEY]
        itype_raw = r[COL_TYPE]
        klass = classify_issue_type(itype_raw, extra_test_types=extra_test_types)

        summary = r[COL_SUMMARY]
        descr = r.get(COL_DESCRIPTION, "") if COL_DESCRIPTION else ""
        status = r.get(COL_STATUS, "") if COL_STATUS else ""
        assignee = r.get(COL_ASSIGNEE, "") if COL_ASSIGNEE else ""
        reporter = r.get(COL_REPORTER, "") if COL_REPORTER else ""
        priority = r.get(COL_PRIORITY, "") if COL_PRIORITY else ""

        parent = r.get(COL_PARENT, "") if COL_PARENT else ""
        epic_link = r.get(COL_EPIC_LINK, "") if COL_EPIC_LINK else ""
        epic_name = r.get(COL_EPIC_NAME, "") if COL_EPIC_NAME else ""

        labels_combined = r.get(COL_LABELS, "") if COL_LABELS else ""
        labels = as_list_from_cell(labels_combined) if labels_combined else []

        linked_raw = r.get(COL_LINKED, "") if COL_LINKED else ""

        sprint_vals = as_list_from_cell(r.get(COL_SPRINT, "")) if COL_SPRINT else []
        components = as_list_from_cell(r.get(COL_COMPONENTS, "")) if COL_COMPONENTS else []
        fixvers    = as_list_from_cell(r.get(COL_FIXVERS, "")) if COL_FIXVERS else []

        index[key] = {
            "type": klass,
            "type_raw": itype_raw,
            "summary": summary,
            "description": descr,
            "status": status,
            "owner": assignee or reporter,
            "priority": priority,
            "parent": parent,
            "epic_link": epic_link,
            "epic_name": epic_name,
            "labels": labels,
            "linked_raw": linked_raw,
            "sprints": sprint_vals,
            "components": components,
            "fix_versions": fixvers,
        }
        order_keys.append(key)

    # Build nodes
    nodes = []
    for k in order_keys:
        m = index[k]
        node = {
            "id": k,
            "name": m["summary"],
            "type": m["type"],
            "description": m["description"],
            "attributes": {
                "owner": m["owner"],
                "status": m["status"],
                "priority": m["priority"],
            }
        }
        if m["labels"]:
            node["attributes"]["labels"] = m["labels"]
        if m["type"] == "UserStory":
            ac = parse_acceptance_criteria(m["description"])
            if ac:
                node["attributes"]["acceptance_criteria"] = ac
        if m["type"] == "TestCase":
            node["attributes"]["belongs_to_user_story"] = m.get("parent", "")
            node["attributes"]["test_steps"] = parse_test_steps(m["description"])
        if m["type"] == "Epic" and m.get("epic_name"):
            node["attributes"]["epic_name"] = m["epic_name"]
        nodes.append(node)

    # Build edges
    edges = []
    seen = set()
    def add_edge(a, rel, b):
        if not a or not b or a == b:
            return
        tup = (a, rel, b)
        if tup in seen:
            return
        seen.add(tup)
        edges.append({"source": a, "relationship": rel, "target": b, "attributes": {}})

    # 1) Epic/Feature/Story via Parent / Epic Link
    for k, m in index.items():
        ctype = m["type"]
        parent = m.get("parent", "")
        epic_link = m.get("epic_link", "")
        # Feature under Epic:
        if ctype == "Feature":
            # Prefer Parent if parent is Epic
            if parent and parent in index and index[parent]["type"] == "Epic":
                add_edge(parent, "HAS_FEATURE", k)
            # Also accept Epic Link if provided
            elif epic_link:
                # Epic Link may be Epic key or name; link by key if exists
                ep = epic_link if epic_link in index else epic_link
                add_edge(ep, "HAS_FEATURE", k)

        # Story under Feature or Epic:
        if ctype == "UserStory":
            if parent and parent in index and index[parent]["type"] in ("Feature", "Epic"):
                add_edge(parent, "HAS_USER_STORY", k)
            elif epic_link:
                ep = epic_link if epic_link in index else epic_link
                add_edge(ep, "HAS_USER_STORY", k)

    # 2) TestCase under Story via Parent
    for k, m in index.items():
        if m["type"] == "TestCase":
            p = m.get("parent", "")
            if p and p in index and index[p]["type"] == "UserStory":
                add_edge(p, "HAS_TEST_CASE", k)

    # 3) Linked Issues edges
    #    - TestCase -> Defect
    #    - Story <-> TestCase (modeled as Story -> TestCase)
    for k, m in index.items():
        linked = set(ISSUEKEY_RE.findall(m.get("linked_raw", "") or ""))
        if not linked:
            continue
        ctype = m["type"]
        for other in linked:
            if other not in index:
                continue
            otype = index[other]["type"]
            # TestCase -> Defect
            if ctype == "TestCase" and otype == "Defect":
                add_edge(k, "HAS_DEFECT", other)
            # Story -> TestCase
            if ctype == "TestCase" and otype == "UserStory":
                add_edge(other, "HAS_TEST_CASE", k)
            if ctype == "UserStory" and otype == "TestCase":
                add_edge(k, "HAS_TEST_CASE", other)

    # 4) Description mentions ("Related to: CAD-XX") => build edges too
    for k, m in index.items():
        ctype = m["type"]
        desc = m.get("description", "") or ""
        mentions = set(ISSUEKEY_RE.findall(desc))
        if not mentions:
            continue
        # If TestCase mentions a UserStory, link as Story -> TestCase
        if ctype == "TestCase":
            for other in mentions:
                if other in index and index[other]["type"] == "UserStory":
                    add_edge(other, "HAS_TEST_CASE", k)
        # If TestCase mentions a Defect, link TestCase -> Defect
        if ctype == "TestCase":
            for other in mentions:
                if other in index and index[other]["type"] == "Defect":
                    add_edge(k, "HAS_DEFECT", other)

    # 5) Optional inferred edges
    if enable_inferred:
        infer_edges = 0

        # SAME_SPRINT
        if enable_sprint_edges:
            by_sprint = {}
            for k in order_keys:
                for sp in index[k]["sprints"]:
                    by_sprint.setdefault(sp, []).append(k)
            for sp, keys in by_sprint.items():
                if len(keys) < 2: continue
                for a, b in itertools.combinations(keys, 2):
                    if infer_edges >= max_infer_edges: break
                    add_edge(a, "SAME_SPRINT", b)
                    add_edge(b, "SAME_SPRINT", a)
                    infer_edges += 2

        # SHARES_COMPONENT
        if enable_component_edges:
            by_comp = {}
            for k in order_keys:
                for c in index[k]["components"]:
                    by_comp.setdefault(c, []).append(k)
            for c, keys in by_comp.items():
                if len(keys) < 2: continue
                for a, b in itertools.combinations(keys, 2):
                    if infer_edges >= max_infer_edges: break
                    add_edge(a, "SHARES_COMPONENT", b)
                    add_edge(b, "SHARES_COMPONENT", a)
                    infer_edges += 2

        # SHARES_FIX_VERSION
        if enable_fixversion_edges:
            by_fix = {}
            for k in order_keys:
                for v in index[k]["fix_versions"]:
                    by_fix.setdefault(v, []).append(k)
            for v, keys in by_fix.items():
                if len(keys) < 2: continue
                for a, b in itertools.combinations(keys, 2):
                    if infer_edges >= max_infer_edges: break
                    add_edge(a, "SHARES_FIX_VERSION", b)
                    add_edge(b, "SHARES_FIX_VERSION", a)
                    infer_edges += 2

        # SHARES_LABEL
        if enable_label_edges and COL_LABELS:
            by_label = {}
            for k in order_keys:
                for lb in index[k]["labels"]:
                    by_label.setdefault(lb, []).append(k)
            for lb, keys in by_label.items():
                if len(keys) < 2: continue
                for a, b in itertools.combinations(keys, 2):
                    if infer_edges >= max_infer_edges: break
                    add_edge(a, "SHARES_LABEL", b)
                    add_edge(b, "SHARES_LABEL", a)
                    infer_edges += 2

        # MENTIONS (generic)
        if enable_mentions:
            for k, m in index.items():
                blob = (m.get("summary","") + "\n" + m.get("description","")).strip()
                refs = set(ISSUEKEY_RE.findall(blob))
                for other in refs:
                    if other in index and other != k:
                        add_edge(k, "MENTIONS", other)

    # Output
    out_dir = os.path.dirname(csv_path)
    if out_path:
        final = out_path
        os.makedirs(os.path.dirname(final), exist_ok=True)
    else:
        base = os.path.splitext(os.path.basename(csv_path))[0]
        final = os.path.join(out_dir, f"{base}_kg.json")

    graph = {
        "metadata": {
            "generated_by": "build_kg_from_jira_csv.py",
            "node_count": len(nodes),
            "edge_count": len(edges),
            "graph_style": "epic_feature_story_testcase_defect"
        },
        "nodes": nodes,
        "edges": edges
    }

    with open(final, "w", encoding="utf-8") as f:
        json.dump(graph, f, ensure_ascii=False, indent=2)

    # Console summary
    def pct_non_empty(col):
        if col is None or col not in df.columns: return 0.0
        return round(100.0 * df[col].astype(str).map(lambda x: x.strip() != "").mean(), 1)

    print("\n🔎 Column mapping:")
    for k, v in {
        "KEY": COL_KEY, "SUMMARY": COL_SUMMARY, "TYPE": COL_TYPE, "DESCRIPTION": COL_DESCRIPTION,
        "STATUS": COL_STATUS, "ASSIGNEE": COL_ASSIGNEE, "REPORTER": COL_REPORTER, "PRIORITY": COL_PRIORITY,
        "PARENT": COL_PARENT, "EPIC_LINK": COL_EPIC_LINK, "EPIC_NAME": COL_EPIC_NAME,
        "LINKED (synthetic)": COL_LINKED, "LABELS (synthetic)": COL_LABELS,
        "SPRINT": COL_SPRINT, "COMPONENTS": COL_COMPONENTS, "FIX_VERSIONS": COL_FIXVERS
    }.items():
        print(f"  {k:20} = {v}")

    print("\n📊 Availability:")
    print(f"  Parent key              : {pct_non_empty(COL_PARENT)}%")
    print(f"  Epic Link               : {pct_non_empty(COL_EPIC_LINK)}%")
    print(f"  Epic Name               : {pct_non_empty(COL_EPIC_NAME)}%")
    print(f"  Linked columns merged   : {len(link_cols)}")
    print(f"  Labels columns merged   : {len(label_cols)}")
    print(f"  Description non-empty   : {pct_non_empty(COL_DESCRIPTION)}%")
    print(f"  Sprint non-empty        : {pct_non_empty(COL_SPRINT)}%")
    print(f"  Components non-empty    : {pct_non_empty(COL_COMPONENTS)}%")
    print(f"  Fix Versions non-empty  : {pct_non_empty(COL_FIXVERS)}%")

    print("\n✅ DONE. Saved JSON:")
    print(f"   {final}")
    print(f"   Nodes: {len(nodes)}, Edges: {len(edges)}")

    return final

# -----------------------------
# CLI
# -----------------------------
def main():
    ap = argparse.ArgumentParser(description="Build Epic→Feature→UserStory→TestCase→Defect KG JSON from Jira CSV (All fields).")
    ap.add_argument("--csv", required=True, help="Path to Jira CSV (All fields). Prefer forward slashes on Windows.")
    ap.add_argument("--out", help="Output JSON path. Default: <csv_basename>_kg.json")
    ap.add_argument("--extra-test-types", nargs="*", default=[], help='Additional issue types that should be treated as "TestCase" (e.g., "Xray Test","Zephyr Test").')

    # Inference toggles (off by default, enable if you want)
    ap.add_argument("--enable-inferred", action="store_true", help="Enable inferred edges (labels/sprints/components/fixversions/mentions).")
    ap.add_argument("--enable-label-edges", action="store_true", help="Add SHARES_LABEL edges (used only when --enable-inferred).")
    ap.add_argument("--enable-sprint-edges", action="store_true", help="Add SAME_SPRINT edges (used only when --enable-inferred).")
    ap.add_argument("--enable-component-edges", action="store_true", help="Add SHARES_COMPONENT edges (used only when --enable-inferred).")
    ap.add_argument("--enable-fixversion-edges", action="store_true", help="Add SHARES_FIX_VERSION edges (used only when --enable-inferred).")
    ap.add_argument("--no-mentions", action="store_true", help="Disable MENTIONS edges (when --enable-inferred).")
    ap.add_argument("--max-infer-edges", type=int, default=20000, help="Safety cap for inferred edges count.")
    args = ap.parse_args()

    build_graph_from_csv(
        csv_path=args.csv,
        out_path=args.out,
        extra_test_types=args.extra_test_types,
        enable_inferred=args.enable_inferred,
        enable_mentions=(not args.no_mentions),
        enable_label_edges=args.enable_label_edges,
        enable_sprint_edges=args.enable_sprint_edges,
        enable_component_edges=args.enable_component_edges,
        enable_fixversion_edges=args.enable_fixversion_edges,
        max_infer_edges=args.max_infer_edges,
    )

if __name__ == "__main__":
    main()