import requests
from requests.auth import HTTPBasicAuth
import json
import csv

import json
from typing import List, Dict, Tuple
from datetime import datetime
from collections import defaultdict

# from knowledge_graph.ingestion.kg_ChromaDB_UI import process_kg_chroma_pipeline
from knowledge_graph.ingestion.setup_credentials_postgres import get_postgres_connection,get_credentials
from knowledge_graph.ingestion.kg_ChromaDB_UI_azure import process_kg_chroma_pipeline
from knowledge_graph.ingestion.kg_neo4j_UI_azure import ingestion_neo4j
# from knowledge_graph.ingestion.kg_neo4j_UI import ingestion_neo4j
# from kg_ChromaDB_UI import process_kg_chroma_pipeline
# from kg_neo4j_UI import ingestion_neo4j

# =============== CONFIG ==================
# JIRA_DOMAIN = "https://deepak-yadav.atlassian.net"
# EMAIL = "deepak.yadav@apexon.com"      # replace
# API_TOKEN = "ATATT3xFfGF0IiAwlj6aOXKKwuMVBk2amB3242JhyG-NSsMGraUKprA6H7DYgn8_PG2jmoQVGCzL40Uiu1fJ3GKcrCiAURGebutNTVWvR_bZ1ZDLYH8yPLUfEJqux_M4aVJjMjCxz2Mmu8lwPF9_WYEUkes_u5Lv_cjo2PkGDs2OoDvPvgF24Cc=A13F2286"     # replace
# PROJECT_KEY = "AD"
# USER_STORIES_FILE = "user_stories.json"
# DEFECTS_FILE = "defects.json"


def extract_text_from_adf(adf_content: Dict) -> str:
    """Extract plain text from Atlassian Document Format."""
    if not adf_content or 'content' not in adf_content:
        return ""
    
    text_parts = []
    
    def traverse(node):
        if isinstance(node, dict):
            if node.get('type') == 'text':
                text_parts.append(node.get('text', ''))
            elif node.get('type') == 'hardBreak':
                text_parts.append('\n')
            
            if 'content' in node:
                for child in node['content']:
                    traverse(child)
        elif isinstance(node, list):
            for item in node:
                traverse(item)
    
    traverse(adf_content)
    return ''.join(text_parts)


def determine_node_type(issue_summary: str, issue_type: str) -> str:
    """Determine node type from issue summary and type."""
    summary_lower = issue_summary.lower()
    
    if 'requirement' in summary_lower or summary_lower.startswith('r'):
        return 'Requirement'
    elif 'user_story' in summary_lower or 'user story' in summary_lower:
        return 'UserStory'
    elif 'test_case' in summary_lower or 'test case' in summary_lower or summary_lower.startswith('tc'):
        return 'TestCase'
    elif 'defect' in summary_lower or 'bug' in summary_lower or 'defects' in summary_lower:
        return 'Defect'
    
    if issue_type == 'Sub-task':
        return 'Defect'
    
    return 'UserStory'


def create_node_from_issue(issue: Dict, node_type: str = None, parent_id: str = None, child_ids: List[str] = None) -> Dict:
    """Create a knowledge graph node from a Jira issue."""
    fields = issue.get('fields', {})
    key = issue.get('key', '')
    summary = fields.get('summary', '')
    description_adf = fields.get('description', {})
    issue_type = fields.get('issuetype', {}).get('name', '')
    status = fields.get('status', {}).get('name', '')
    created = fields.get('created', '')
    
    description_text = extract_text_from_adf(description_adf)
    
    if node_type is None:
        node_type = determine_node_type(summary, issue_type)
    
    # Set attributes based on node type
    attributes = {}
    
    if node_type == 'Requirement':
        # Requirements have mapped_user_stories
        if child_ids:
            attributes['mapped_user_stories'] = child_ids
    elif node_type == 'UserStory':
        # UserStories have status, type, created
        attributes = {
            'status': status,
            'type': issue_type,
            'created': created
        }
    elif node_type == 'TestCase':
        # TestCases have belongs_to_user_story
        if parent_id:
            attributes['belongs_to_user_story'] = parent_id
    elif node_type == 'Defect':
        # Defects have status, type, created (similar to UserStory)
        attributes = {
            'status': status,
            'type': issue_type,
            'created': created
        }
    
    node = {
        'id': key,
        'name': summary.replace('requirement - ', '')
                      .replace('user_story - ', '')
                      .replace('test_case - ', '')
                      .replace('defects - ', ''),
        'type': node_type,
        'description': description_text,
        'attributes': {}
        # 'attributes': attributes
    }
    
    return node


def determine_relationship(source_type: str, target_type: str) -> str:
    """Determine relationship type between two nodes."""
    relationship_rules = {
        ('Requirement', 'UserStory'): 'HAS_USER_STORY',
        ('UserStory', 'TestCase'): 'HAS_TEST_CASE',
        ('TestCase', 'Defect'): 'HAS_DEFECT',
    }
    
    return relationship_rules.get((source_type, target_type))


def extract_relationships(issues: List[Dict]) -> Tuple[List[Dict], Dict, Dict]:
    """Extract relationships from Jira issue links."""
    edges = []
    issue_type_map = {}
    issue_parents = defaultdict(list)  # Track parent-child relationships
    
    # Build issue type mapping
    for issue in issues:
        key = issue.get('key', '')
        summary = issue.get('fields', {}).get('summary', '')
        jira_type = issue.get('fields', {}).get('issuetype', {}).get('name', '')
        node_type = determine_node_type(summary, jira_type)
        issue_type_map[key] = node_type
    
    # Create edges from issue links and track relationships
    for issue in issues:
        source_key = issue.get('key', '')
        source_type = issue_type_map.get(source_key, 'UserStory')
        issue_links = issue.get('fields', {}).get('issuelinks', [])
        
        for link in issue_links:
            # Handle inward links
            if 'inwardIssue' in link:
                related_issue = link['inwardIssue']
                related_key = related_issue.get('key', '')
                related_type = issue_type_map.get(related_key, 'UserStory')
                
                relationship = determine_relationship(related_type, source_type)
                if relationship:
                    edges.append({
                        'source': related_key,
                        'relationship': relationship,
                        'target': source_key,
                        'attributes': {}
                    })
                    # Track parent for attributes
                    if relationship == 'HAS_TEST_CASE':
                        issue_parents[source_key] = related_key
                    elif relationship == 'HAS_USER_STORY':
                        issue_parents[source_key] = related_key
            
            # Handle outward links
            if 'outwardIssue' in link:
                related_issue = link['outwardIssue']
                related_key = related_issue.get('key', '')
                related_type = issue_type_map.get(related_key, 'UserStory')
                
                relationship = determine_relationship(source_type, related_type)
                if relationship:
                    edges.append({
                        'source': source_key,
                        'relationship': relationship,
                        'target': related_key,
                        'attributes': {}
                    })
                    # Track parent for attributes
                    if relationship == 'HAS_TEST_CASE':
                        issue_parents[related_key] = source_key
                    elif relationship == 'HAS_USER_STORY':
                        issue_parents[related_key] = source_key
    
    return edges, issue_type_map, issue_parents


def map_jira_to_kg(jira_issues: List[Dict]) -> Dict:
    """
    Convert Jira API response to knowledge graph format.
    
    Args:
        jira_issues: List of Jira issues from API response
        
    Returns:
        Knowledge graph dictionary with metadata, nodes, and edges
    """
    # Extract relationships first to get parent-child mappings
    edges, issue_type_map, issue_parents = extract_relationships(jira_issues)
    
    # Build child mappings for Requirements
    issue_children = defaultdict(list)
    for edge in edges:
        if edge['relationship'] == 'HAS_USER_STORY':
            issue_children[edge['source']].append(edge['target'])
    
    # Create nodes with proper attributes
    nodes = []
    for issue in jira_issues:
        key = issue.get('key', '')
        node_type = issue_type_map.get(key)
        parent_id = issue_parents.get(key)
        child_ids = issue_children.get(key, [])
        
        node = create_node_from_issue(issue, node_type, parent_id, child_ids)
        nodes.append(node)
    
    # Deduplicate edges
    edge_tuples = set()
    unique_edges = []
    
    for edge in edges:
        edge_tuple = (edge['source'], edge['relationship'], edge['target'])
        if edge_tuple not in edge_tuples:
            edge_tuples.add(edge_tuple)
            unique_edges.append(edge)
    
    # Create knowledge graph structure
    knowledge_graph = {
        'metadata': {
            'generated_by': 'jira_to_kg_mapper.py',
            'node_count': len(nodes),
            'edge_count': len(unique_edges),
            'graph_style': 'jira_issue_links',
            'generated_at': datetime.now().isoformat()
        },
        'nodes': nodes,
        'edges': unique_edges
    }
    
    return knowledge_graph

def fetch_jira_issues(base_url, EMAIL, API_TOKEN, PROJECT_KEY, field_config,  pull_from_date=None):
    url = f"{base_url}/rest/api/3/search/jql"
    print("url", url)
    print("EMAIL", EMAIL)
    print("API_TOKEN", API_TOKEN)  
    print("PROJECT_KEY", PROJECT_KEY[0])
    print("field_config", field_config)
    fields = field_config.get("fields") if field_config else [
        "key",
        "summary",
        "description",
        "issuetype",
        "issuelinks"
    ]
    params = {
        "jql": f'project = "{PROJECT_KEY[0]}" ORDER BY created DESC',
        "maxResults": 200,
        "fields": ",".join(fields)
    }

    headers = {"Accept": "application/json"}
    auth = HTTPBasicAuth(EMAIL, API_TOKEN)

    response = requests.get(url, headers=headers, auth=auth, params=params)
    print("Status:", response.status_code)

    if response.status_code != 200:
        print("❌ Error response:")
        print(response.text)
        return

    data = response.json()
    issues = data.get("issues", [])
    print([i['key'] for i in issues])
    issues=[i for i in issues if i['key']  in ("AD-8", "AD-9", "AD-10", "AD-11")]
    # print("issues", issues)
    kg = map_jira_to_kg(issues)
    print("✅ Jira issues mapped to KG format successfully.",kg)
    conn = get_postgres_connection()
    chroma_creds = get_credentials(conn, "chromadb")
    print(f"choromadb credentials in jira_fetch file: {chroma_creds}")

    total_nodes,all_nodes = process_kg_chroma_pipeline(chroma_creds, kg)
    chroma_nodes={"total_nodes_chroma":total_nodes,"all_nodes_chroma":all_nodes}
    
    neo4j_creds  = get_credentials(conn, "neo4j")
    print(f"neo4j credentials in jira_fetch file: {neo4j_creds}")
    kj_nodes = ingestion_neo4j(neo4j_creds, kg)
    return chroma_nodes|kj_nodes
 
    # # Save User Stories
    # with open(USER_STORIES_FILE, "w", encoding="utf-8") as f:
    #     json.dump(user_stories, f, indent=2, ensure_ascii=False)



if __name__ == "__main__":
    base_url = "https://deepak-yadav.atlassian.net"
    EMAIL = "deepak.yadav@apexon.com"      # replace
    API_TOKEN = "ATATT3xFfGF0IiAwlj6aOXKKwuMVBk2amB3242JhyG-NSsMGraUKprA6H7DYgn8_PG2jmoQVGCzL40Uiu1fJ3GKcrCiAURGebutNTVWvR_bZ1ZDLYH8yPLUfEJqux_M4aVJjMjCxz2Mmu8lwPF9_WYEUkes_u5Lv_cjo2PkGDs2OoDvPvgF24Cc=A13F2286"     # replace
    PROJECT_KEY = ["AD"]

    nodes = fetch_jira_issues(base_url, EMAIL, API_TOKEN, PROJECT_KEY)
    print('kg generated succusfully',nodes )
