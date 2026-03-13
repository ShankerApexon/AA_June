import json
import os
import re
import sys

from api.jira_api_migration import JiraAPIMigration, search_issues_with_migration
from fastapi import HTTPException
from jira import JIRA

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "api"))
TEST_CASES_FORMAT = {
    "test case",
    "test cases",
    "testcase",
    "testcases",
    "test_case",
    "test_cases",
}


def _search_issues_with_fallback(
    jira, jira_config, jql_query, maxResults=100, expand=None
):
    try:
        return search_issues_with_migration(jira, jql_query, maxResults, 0, None, None)
    except Exception as e:
        print(f"Search failed with migration: {str(e)}")
        try:
            print("Attempting direct API call as last resort")
            migration = JiraAPIMigration(
                jira_config["JiraUrl"],
                jira_config["Username"],
                jira_config["Jira_API_Token"],
            )
            search_data = migration.search_issues_migrated(
                jql_query, maxResults, 0, None, None
            )
            return migration.convert_to_jira_objects(search_data)
        except Exception as direct_error:
            print(f"Direct API call also failed: {str(direct_error)}")
            raise e


def connect_to_jira(url, user, token, api_version="3"):
    try:
        jira = JIRA(
            server=url,
            basic_auth=(user, token),
            options={"server": url, "rest_api_version": api_version},
        )
        return jira
    except Exception as e:
        raise Exception(f"Failed to connect to Jira: {e}")


def load_config(config_file=None):
    try:
        from postgresDB.fetch_config import fetch_app_config_from_db
        return fetch_app_config_from_db()
    except Exception as e:
        print(f"Failed to load config from database: {e}")
        return {}


def determine_key_type(input_key, config_file=None) -> str:
    config = load_config(config_file)
    key_patterns = config.get("Key_Patterns", {})
    for issue_type, pattern in key_patterns.items():
        if re.match(pattern, input_key):
            return issue_type
    return "Invalid Key"


def generate_jql(input_key, config_file=None):
    config = load_config(config_file)
    jql_templates = config.get("JQL_Templates", {})
    key_type = determine_key_type(input_key, config_file)
    if key_type == "Invalid Key":
        return f"Invalid Key: {input_key}"
    jql_template = jql_templates.get(key_type)
    if not jql_template:
        return f"No JQL template defined for key type: {key_type}"
    return jql_template.replace("{key}", input_key)


def generate_jql_create_tests(input_key, config_file=None):
    config = load_config(config_file)
    jql_templates = config.get("JQL_Templates", {})
    key_type = determine_key_type(input_key, config_file)
    if key_type == "Invalid Key":
        return f"Invalid Key: {input_key}"
    jql_template = jql_templates.get(key_type)
    if not jql_template:
        return f"No JQL template defined for key type: {key_type}"
    return jql_template.replace("{key}", input_key)


def fetch_jira_issues_to_dropdown(jira_config, project_key):
    try:
        from jira import JIRA

        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
        )
        jql_query = f'project = "{project_key}"'
        issues = _search_issues_with_fallback(
            jira, jira_config, jql_query, maxResults=100
        )
        dropdown_data = []
        for issue in issues:
            issue_type_lower = issue.fields.issuetype.name.lower()
            if issue_type_lower not in TEST_CASES_FORMAT:
                dropdown_data.append(
                    {"Key": issue.key, "Summary": issue.fields.summary}
                )
        print(dropdown_data, "\n\n")
        return dropdown_data
    except Exception as e:
        print(f"Failed to fetch Jira issues: {e}")
        return []


def update_jira_with_issue(jira, story_key, extracted_test_cases):
    try:
        parent_issue = jira.issue(story_key)
        project_key = parent_issue.fields.project.key
        print(f"Debug: extracted_test_cases type: {type(extracted_test_cases)}")
        print(f"Debug: extracted_test_cases content: {extracted_test_cases}")
        test_cases = []

        def extract_title_from_test_case(tc):
            if isinstance(tc, dict):
                return tc.get("test_case_title", tc.get("title", ""))
            elif isinstance(tc, str):
                return tc
            return ""

        if isinstance(extracted_test_cases, dict):
            if "user_stories" in extracted_test_cases:
                test_cases = get_test_case_titles(extracted_test_cases)
            elif "test_cases" in extracted_test_cases:
                for tc in extracted_test_cases["test_cases"]:
                    title = extract_title_from_test_case(tc)
                    if title:
                        test_cases.append(title)
            elif "test_case" in extracted_test_cases:
                title = extract_title_from_test_case(extracted_test_cases["test_case"])
                if title:
                    test_cases.append(title)
            else:
                title = extract_title_from_test_case(extracted_test_cases)
                if title:
                    test_cases.append(title)
        elif isinstance(extracted_test_cases, list):
            for tc in extracted_test_cases:
                title = extract_title_from_test_case(tc)
                if title:
                    test_cases.append(title)
        else:
            raise ValueError(f"Unsupported data format: {type(extracted_test_cases)}")
        print(f"Debug: Found {len(test_cases)} test cases to create")
        if not test_cases:
            raise ValueError("No test cases found in the provided data")
        for test_case in test_cases:
            subtask = {
                "project": {"key": project_key},
                "summary": test_case,
                "description": "Auto-created test case sub-task",
                "issuetype": {"name": "Sub-task"},
                "parent": {"key": story_key},
            }
            new_issue = jira.create_issue(fields=subtask)
            print(f"Created sub-task: {new_issue.key} - {test_case}")
    except Exception as e:
        print(f"Error in update_jira_with_issue: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to add test cases: {e}")


def get_test_case_titles(json_data):
    test_cases = []
    for story in json_data.get("user_stories", []):
        for tc in story.get("test_cases", []):
            title = tc.get("test_case_title", "").strip()
            if title:
                test_cases.append(title)
    return test_cases


def extract_test_cases_from_json(json_data):
    extracted_test_cases = []
    for story in json_data.get("user_stories", []):
        user_story_id = story.get("user_story_id", "")
        test_cases = story.get("test_cases", [])
        for tc in test_cases:
            extracted_test_cases.append(
                {
                    "user_story_id": user_story_id,
                    "test_case_id": tc.get("test_case_id"),
                    "title": tc.get("test_case_title"),
                    "description": tc.get("test_case_description"),
                    "preconditions": tc.get("preconditions", []),
                    "test_steps": tc.get("test_steps", []),
                    "expected_result": tc.get("expected_result", ""),
                    "test_priority": tc.get("test_priority", ""),
                    "test_tag": tc.get("test_tag", ""),
                    "test_type": tc.get("test_type", ""),
                    "sub_type": tc.get("sub_type", ""),
                }
            )
    return extracted_test_cases


def fetch_test_cases(jira_config, project_key):
    try:
        from jira import JIRA

        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
        )
        issue_types = ["Test", "Test Case", "Sub-task", "Task"]
        test_cases = []
        for issue_type in issue_types:
            jql_query = f'project = "{project_key}" AND issuetype = "{issue_type}"'
            issues = _search_issues_with_fallback(
                jira, jira_config, jql_query, maxResults=50
            )
            for issue in issues:
                test_cases.append({"Key": issue.key, "Summary": issue.fields.summary})
            if test_cases:
                break
        print(test_cases, "\n\n")
        return test_cases
    except Exception as e:
        print(f"Failed to fetch test cases: {e}")
        return []


def fetch_test_case_details(jira, test_case_key):
    try:
        issue = jira.issue(test_case_key)
        details = {
            "Key": issue.key,
            "Summary": issue.fields.summary,
            "Description": issue.fields.description,
            "Status": issue.fields.status.name,
            "Assignee": (
                issue.fields.assignee.displayName
                if issue.fields.assignee
                else "Unassigned"
            ),
        }
        return details
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch test case details: {e}"
        )
        return {}


def fetch_stories(jira_config, project_key):
    try:
        from jira import JIRA

        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
        )
        issue_types = ["Story", "User Story", "Task", "Bug", "Epic"]
        stories = []
        for issue_type in issue_types:
            jql_query = f'project = "{project_key}" AND issuetype = "{issue_type}"'
            issues = _search_issues_with_fallback(
                jira, jira_config, jql_query, maxResults=10
            )
            for issue in issues:
                issue_type_lower = issue.fields.issuetype.name.lower()
                if issue_type_lower not in TEST_CASES_FORMAT:
                    stories.append(
                        {
                            "Key": issue.key,
                            "Summary": issue.fields.summary,
                            "Description": issue.fields.description,
                        }
                    )
            if stories:
                break
        if not stories:
            jql_query = f'project = "{project_key}"'
            issues = _search_issues_with_fallback(
                jira, jira_config, jql_query, maxResults=10
            )
            for issue in issues:
                issue_type_lower = issue.fields.issuetype.name.lower()
                if issue_type_lower not in TEST_CASES_FORMAT:
                    stories.append(
                        {
                            "Key": issue.key,
                            "Summary": issue.fields.summary,
                            "Description": issue.fields.description,
                        }
                    )
        return stories
    except Exception as e:
        raise Exception(f"Failed to fetch stories: {e}")
