import json
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

import requests
from api.app_utils import (
    AZURE_API_KEY,
    AZURE_ENDPOINT,
    EMBEDDING_MODEL,
    SEARCH_ADMIN_KEY,
    SEARCH_SERVICE_NAME,
    extract_content_components,
    generate_test_case_from_user_story,
    process_context_urls,
    putlog,
    writeJson,
)
from bs4 import BeautifulSoup
from fastapi import APIRouter, Body, HTTPException, Query
from jira import JIRA
from utils.cache import get as cache_get, set as cache_set
from utils.jira_config_manager import JiraConfigManager

enhanced_jira_router = APIRouter(
    prefix="/enhanced-jira", tags=["Enhanced Jira Integration"]
)
config_manager = JiraConfigManager()
log = putlog("EnhancedJiraIntegration")
_CACHE_PREFIX = "enhanced_jira"
TEST_CASES_FORMAT = {
    "test case",
    "test cases",
    "testcase",
    "testcases",
    "test_case",
    "test_cases",
}


def extract_text_from_property_holder(prop_holder):
    if not prop_holder:
        return ""
    try:
        if isinstance(prop_holder, str):
            return prop_holder
        if isinstance(prop_holder, list):
            if len(prop_holder) == 0:
                return ""
            texts = []
            for item in prop_holder:
                text = extract_text_from_property_holder(item)
                if text and text.strip():
                    texts.append(text)
            return " ".join(texts) if texts else ""
        content = None
        for attr in ["raw", "content", "value", "text", "body", "data"]:
            if hasattr(prop_holder, attr):
                content = getattr(prop_holder, attr)
                if content:
                    if isinstance(content, (dict, list)):
                        return extract_text_from_property_holder(content)
                    elif str(content).strip():
                        break
        if not content:
            content = prop_holder
        if not isinstance(content, str):
            content = str(content)
        if not content or not str(content).strip():
            return ""
        return content
    except Exception as e:
        log.warning(f"Error extracting text from PropertyHolder: {e}")
        return str(prop_holder)


def html_to_text(html_content):
    if not html_content:
        return ""
    try:
        soup = BeautifulSoup(str(html_content), "html.parser")
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for p in soup.find_all("p"):
            p.append("\n")
        for li in soup.find_all("li"):
            li.append("\n")
        text = soup.get_text()
        import re

        text = re.sub("\\n+", "\n", text)
        text = re.sub("[ \\t]+", " ", text)
        text = text.strip()
        return text
    except Exception as e:
        log.warning(f"HTML parsing failed: {e}")
        return str(html_content)


def _search_issues_with_fallback(
    jira, jira_config, jql_query, maxResults=100, expand=None
):
    log.info(
        f"Using API v3 search endpoint for Jira instance: {jira_config.get('JiraUrl', 'Unknown')}"
    )
    try:
        jira_url = jira_config["JiraUrl"].rstrip("/")
        if not jira_url.endswith("/"):
            jira_url += "/"
        search_url = f"{jira_url}rest/api/3/search/jql"
        auth = (jira_config["Username"], jira_config["Jira_API_Token"])
        request_body = {"jql": jql_query, "maxResults": maxResults, "fields": ["*all"]}
        if expand:
            request_body["expand"] = expand
        response = requests.post(
            search_url,
            json=request_body,
            auth=auth,
            headers={"Content-Type": "application/json"},
        )
        if response.status_code == 200:
            search_data = response.json()
            log.info(f"API v3 returned {len(search_data.get('issues', []))} issues")
            issues = []
            for issue_data in search_data.get("issues", []):

                class MockIssue:

                    def __init__(self, data):
                        self.key = data["key"]
                        self.fields = MockFields(data["fields"])
                        self.raw = data
                        self.id = data.get("id", "")
                        self.self = data.get("self", "")

                class MockFields:

                    def __init__(self, fields_data):
                        self.summary = fields_data.get("summary", "")
                        self.description = html_to_text(
                            fields_data.get("description", "")
                        )
                        self.status = MockStatus(fields_data.get("status", {}))
                        self.assignee = MockAssignee(fields_data.get("assignee", {}))
                        self.issuetype = MockIssueType(fields_data.get("issuetype", {}))
                        self.project = MockProject(fields_data.get("project", {}))
                        self.created = fields_data.get("created", "")
                        self.updated = fields_data.get("updated", "")
                        self.priority = MockPriority(fields_data.get("priority", {}))
                        self.reporter = MockAssignee(fields_data.get("reporter", {}))
                        self.labels = fields_data.get("labels", [])
                        self.components = [
                            MockComponent(comp)
                            for comp in fields_data.get("components", [])
                        ]
                        self.attachment = [
                            MockAttachment(att)
                            for att in fields_data.get("attachment", [])
                        ]
                        if "comment" in fields_data:
                            self.comment = MockComment(fields_data.get("comment", {}))
                        else:
                            self.comment = None

                class MockStatus:

                    def __init__(self, status_data):
                        self.name = status_data.get("name", "Unknown")
                        self.id = status_data.get("id", "")

                class MockAssignee:

                    def __init__(self, assignee_data):
                        if assignee_data:
                            self.displayName = assignee_data.get(
                                "displayName", "Unassigned"
                            )
                            self.emailAddress = assignee_data.get("emailAddress", "")
                        else:
                            self.displayName = "Unassigned"
                            self.emailAddress = ""

                class MockIssueType:

                    def __init__(self, type_data):
                        self.name = type_data.get("name", "Unknown")
                        self.id = type_data.get("id", "")

                class MockProject:

                    def __init__(self, project_data):
                        self.key = project_data.get("key", "Unknown")
                        self.id = project_data.get("id", "")
                        self.name = project_data.get("name", "Unknown")

                class MockPriority:

                    def __init__(self, priority_data):
                        self.name = priority_data.get("name", "Medium")
                        self.id = priority_data.get("id", "")

                class MockComment:

                    def __init__(self, comment_data):
                        comments = comment_data.get("comments", [])
                        processed_comments = []
                        for comment in comments:
                            processed_comment = {
                                "body": html_to_text(comment.get("body", "")),
                                "author": comment.get("author", {}),
                                "created": comment.get("created", ""),
                                "id": comment.get("id", ""),
                            }
                            processed_comments.append(processed_comment)
                        self.comments = processed_comments
                        self.maxResults = comment_data.get("maxResults", 0)
                        self.total = comment_data.get("total", 0)

                class MockComponent:

                    def __init__(self, component_data):
                        self.name = component_data.get("name", "Unknown")
                        self.id = component_data.get("id", "")

                class MockAttachment:

                    def __init__(self, attachment_data):
                        self.filename = attachment_data.get("filename", "Unknown")
                        self.size = attachment_data.get("size", 0)
                        self.created = attachment_data.get("created", "")
                        self.id = attachment_data.get("id", "")
                        self.content = attachment_data.get("content", "")
                        self.mimeType = attachment_data.get("mimeType", "")

                issues.append(MockIssue(issue_data))
            return issues
        else:
            raise Exception(
                f"API v3 search failed: {response.status_code} - {response.text}"
            )
    except Exception as v3_error:
        log.error(f"API v3 search failed: {v3_error}")
        try:
            log.info("Falling back to standard JIRA library search")
            results = jira.search_issues(
                jql_query, maxResults=maxResults, expand=expand
            )
            if results:
                sample_keys = [issue.key for issue in results[:5]]
                log.info(
                    f"Standard search returned {len(results)} issues. Sample keys: {sample_keys}"
                )
            return results
        except Exception as fallback_error:
            log.error(f"Standard search fallback also failed: {fallback_error}")
            raise v3_error


@enhanced_jira_router.get("/debug_test_case_generation")
def debug_test_case_generation(
    story_key: str = Query(..., description="Jira issue key")
):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            return {"error": "No active Jira instance configured"}
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        issue = jira.issue(story_key, expand="changelog,comments,attachments")
        description = html_to_text(issue.fields.description or "")
        summary = str(issue.fields.summary or "")
        content_analysis = {
            "story_key": story_key,
            "summary": summary,
            "summary_length": len(summary),
            "description": description,
            "description_length": len(description),
            "has_description": bool(description.strip()),
            "has_summary": bool(summary.strip()),
            "content_quality_score": 0,
            "issues": [],
        }
        if len(summary.strip()) > 10:
            content_analysis["content_quality_score"] += 1
        else:
            content_analysis["issues"].append("Summary is too short or empty")
        if len(description.strip()) > 20:
            content_analysis["content_quality_score"] += 1
        else:
            content_analysis["issues"].append("Description is too short or empty")
        if "auto-created" in description.lower() or "auto-created" in summary.lower():
            content_analysis["issues"].append("Contains generic 'auto-created' content")
        if "sub-task" in description.lower() or "sub-task" in summary.lower():
            content_analysis["issues"].append("Contains generic 'sub-task' content")
        if "[role]" in description or "[benefit]" in description:
            content_analysis["issues"].append(
                "Contains placeholder text [role] or [benefit]"
            )
        comments = []
        if issue.fields.comment:
            for comment in issue.fields.comment.comments[-3:]:
                comments.append(
                    {
                        "author": comment.author.displayName,
                        "body": (
                            comment.body[:200] + "..."
                            if len(comment.body) > 200
                            else comment.body
                        ),
                        "created": comment.created,
                    }
                )
        content_analysis["comments"] = comments
        content_analysis["comment_count"] = len(comments)
        recommendations = []
        if content_analysis["content_quality_score"] < 2:
            recommendations.append("Update the issue with more detailed description")
            recommendations.append("Add specific acceptance criteria")
            recommendations.append("Include user scenarios and expected outcomes")
        if "auto-created" in description.lower():
            recommendations.append(
                "Replace generic 'auto-created' content with specific requirements"
            )
        content_analysis["recommendations"] = recommendations
        return content_analysis
    except Exception as e:
        log.error(f"Debug analysis failed: {str(e)}")
        return {"error": f"Debug analysis failed: {str(e)}"}


@enhanced_jira_router.get("/config_status")
def check_jira_configuration():
    key = f"{_CACHE_PREFIX}:config_status"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            result = {
                "valid": False,
                "error": "No active Jira instance configured",
                "message": "Please configure a Jira instance first",
                "instances_available": len(config_manager.get_all_instances()),
            }
            cache_set(key, result)
            return result
        jira_config = active_instance.get("config", {})
        config_details = {
            "instance_id": active_instance.get("id"),
            "instance_name": active_instance.get("name"),
            "url": jira_config.get("JiraUrl", "Not configured"),
            "username": jira_config.get("Username", "Not configured"),
            "api_token_configured": bool(jira_config.get("Jira_API_Token")),
            "api_token_length": len(jira_config.get("Jira_API_Token", "")),
            "last_checked": datetime.now().isoformat(),
        }
        if not all(
            (key in jira_config for key in ["JiraUrl", "Username", "Jira_API_Token"])
        ):
            missing_fields = [
                key
                for key in ["JiraUrl", "Username", "Jira_API_Token"]
                if key not in jira_config
            ]
            result = {
                "valid": False,
                "error": "Missing required configuration fields",
                "missing_fields": missing_fields,
                "config_details": config_details,
                "message": "Configuration is incomplete",
            }
            cache_set(key, result)
            return result
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        server_info = jira.server_info()
        try:
            user_info = jira.myself()
            config_details["user_display_name"] = user_info.get(
                "displayName", "Unknown"
            )
            config_details["user_email"] = user_info.get("emailAddress", "Unknown")
            config_details["user_active"] = user_info.get("active", False)
        except:
            config_details["user_display_name"] = "Could not fetch"
            config_details["user_email"] = "Could not fetch"
            config_details["user_active"] = False
        result = {
            "valid": True,
            "instance_id": active_instance.get("id"),
            "instance_name": active_instance.get("name"),
            "url": jira_config["JiraUrl"],
            "username": jira_config["Username"],
            "default_project": jira_config.get("DefaultProject"),
            "server_info": server_info,
            "config_details": config_details,
            "message": "Configuration is valid and connection successful",
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Jira configuration check failed: {str(e)}")
        return {"valid": False, "error": str(e), "message": "Configuration test failed"}


@enhanced_jira_router.get("/available_projects")
def get_available_projects():
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        instance_id = active_instance.get("id", "")
        key = f"{_CACHE_PREFIX}:available_projects:{instance_id}"
        cached = cache_get(key)
        if cached is not None:
            return cached
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        projects = jira.projects()
        project_list = []
        for project in projects:
            project_list.append(
                {
                    "key": project.key,
                    "name": project.name,
                    "description": getattr(project, "description", "") or "",
                    "project_type": getattr(project, "projectTypeKey", "unknown"),
                    "lead": (
                        getattr(project, "lead", {}).get("displayName", "Unknown")
                        if hasattr(project, "lead")
                        else "Unknown"
                    ),
                }
            )
        result = {
            "success": True,
            "projects": project_list,
            "total_count": len(project_list),
            "instance_name": active_instance.get("name"),
            "default_project": jira_config.get("DefaultProject"),
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to get available projects: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to get projects: {str(e)}")


@enhanced_jira_router.get("/fetch_stories")
def fetch_jira_stories_enhanced(
    project_key: str = Query(..., description="Jira project key"),
    issue_type: str = Query("All Stories", description="Filter by issue type"),
    status: Optional[List[str]] = Query(None, description="Filter by status"),
    priority: Optional[List[str]] = Query(None, description="Filter by priority"),
    date_from: Optional[str] = Query(None, description="Start date (ISO format)"),
    date_to: Optional[str] = Query(None, description="End date (ISO format)"),
    force_refresh: Optional[str] = Query(
        None, description="Force refresh to bypass any caching"
    ),
):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        jql_parts = [f'project = "{project_key}"']
        if issue_type != "All Stories":
            try:
                project = jira.project(project_key)
                available_issue_types = [it.name for it in project.issueTypes]
                issue_type_mapping = {}
                story_types = [
                    it
                    for it in available_issue_types
                    if any(
                        (keyword in it.lower() for keyword in ["story", "user story"])
                    )
                ]
                if story_types:
                    issue_type_mapping["User Stories"] = (
                        f"""issuetype IN ("{', '.join(story_types)}")"""
                    )
                feature_types = [
                    it for it in available_issue_types if "feature" in it.lower()
                ]
                if feature_types:
                    issue_type_mapping["Features"] = (
                        f"""issuetype IN ("{', '.join(feature_types)}")"""
                    )
                if "Epic" in available_issue_types:
                    issue_type_mapping["Epics"] = 'issuetype = "Epic"'
                task_types = [
                    it
                    for it in available_issue_types
                    if any((keyword in it.lower() for keyword in ["task", "testcase"]))
                ]
                if task_types:
                    issue_type_mapping["Tasks"] = (
                        f"""issuetype IN ("{', '.join(task_types)}")"""
                    )
                if "Testcase" in available_issue_types:
                    issue_type_mapping["Bugs"] = 'issuetype = "Testcase"'
                if issue_type in issue_type_mapping:
                    jql_parts.append(issue_type_mapping[issue_type])
                elif "User Story" in available_issue_types:
                    jql_parts.append('issuetype = "User Story"')
                elif "Story" in available_issue_types:
                    jql_parts.append('issuetype = "Story"')
            except Exception as e:
                log.warning(f"Could not get issue types for project {project_key}: {e}")
                basic_mapping = {
                    "User Stories": 'issuetype = "User Story"',
                    "Features": 'issuetype = "Feature"',
                    "Epics": 'issuetype = "Epic"',
                    "Tasks": 'issuetype = "Testcase"',
                    "Bugs": 'issuetype = "Testcase"',
                }
                if issue_type in basic_mapping:
                    jql_parts.append(basic_mapping[issue_type])
        if status:
            status_list = '", "'.join(status)
            jql_parts.append(f'status IN ("{status_list}")')
        if priority:
            priority_list = '", "'.join(priority)
            jql_parts.append(f'priority IN ("{priority_list}")')
        if date_from:
            jql_parts.append(f'created >= "{date_from}"')
        if date_to:
            jql_parts.append(f'created <= "{date_to}"')
        jql_query = " AND ".join(jql_parts)
        jql_query += " ORDER BY updated DESC, created DESC"
        if force_refresh:
            log.info(
                f"Force refresh requested - fetching fresh Jira data at {datetime.now().isoformat()}"
            )
        else:
            log.info(f"Fetching fresh Jira data at {datetime.now().isoformat()}")
        issues = _search_issues_with_fallback(
            jira, jira_config, jql_query, maxResults=100, expand="changelog"
        )
        enhanced_data = []
        for issue in issues:
            issue_type_lower = issue.fields.issuetype.name.lower()
            if issue_type_lower in TEST_CASES_FORMAT:
                continue
            enhanced_data.append(
                {
                    "Key": issue.key,
                    "Summary": issue.fields.summary,
                    "Status": issue.fields.status.name,
                    "Priority": (
                        issue.fields.priority.name if issue.fields.priority else "None"
                    ),
                    "Assignee": (
                        issue.fields.assignee.displayName
                        if issue.fields.assignee
                        else "Unassigned"
                    ),
                    "Reporter": (
                        issue.fields.reporter.displayName
                        if issue.fields.reporter
                        else "Unknown"
                    ),
                    "IssueType": issue.fields.issuetype.name,
                    "Created": issue.fields.created,
                    "Updated": issue.fields.updated,
                    "Description": issue.fields.description or "",
                    "Labels": issue.fields.labels,
                    "Components": (
                        [comp.name for comp in issue.fields.components]
                        if issue.fields.components
                        else []
                    ),
                }
            )
        return {
            "issues": enhanced_data,
            "total_count": len(enhanced_data),
            "jql_query": jql_query,
            "project_key": project_key,
            "fetch_timestamp": datetime.now().isoformat(),
            "data_freshness": "live",
        }
    except Exception as e:
        log.error(f"Failed to fetch Jira issues: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch Jira issues: {str(e)}"
        )


@enhanced_jira_router.get("/story_details")
def get_jira_story_details_enhanced(
    story_key: str = Query(..., description="Jira issue key")
):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        issue = jira.issue(story_key, expand="changelog,comments,attachments")
        custom_fields = {}
        for field_name, field_value in issue.raw["fields"].items():
            if field_name.startswith("customfield_"):
                custom_fields[field_name] = field_value
        acceptance_criteria = None
        for field_name in [
            "customfield_10000",
            "customfield_10001",
            "customfield_10002",
        ]:
            if field_name in custom_fields and custom_fields[field_name]:
                acceptance_criteria = custom_fields[field_name]
                break
        if acceptance_criteria and (not isinstance(acceptance_criteria, str)):
            if isinstance(acceptance_criteria, dict):
                if "content" in acceptance_criteria:
                    acceptance_criteria = str(acceptance_criteria["content"])
                elif "value" in acceptance_criteria:
                    acceptance_criteria = str(acceptance_criteria["value"])
                else:
                    acceptance_criteria = str(acceptance_criteria)
            else:
                acceptance_criteria = str(acceptance_criteria)
        test_cases = []
        try:
            test_case_query = f'parent = "{story_key}" AND issuetype = "Sub-task"'
            test_issues = _search_issues_with_fallback(
                jira, jira_config, test_case_query, maxResults=50
            )
            for test_issue in test_issues:
                test_cases.append(
                    {
                        "Key": test_issue.key,
                        "Summary": test_issue.fields.summary,
                        "Status": test_issue.fields.status.name,
                        "Assignee": (
                            test_issue.fields.assignee.displayName
                            if test_issue.fields.assignee
                            else "Unassigned"
                        ),
                        "Created": test_issue.fields.created,
                        "Description": test_issue.fields.description or "",
                        "IssueType": test_issue.fields.issuetype.name,
                    }
                )
            try:
                project = jira.project(issue.fields.project.key)
                available_issue_types = [it.name for it in project.issueTypes]
                test_case_issue_types = []
                for it_name in available_issue_types:
                    it_lower = it_name.lower()
                    if any(
                        (
                            keyword in it_lower
                            for keyword in [
                                "task",
                                "bug",
                                "testcase",
                                "sub-task",
                                "subtask",
                            ]
                        )
                    ):
                        test_case_issue_types.append(it_name)
                if not test_case_issue_types:
                    test_case_issue_types = ["Task", "Bug"]
                log.info(
                    f"Available issue types for project {issue.fields.project.key}: {available_issue_types}"
                )
                log.info(f"Using test case issue types: {test_case_issue_types}")
                if test_case_issue_types:
                    issue_type_filter = " OR ".join(
                        [f'issuetype = "{it}"' for it in test_case_issue_types]
                    )
                    linked_test_query = f'(description ~ "{story_key}" OR summary ~ "{story_key}") AND ({issue_type_filter}) AND project = "{issue.fields.project.key}"'
                    linked_issues = _search_issues_with_fallback(
                        jira, jira_config, linked_test_query, maxResults=50
                    )
                else:
                    linked_issues = []
            except Exception as e:
                log.warning(
                    f"Could not get issue types for project {issue.fields.project.key}: {e}"
                )
                linked_test_query = f'(description ~ "{story_key}" OR summary ~ "{story_key}") AND project = "{issue.fields.project.key}"'
                linked_issues = _search_issues_with_fallback(
                    jira, jira_config, linked_test_query, maxResults=50
                )
            for linked_issue in linked_issues:
                issue_description = linked_issue.fields.description or ""
                issue_summary = linked_issue.fields.summary or ""
                if (
                    story_key in issue_description
                    or story_key in issue_summary
                    or f"Related to: {story_key}" in issue_description
                    or (f"Parent: {story_key}" in issue_description)
                ):
                    if not any((tc["Key"] == linked_issue.key for tc in test_cases)):
                        test_cases.append(
                            {
                                "Key": linked_issue.key,
                                "Summary": linked_issue.fields.summary,
                                "Status": linked_issue.fields.status.name,
                                "Assignee": (
                                    linked_issue.fields.assignee.displayName
                                    if linked_issue.fields.assignee
                                    else "Unassigned"
                                ),
                                "Created": linked_issue.fields.created,
                                "Description": linked_issue.fields.description or "",
                                "IssueType": linked_issue.fields.issuetype.name,
                            }
                        )
            log.info(
                f"Found {len(test_cases)} existing test cases for story {story_key}"
            )
        except Exception as e:
            log.warning(f"Error fetching test cases: {e}")
            log.warning(f"Story key: {story_key}, Project: {issue.fields.project.key}")
        log.info(
            f"Debug: Issue fields available: {[attr for attr in dir(issue.fields) if not attr.startswith('_')]}"
        )
        log.info(f"Debug: Description field type: {type(issue.fields.description)}")
        log.info(f"Debug: Description field value: {issue.fields.description}")
        description_raw = extract_text_from_property_holder(issue.fields.description)
        log.info(
            f"Debug: Extracted description raw: {(description_raw[:200] if description_raw else 'EMPTY')}..."
        )
        if not description_raw or not str(description_raw).strip():
            description = str(issue.fields.summary or "")
            log.info(
                f"Debug: Description was empty, using summary: {description[:200]}..."
            )
        else:
            description = html_to_text(description_raw)
            log.info(f"Debug: Processed description from HTML: {description[:200]}...")
        import re

        desc_text = str(description)
        description_match = re.search(
            "\\*\\*Description:\\*\\*\\s*(.*?)(?:\\s*\\*\\*|$)",
            desc_text,
            re.DOTALL | re.IGNORECASE,
        )
        if description_match:
            clean_description = description_match.group(1).strip()
            clean_description = " ".join(clean_description.split())
            description = clean_description
            log.info(
                f"Debug: Cleaned description for story details: {description[:100]}..."
            )
        ac_text = acceptance_criteria or ""
        if not ac_text or ac_text.strip() == "":
            if issue.fields.description:
                desc_str = html_to_text(
                    extract_text_from_property_holder(issue.fields.description)
                )
                desc_lower = desc_str.lower()
                if (
                    "acceptance criteria" in desc_lower
                    or "acceptance" in desc_lower
                    or "criteria" in desc_lower
                ):
                    lines = desc_str.split("\n")
                    ac_lines = []
                    in_ac_section = False
                    for line in lines:
                        if any(
                            (
                                keyword in line.lower()
                                for keyword in [
                                    "acceptance criteria",
                                    "acceptance",
                                    "criteria",
                                    "given",
                                    "when",
                                    "then",
                                ]
                            )
                        ):
                            in_ac_section = True
                            ac_lines.append(line)
                        elif in_ac_section and line.strip():
                            ac_lines.append(line)
                        elif in_ac_section and (not line.strip()):
                            break
                    if ac_lines:
                        ac_text = "\n".join(ac_lines)
            if (not ac_text or ac_text.strip() == "") and issue.fields.comment:
                for comment in issue.fields.comment.comments:
                    comment_body = html_to_text(comment.body or "")
                    comment_lower = comment_body.lower()
                    if any(
                        (
                            keyword in comment_lower
                            for keyword in [
                                "acceptance criteria",
                                "acceptance",
                                "criteria",
                                "given",
                                "when",
                                "then",
                            ]
                        )
                    ):
                        ac_text = comment_body
                        break
        if not ac_text or ac_text.strip() == "":
            ac_text = f"\n1. The system should successfully implement the functionality described in: {str(issue.fields.summary or '')}\n2. The feature should work as expected under normal operating conditions\n3. The system should provide appropriate feedback or error handling when needed\n4. The functionality should be accessible and usable by the intended users\n5. The implementation should follow standard best practices and guidelines\n6. The feature should integrate properly with existing system components\n7. Performance should be acceptable under normal load conditions\n8. The feature should maintain data integrity and security standards\n"
        if ac_text and ac_text.strip():
            processed_format = f"As a user, I want to {str(issue.fields.summary or '')} so that I can achieve the intended functionality.\n\nAcceptance Criteria:\n{ac_text}"
        else:
            processed_format = f"As a user, I want to {str(issue.fields.summary or '')} so that I can achieve the intended functionality.\n\nAcceptance Criteria:\nTo be defined based on the issue requirements"
        formatted_user_story = {
            "Story id": issue.key,
            "title": str(issue.fields.summary or ""),
            "description": description,
            "acceptance_criteria": ac_text,
            "Processed story format": processed_format,
        }
        return {
            "Key": issue.key,
            "Summary": str(issue.fields.summary or ""),
            "Description": description,
            "Status": issue.fields.status.name,
            "Priority": issue.fields.priority.name if issue.fields.priority else "None",
            "Assignee": (
                issue.fields.assignee.displayName
                if issue.fields.assignee
                else "Unassigned"
            ),
            "Reporter": (
                issue.fields.reporter.displayName
                if issue.fields.reporter
                else "Unknown"
            ),
            "IssueType": issue.fields.issuetype.name,
            "ProjectKey": issue.fields.project.key,
            "ProjectName": issue.fields.project.name,
            "Created": issue.fields.created,
            "Updated": issue.fields.updated,
            "AcceptanceCriteria": acceptance_criteria,
            "Labels": issue.fields.labels,
            "Components": (
                [comp.name for comp in issue.fields.components]
                if issue.fields.components
                else []
            ),
            "Comments": (
                [
                    {
                        "author": comment.author.displayName,
                        "body": comment.body,
                        "created": comment.created,
                    }
                    for comment in issue.fields.comment.comments
                ]
                if issue.fields.comment
                else []
            ),
            "Attachments": (
                [
                    {
                        "id": attachment.id,
                        "filename": attachment.filename,
                        "size": attachment.size,
                        "created": attachment.created,
                        "content": getattr(attachment, 'content', ''),
                        "mimeType": getattr(attachment, 'mimeType', ''),
                    }
                    for attachment in issue.fields.attachment
                ]
                if issue.fields.attachment
                else []
            ),
            "formatted_user_story": formatted_user_story,
            "test_cases": test_cases,
            "custom_fields": custom_fields,
        }
    except Exception as e:
        log.error(f"Failed to fetch Jira issue details: {str(e)}")
        error_msg = str(e)
        status_code = 500
        if "Issue Does Not Exist" in error_msg or "404" in error_msg:
            status_code = 404
            detail_msg = f"Jira issue {story_key} not found"
        else:
            status_code = 400
            detail_msg = f"Failed to fetch Jira issue details: {error_msg}"
        log.warning(
            f"Failed to fetch Jira issue details: {error_msg} (Status: {status_code})"
        )
        raise HTTPException(status_code=status_code, detail=detail_msg)


@enhanced_jira_router.post("/generate_test_cases")
def generate_jira_test_cases_enhanced(request: Dict[str, Any]):
    try:
        formatted_user_story = request.get("formatted_user_story", {})
        uploaded_context = request.get("uploaded_context", "")
        test_config = request.get("test_config", {})
        jira_settings = request.get("jira_settings", {})
        context_config = request.get("context_config", {})
        domain = request.get("domain")
        sub_domain = request.get("sub_domain")
        if uploaded_context:
            uploaded_context = process_context_urls(uploaded_context)
        enhanced_context = uploaded_context
        if context_config.get("include_acceptance_criteria", True):
            ac = formatted_user_story.get("acceptance_criteria", "")
            if ac:
                enhanced_context += f"\n\nAcceptance Criteria:\n{ac}"
        if context_config.get("include_comments", False):
            comments = formatted_user_story.get("Comments", [])
            if comments:
                enhanced_context += "\n\nIssue Comments:\n"
                for comment in comments[-5:]:
                    enhanced_context += f"- {comment['author']}: {comment['body']}\n"
        jira_story_key = formatted_user_story.get("Story id", "")
        processed_story_format = formatted_user_story.get("Processed story format", "")
        acceptance_criteria = formatted_user_story.get("acceptance_criteria", "")
        if isinstance(acceptance_criteria, str):
            ac_lines = [
                line.strip() for line in acceptance_criteria.split("\n") if line.strip()
            ]
            acceptance_criteria = ac_lines if ac_lines else [acceptance_criteria]
        user_story_input = {
            "user_stories": [
                {
                    "user_story_id": jira_story_key,
                    "title": formatted_user_story.get("title", ""),
                    "description": formatted_user_story.get("description", ""),
                    "acceptance_criteria": acceptance_criteria,
                }
            ]
        }
        original_jira_description = formatted_user_story.get("description", "")
        if not original_jira_description or not str(original_jira_description).strip():
            original_jira_description = formatted_user_story.get("title", "")
        import re

        desc_text = str(original_jira_description)
        log.info(
            f"Debug: BEFORE extraction - desc_text length: {len(desc_text)}, first 200 chars: {desc_text[:200]}..."
        )
        description_match = re.search(
            "\\*\\*Description:\\*\\*\\s*(.*?)(?:\\s*\\*\\*|$)",
            desc_text,
            re.DOTALL | re.IGNORECASE,
        )
        if description_match:
            clean_description = description_match.group(1).strip()
            clean_description = " ".join(clean_description.split())
            log.info(
                f"Debug: REGEX MATCHED - Extracted clean description: {clean_description[:100]}..."
            )
            original_jira_description = clean_description
        else:
            log.info(
                "Debug: NO REGEX MATCH - No **Description:** marker found, using full text"
            )
        log.info("Debug: JIRA user story input for test case generation:")
        log.info(f"  - user_story_id: {jira_story_key}")
        log.info(f"  - title: {formatted_user_story.get('title', '')}")
        log.info(
            f"  - description: {formatted_user_story.get('description', '')[:100]}..."
        )
        log.info(f"  - original_jira_description: {original_jira_description[:100]}...")
        log.info(
            f"  - acceptance_criteria (original): {formatted_user_story.get('acceptance_criteria', '')[:100]}..."
        )
        log.info(f"  - acceptance_criteria (processed): {acceptance_criteria}")
        log.info(f"  - enhanced_context: {enhanced_context[:100]}...")
        test_cases_json = generate_test_case_from_user_story(
            user_story_input, enhanced_context, domain, sub_domain, test_config
        )
        jsonfiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
        )
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        user_story_json_path = os.path.join(
            user_stories_dir, f"{jira_story_key}_user_story.json"
        )
        test_cases_json_path = os.path.join(
            test_cases_dir, f"{jira_story_key}_final_testcases_output.json"
        )
        writeJson(user_story_json_path, formatted_user_story)
        writeJson(test_cases_json_path, test_cases_json)
        total_test_cases = 0
        functional_tests = 0
        non_functional_tests = 0
        if test_cases_json.get("user_stories"):
            for story in test_cases_json["user_stories"]:
                test_cases = story.get("test_cases", [])
                total_test_cases += len(test_cases)
                for tc in test_cases:
                    test_type = tc.get("test_type", "").lower()
                    if "functional" in test_type:
                        functional_tests += 1
                    else:
                        non_functional_tests += 1
        if total_test_cases == 0:
            log.error(f"No test cases generated for {jira_story_key}")
            raise HTTPException(
                status_code=500,
                detail=f"No test cases were generated for {jira_story_key}. Please check the user story format and try again.",
            )
        from api.app_utils import (
            fetch_user_story_id,
            format_test_cases_only,
            format_user_stories,
        )

        formatted_user_story = format_user_stories(formatted_user_story)
        formatted_test_case = format_test_cases_only(test_cases_json)
        unique_id = fetch_user_story_id(test_cases_json)
        sheets = None
        try:
            from api.app_utils import export

            sheets = export(test_cases_json_path)
        except Exception as e:
            log.warning(f"Could not generate sheets for export: {e}")
        if test_cases_json.get("user_stories"):
            for story in test_cases_json["user_stories"]:
                story["description"] = original_jira_description
                log.info(
                    f"Debug: Set story description to original Jira description: {story['description'][:100]}..."
                )
        return {
            "user_story": formatted_user_story,
            "test_case": test_cases_json,
            "formatted_user_story": formatted_user_story,
            "formatted_test_case": formatted_test_case,
            "unique_id": unique_id,
            "user_story_json": json.dumps(formatted_user_story, indent=2),
            "test_case_json": json.dumps(test_cases_json, indent=2),
            "sheets": sheets,
            "total_test_cases": total_test_cases,
            "functional_tests": functional_tests,
            "non_functional_tests": non_functional_tests,
            "missing_testcase": [],
            "additional_testcase": [],
        }
    except Exception as e:
        log.error(f"Failed to generate test cases: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to generate test cases: {str(e)}"
        )


@enhanced_jira_router.post("/update_test_cases")
def update_jira_with_test_cases_enhanced(request: Dict[str, Any]):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        jira_story_key = request.get("formatted_user_story", {}).get(
            "Story id"
        ) or request.get("jira_story_key")
        test_case_data = request.get("formatted_user_story", {}).get("test_case", {})
        if not test_case_data:
            test_case_data = request.get("test_case", {})
        jira_settings = request.get("jira_settings", {})
        
        # Extract bulk creation and attachment settings
        create_in_bulk = jira_settings.get("create_in_bulk", False)
        include_attachments = jira_settings.get("include_attachments", False)
        log.info(f"Debug: create_in_bulk={create_in_bulk}, include_attachments={include_attachments}")
        
        log.info(f"Debug: Full request keys: {list(request.keys())}")
        log.info(
            f"Debug: formatted_user_story keys: {list(request.get('formatted_user_story', {}).keys())}"
        )
        log.info(f"Debug: test_case_data found: {bool(test_case_data)}")
        if not jira_story_key:
            raise HTTPException(status_code=400, detail="Missing Story id")
        if not test_case_data:
            raise HTTPException(status_code=400, detail="Missing test case data")
        if isinstance(test_case_data, str):
            try:
                test_case_data = json.loads(test_case_data)
                log.info("Debug: Parsed test_case_data from JSON string")
            except json.JSONDecodeError as e:
                log.error(f"Debug: Failed to parse test_case_data JSON string: {e}")
                raise HTTPException(
                    status_code=400,
                    detail="Invalid test case data format (JSON parse error)",
                )
        parent_issue = jira.issue(jira_story_key)
        project_key = parent_issue.fields.project.key
        try:
            project = jira.project(project_key)
            available_issue_types = [it.name for it in project.issueTypes]
            log.info(
                f"Debug: Available issue types for project {project_key}: {available_issue_types}"
            )
        except Exception as e:
            log.warning(f"Debug: Could not fetch available issue types: {e}")
            available_issue_types = []
        test_cases = []
        log.info(f"Debug: test_case_data type = {type(test_case_data)}")
        log.info(
            f"Debug: test_case_data keys = {(list(test_case_data.keys()) if isinstance(test_case_data, dict) else 'Not a dict')}"
        )
        if isinstance(test_case_data, dict):
            log.info(
                f"Debug: Full test_case_data structure: {json.dumps(test_case_data, indent=2, default=str)[:1000]}"
            )
        if test_case_data.get("test_cases"):
            log.info(
                f"Debug: Found template format with {len(test_case_data['test_cases'])} test cases"
            )
            for tc in test_case_data["test_cases"]:
                title = tc.get("test_case_title", "")
                if title:
                    test_cases.append(
                        {
                            "title": title,
                            "description": tc.get("test_case_description", ""),
                            "priority": tc.get(
                                "test_priority",
                                jira_settings.get("test_priority", "Medium"),
                            ),
                            "test_type": tc.get("test_type", "Functional"),
                            "test_steps": tc.get("test_steps", {}),
                            "expected_result": tc.get("expected_result", ""),
                            "preconditions": tc.get("preconditions", []),
                        }
                    )
        elif test_case_data.get("user_stories"):
            log.info(
                f"Debug: Found user_stories format with {len(test_case_data['user_stories'])} stories"
            )
            for story_idx, story in enumerate(test_case_data["user_stories"]):
                story_test_cases = story.get("test_cases", [])
                log.info(
                    f"Debug: Story {story_idx} has {len(story_test_cases)} test cases"
                )
                if not story_test_cases:
                    log.warning(
                        f"Debug: Story {story_idx} has no test_cases array or it's empty"
                    )
                    continue
                for tc_idx, tc in enumerate(story_test_cases):
                    title = tc.get("test_case_title", "")
                    log.info(
                        f"Debug: Test case {tc_idx} in story {story_idx}: title='{title}', keys={list(tc.keys())}"
                    )
                    if title:
                        test_cases.append(
                            {
                                "title": title,
                                "description": tc.get("test_case_description", ""),
                                "priority": tc.get(
                                    "test_priority",
                                    jira_settings.get("test_priority", "Medium"),
                                ),
                                "test_type": tc.get("test_type", "Functional"),
                                "test_steps": tc.get("test_steps", {}),
                                "expected_result": tc.get("expected_result", ""),
                                "preconditions": tc.get("preconditions", []),
                            }
                        )
                    else:
                        log.warning(
                            f"Debug: Test case {tc_idx} in story {story_idx} has no test_case_title, skipping. Available keys: {list(tc.keys())}"
                        )
        else:
            log.warning("Debug: No recognized test case format found in test_case_data")
            log.warning(
                f"Debug: Available keys: {(list(test_case_data.keys()) if isinstance(test_case_data, dict) else 'Not a dict')}"
            )
            if isinstance(test_case_data, dict):
                log.warning(
                    f"Debug: Full test_case_data: {json.dumps(test_case_data, indent=2, default=str)[:2000]}"
                )
            raise HTTPException(
                status_code=400,
                detail=f"No recognized test case format found. Expected 'test_cases' or 'user_stories' key. Found keys: {(list(test_case_data.keys()) if isinstance(test_case_data, dict) else 'Not a dict')}",
            )
        log.info(f"Debug: Extracted {len(test_cases)} test cases for Jira creation")
        if not test_cases:
            error_detail = "No test cases found to create. "
            if isinstance(test_case_data, dict):
                if test_case_data.get("user_stories"):
                    stories = test_case_data["user_stories"]
                    if not stories:
                        error_detail += "user_stories array is empty."
                    else:
                        total_tcs = sum(
                            (len(story.get("test_cases", [])) for story in stories)
                        )
                        error_detail += f"Found {len(stories)} story/stories but {total_tcs} total test cases (may be empty or missing test_case_title)."
                elif test_case_data.get("test_cases"):
                    error_detail += f"test_cases array has {len(test_case_data['test_cases'])} items but none have test_case_title."
                else:
                    error_detail += f"Available keys: {list(test_case_data.keys())}"
            raise HTTPException(status_code=400, detail=error_detail)
        created_issues = []
        failed_issues = []
        
        # Helper function to create ADF content (moved outside loop for efficiency)
        def create_adf_content(text_content):
            if not text_content or not text_content.strip():
                return {"version": 1, "type": "doc", "content": []}
            paragraphs = [
                p.strip() for p in text_content.split("\n\n") if p.strip()
            ]
            content = []
            for paragraph in paragraphs:
                if paragraph.startswith("**") and paragraph.endswith("**"):
                    heading_text = paragraph[2:-2]
                    content.append(
                        {
                            "type": "paragraph",
                            "content": [
                                {
                                    "type": "text",
                                    "text": heading_text,
                                    "marks": [{"type": "strong"}],
                                }
                            ],
                        }
                    )
                elif paragraph.startswith("•"):
                    content.append(
                        {
                            "type": "bulletList",
                            "content": [
                                {
                                    "type": "listItem",
                                    "content": [
                                        {
                                            "type": "paragraph",
                                            "content": [
                                                {
                                                    "type": "text",
                                                    "text": paragraph[
                                                        1:
                                                    ].strip(),
                                                }
                                            ],
                                        }
                                    ],
                                }
                            ],
                        }
                    )
                else:
                    content.append(
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": paragraph}],
                        }
                    )
            return {"version": 1, "type": "doc", "content": content}
        
        # Helper function to download and copy attachments from parent issue
        def copy_attachments_to_issue(jira, source_issue_key, target_issue_key, jira_config):
            """Download attachments from source issue and add to target issue"""
            copied = []
            try:
                source_issue = jira.issue(source_issue_key)
                if not hasattr(source_issue.fields, 'attachment') or not source_issue.fields.attachment:
                    return copied
                
                import tempfile
                import os as temp_os
                
                for attachment in source_issue.fields.attachment:
                    try:
                        # Download attachment content
                        attachment_url = getattr(attachment, 'content', None)
                        if not attachment_url:
                            log.warning(f"No content URL for attachment {attachment.filename}")
                            continue
                        
                        # Download the attachment
                        auth = (jira_config["Username"], jira_config["Jira_API_Token"])
                        response = requests.get(attachment_url, auth=auth)
                        
                        if response.status_code == 200:
                            # Save to temp file
                            temp_dir = tempfile.mkdtemp()
                            temp_path = temp_os.path.join(temp_dir, attachment.filename)
                            with open(temp_path, 'wb') as f:
                                f.write(response.content)
                            
                            # Add to target issue
                            jira.add_attachment(issue=target_issue_key, attachment=temp_path)
                            copied.append(attachment.filename)
                            log.info(f"Successfully copied attachment {attachment.filename} to {target_issue_key}")
                            
                            # Cleanup temp file
                            try:
                                temp_os.remove(temp_path)
                                temp_os.rmdir(temp_dir)
                            except:
                                pass
                        else:
                            log.warning(f"Failed to download attachment {attachment.filename}: HTTP {response.status_code}")
                    except Exception as att_err:
                        log.warning(f"Failed to copy attachment {attachment.filename}: {att_err}")
            except Exception as e:
                log.warning(f"Error copying attachments from {source_issue_key} to {target_issue_key}: {e}")
            return copied
        
        # Prepare all issue fields before creation
        bulk_fields_list = []
        bulk_test_cases_list = []
        for test_case in test_cases:
            try:
                description_parts = []
                if test_case["description"]:
                    description_parts.append(
                        f"**Description:** {test_case['description']}"
                    )
                if test_case.get("preconditions"):
                    description_parts.append("\n**Preconditions:**")
                    for precondition in test_case["preconditions"]:
                        description_parts.append(f"• {precondition}")
                if test_case.get("test_steps", {}).get("plain_english"):
                    description_parts.append("\n**Test Steps:**")
                    for step in test_case["test_steps"]["plain_english"]:
                        description_parts.append(f"• {step}")
                if test_case.get("expected_result"):
                    description_parts.append(
                        f"\n**Expected Result:** {test_case['expected_result']}"
                    )
                full_description_text = "\n".join(description_parts)
                full_description_adf = create_adf_content(full_description_text)
                requested_issue_type = jira_settings.get("issue_type", "Sub-task")
                issue_type_to_use = None
                
                def normalize_type(t):
                    return t.lower().replace(" ", "").replace("-", "")
                
                requested_normalized = normalize_type(requested_issue_type)
                for avail_type in available_issue_types:
                    if normalize_type(avail_type) == requested_normalized:
                        issue_type_to_use = avail_type
                        break
                
                if not issue_type_to_use:
                    fallback_types = ["Task", "Sub-task", "Bug", "Story"]
                    for fallback_type in fallback_types:
                        for avail_type in available_issue_types:
                            if normalize_type(avail_type) == normalize_type(fallback_type):
                                issue_type_to_use = avail_type
                                log.info(
                                    f"Debug: Using fallback issue type: {avail_type} (requested: {requested_issue_type} not available)"
                                )
                                break
                        if issue_type_to_use:
                            break
                    if not issue_type_to_use and available_issue_types:
                        issue_type_to_use = available_issue_types[0]
                        log.warning(
                            f"Debug: Using first available issue type: {issue_type_to_use} (requested: {requested_issue_type} not available)"
                        )
                    elif not issue_type_to_use:
                        raise HTTPException(
                            status_code=400,
                            detail=f"No valid issue types found for project {project_key}. Requested: {requested_issue_type}",
                        )
                log.info(
                    f"Debug: Creating test case '{test_case['title']}' with issue type: {issue_type_to_use}"
                )
                log.info(
                    f"Debug: Available issue types: {available_issue_types}, Requested: {requested_issue_type}"
                )
                fields = {
                    "project": {"key": project_key},
                    "summary": test_case["title"],
                    "description": full_description_adf,
                    "issuetype": {"name": issue_type_to_use},
                }
                if issue_type_to_use == "Sub-task":
                    fields["parent"] = {"key": jira_story_key}
                else:
                    parent_reference_text = (
                        f"{full_description_text}\n\n**Related to:** {jira_story_key}"
                    )
                    fields["description"] = create_adf_content(parent_reference_text)
                if test_case["priority"]:
                    fields["priority"] = {"name": test_case["priority"]}
                if jira_settings.get("add_labels", True):
                    labels = [
                        "auto-generated",
                        "ai-created",
                        test_case["test_type"].lower(),
                    ]
                    if test_case.get("test_tag"):
                        labels.append(test_case["test_tag"])
                    fields["labels"] = labels
                if jira_settings.get("auto_assign", True):
                    fields["assignee"] = {"name": jira_config["Username"]}
                
                # Bulk Creation Logic: Collect fields and skip immediate creation
                if create_in_bulk:
                    log.info(f"Debug: Queueing {test_case['title']} for bulk creation")
                    bulk_fields_list.append(fields)
                    bulk_test_cases_list.append(test_case)
                    continue

                new_issue = None
                fallback_used = False
                try:
                    new_issue = jira.create_issue(fields=fields)
                    log.info(
                        f"Successfully created {fields['issuetype']['name']}: {new_issue.key}"
                    )
                except Exception as first_error:
                    error_msg = str(first_error).lower()
                    error_full = str(first_error)
                    is_invalid_issue_type = (
                        "issuetype" in error_msg
                        or "issue type" in error_msg
                        or '"invalid"' in error_full
                        or ("invalid" in error_msg)
                        or ("400" in error_full)
                    )
                    if is_invalid_issue_type:
                        log.warning(
                            f"Issue type '{fields['issuetype']['name']}' is invalid for {test_case['title']}, trying fallback issue types"
                        )
                        log.warning(f"Error details: {error_full[:500]}")
                        log.warning(f"Available issue types: {available_issue_types}")
                        fallback_created = False
                        fallback_candidates = (
                            available_issue_types
                            if available_issue_types
                            else ["Task", "Bug", "Story", "Sub-task"]
                        )
                        for fallback_type in fallback_candidates:
                            if fallback_type != fields["issuetype"]["name"]:
                                try:
                                    log.info(
                                        f"Trying fallback issue type: {fallback_type}"
                                    )
                                    if (
                                        "parent" in fields
                                        and fallback_type != "Sub-task"
                                    ):
                                        fields.pop("parent")
                                    elif (
                                        fallback_type == "Sub-task"
                                        and "parent" not in fields
                                    ):
                                        fields["parent"] = {"key": jira_story_key}
                                    fields["issuetype"] = {"name": fallback_type}
                                    if (
                                        fallback_type != "Sub-task"
                                        and "Related to:"
                                        not in str(fields["description"])
                                    ):
                                        fallback_description_text = f"{full_description_text}\n\n**Related to:** {jira_story_key}"
                                        fields["description"] = create_adf_content(
                                            fallback_description_text
                                        )
                                    new_issue = jira.create_issue(fields=fields)
                                    fallback_used = True
                                    fallback_created = True
                                    log.info(
                                        f"Successfully created {fallback_type} (fallback): {new_issue.key}"
                                    )
                                    break
                                except Exception as fallback_error:
                                    fallback_error_msg = str(fallback_error).lower()
                                    log.warning(
                                        f"Fallback to {fallback_type} also failed: {fallback_error}"
                                    )
                                    if (
                                        "issuetype" in fallback_error_msg
                                        or "issue type" in fallback_error_msg
                                        or "invalid" in fallback_error_msg
                                    ):
                                        continue
                                    continue
                        if not fallback_created:
                            log.error(
                                f"All fallback issue types failed for {test_case['title']}. Available types: {available_issue_types}"
                            )
                            raise first_error
                    elif fields["issuetype"]["name"] == "Sub-task" and (
                        "can not be sub-task" in error_msg
                        or "subtask" in error_msg
                        or "parent work item does not belong to appropriate hierarchy"
                        in error_msg
                    ):
                        log.warning(
                            f"Sub-task creation failed for {test_case['title']}, trying Task fallback"
                        )
                        if "Task" in available_issue_types:
                            try:
                                if "parent" in fields:
                                    fields.pop("parent")
                                fields["issuetype"] = {"name": "Task"}
                                if "Related to:" not in str(fields["description"]):
                                    fallback_description_text = f"{full_description_text}\n\n**Related to:** {jira_story_key}"
                                    fields["description"] = create_adf_content(
                                        fallback_description_text
                                    )
                                new_issue = jira.create_issue(fields=fields)
                                fallback_used = True
                                log.info(
                                    f"Successfully created Task (fallback): {new_issue.key}"
                                )
                            except Exception as fallback_error:
                                log.error(
                                    f"Task fallback also failed for {test_case['title']}: {fallback_error}"
                                )
                                raise fallback_error
                        else:
                            raise first_error
                    else:
                        raise first_error
                link_created = False
                if jira_settings.get("issue_type", "Sub-task") != "Sub-task":
                    try:
                        jira.create_issue_link(
                            type="Relates",
                            inwardIssue=new_issue.key,
                            outwardIssue=jira_story_key,
                            comment={
                                "body": f"Auto-generated test case for {jira_story_key}"
                            },
                        )
                        link_created = True
                        log.info(
                            f"Successfully linked {new_issue.key} to {jira_story_key}"
                        )
                    except Exception as link_error:
                        log.warning(
                            f"Could not create link between {new_issue.key} and {jira_story_key}: {link_error}"
                        )
                        try:
                            jira.create_issue_link(
                                type="Blocks",
                                inwardIssue=new_issue.key,
                                outwardIssue=jira_story_key,
                            )
                            link_created = True
                            log.info(
                                f"Successfully created 'Blocks' link between {new_issue.key} and {jira_story_key}"
                            )
                        except Exception as alt_link_error:
                            log.warning(
                                f"Alternative link creation also failed: {alt_link_error}"
                            )
                
                if include_attachments and new_issue:
                    copy_attachments_to_issue(jira, jira_story_key, new_issue.key, jira_config)
                    
                created_issues.append(
                    {
                        "key": new_issue.key,
                        "title": test_case["title"],
                        "url": f"{jira_config['JiraUrl']}browse/{new_issue.key}",
                        "issue_type": fields["issuetype"]["name"],
                        "fallback_used": fallback_used,
                        "linked_to_parent": link_created,
                        "parent_story": jira_story_key,
                    }
                )
            except Exception as e:
                error_msg = str(e)
                log.error(
                    f"Failed to create test case '{test_case['title']}': {error_msg}"
                )
                log.error(f"Error type: {type(e).__name__}")
                if hasattr(e, "response"):
                    log.error(f"Error response: {e.response}")
                failed_issues.append({"title": test_case["title"], "error": error_msg})
        
        # Execute Bulk Creation if applicable
        if create_in_bulk and bulk_fields_list:
            try:
                log.info(f"Debug: Executing bulk creation for {len(bulk_fields_list)} issues")
                bulk_results = jira.create_issues(field_list=bulk_fields_list)
                
                for i, result in enumerate(bulk_results):
                    test_case = bulk_test_cases_list[i] if i < len(bulk_test_cases_list) else {"title": "Unknown"}
                    
                    new_issue = None
                    if isinstance(result, dict):
                        error_msg = result.get('error')
                        if error_msg:
                            log.error(f"Bulk creation failed for {test_case['title']}: {error_msg}")
                            failed_issues.append({"title": test_case["title"], "error": str(error_msg)})
                            continue
                        new_issue = result.get('issue')
                    else:
                        new_issue = result
                    
                    if new_issue and hasattr(new_issue, 'key'):
                        log.info(f"Bulk created {new_issue.key} for {test_case['title']}")
                        
                        link_created = False
                        req_fields = bulk_fields_list[i] if i < len(bulk_fields_list) else {}
                        issue_type_name = req_fields.get("issuetype", {}).get("name", "Unknown")
                        
                        if issue_type_name == "Sub-task":
                             link_created = True 
                        else:
                             try:
                                jira.create_issue_link(type="Blocks", inwardIssue=new_issue.key, outwardIssue=jira_story_key)
                                link_created = True
                             except Exception as link_err:
                                log.warning(f"Bulk link failed: {link_err}")

                        if include_attachments:
                            copy_attachments_to_issue(jira, jira_story_key, new_issue.key, jira_config)

                        created_issues.append({
                            "key": new_issue.key,
                            "title": test_case["title"],
                            "url": f"{jira_config['JiraUrl']}browse/{new_issue.key}",
                            "issue_type": issue_type_name,
                            "fallback_used": False,
                            "linked_to_parent": link_created,
                            "parent_story": jira_story_key,
                        })
                    else:
                        failed_issues.append({"title": test_case["title"], "error": "Bulk creation returned invalid result"})
            except Exception as e:
                log.error(f"Bulk creation failed: {e}")
                for tc in bulk_test_cases_list:
                    failed_issues.append({"title": tc["title"], "error": f"Bulk creation failed: {str(e)}"})

        linked_count = sum(
            (1 for issue in created_issues if issue.get("linked_to_parent", False))
        )
        sub_task_count = sum(
            (1 for issue in created_issues if issue.get("issue_type") == "Sub-task")
        )
        return {
            "message": f"Successfully created {len(created_issues)} test cases in Jira",
            "created_issues": created_issues,
            "failed_issues": failed_issues,
            "total_requested": len(test_cases),
            "success_count": len(created_issues),
            "failure_count": len(failed_issues),
            "linking_summary": {
                "total_created": len(created_issues),
                "sub_tasks_created": sub_task_count,
                "linked_issues": linked_count,
                "unlinked_issues": len(created_issues) - sub_task_count - linked_count,
                "parent_story": jira_story_key,
            },
        }
    except Exception as e:
        log.error(f"Failed to create test cases in Jira: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to create test cases in Jira: {str(e)}"
        )


@enhanced_jira_router.get("/projects")
def get_jira_projects():
    active_instance = config_manager.get_active_instance()
    if not active_instance:
        raise HTTPException(
            status_code=400, detail="No active Jira instance configured"
        )
    instance_id = active_instance.get("id", "")
    key = f"{_CACHE_PREFIX}:projects:{instance_id}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        projects = jira.projects()
        result = {
            "projects": [
                {
                    "key": project.key,
                    "name": project.name,
                    "lead": getattr(project, "lead", None),
                    "projectTypeKey": getattr(project, "projectTypeKey", "Unknown"),
                }
                for project in projects
            ]
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to fetch Jira projects: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch Jira projects: {str(e)}"
        )


@enhanced_jira_router.get("/issue_types")
def get_jira_issue_types(project_key: str = Query(..., description="Jira project key")):
    key = f"{_CACHE_PREFIX}:issue_types:{project_key}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        project = jira.project(project_key)
        issue_types = project.issueTypes
        result = {
            "project_key": project_key,
            "issue_types": [
                {
                    "id": it.id,
                    "name": it.name,
                    "description": it.description or "",
                    "subtask": it.subtask,
                }
                for it in issue_types
            ],
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Failed to fetch issue types: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch issue types: {str(e)}"
        )


@enhanced_jira_router.get("/project_issue_types")
def get_project_issue_types(
    project_key: str = Query(..., description="Jira project key")
):
    key = f"{_CACHE_PREFIX}:project_issue_types:{project_key}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        project = jira.project(project_key)
        issue_types = [it.name for it in project.issueTypes]
        result = {
            "project_key": project_key,
            "issue_types": issue_types,
            "total_count": len(issue_types),
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log.error(f"Error fetching project issue types: {e}")
        raise HTTPException(
            status_code=500, detail=f"Failed to fetch project issue types: {str(e)}"
        )


@enhanced_jira_router.get("/debug_specific_issue")
def debug_specific_issue(
    issue_key: str = Query(..., description="Jira issue key to debug")
):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        try:
            issue = jira.issue(issue_key, expand="changelog,comments")
        except Exception as e:
            return {
                "error": f"Could not fetch issue {issue_key}: {str(e)}",
                "issue_key": issue_key,
                "exists": False,
            }
        issue_analysis = {
            "issue_key": issue_key,
            "exists": True,
            "summary": issue.fields.summary,
            "issue_type": issue.fields.issuetype.name,
            "status": issue.fields.status.name,
            "priority": issue.fields.priority.name if issue.fields.priority else "None",
            "project_key": issue.fields.project.key,
            "created": issue.fields.created,
            "updated": issue.fields.updated,
            "assignee": (
                issue.fields.assignee.displayName
                if issue.fields.assignee
                else "Unassigned"
            ),
            "reporter": (
                issue.fields.reporter.displayName
                if issue.fields.reporter
                else "Unknown"
            ),
            "labels": issue.fields.labels,
            "components": (
                [comp.name for comp in issue.fields.components]
                if issue.fields.components
                else []
            ),
            "filters_analysis": {},
        }
        from datetime import datetime, timedelta

        created_date = datetime.strptime(issue.fields.created.split("T")[0], "%Y-%m-%d")
        days_ago = (datetime.now() - created_date).days
        issue_analysis["filters_analysis"]["days_since_created"] = days_ago
        issue_analysis["filters_analysis"]["would_be_filtered_by_30_days"] = (
            days_ago > 30
        )
        issue_analysis["filters_analysis"]["would_be_filtered_by_7_days"] = days_ago > 7
        issue_analysis["filters_analysis"]["issue_type_analysis"] = {
            "current_type": issue.fields.issuetype.name,
            "is_story_like": any(
                (
                    keyword in issue.fields.issuetype.name.lower()
                    for keyword in ["story", "user story"]
                )
            ),
            "is_feature_like": "feature" in issue.fields.issuetype.name.lower(),
            "is_epic": issue.fields.issuetype.name == "Epic",
            "is_task_like": any(
                (
                    keyword in issue.fields.issuetype.name.lower()
                    for keyword in ["task", "testcase"]
                )
            ),
            "is_bug_like": "bug" in issue.fields.issuetype.name.lower(),
        }
        issue_analysis["filters_analysis"]["status_analysis"] = {
            "current_status": issue.fields.status.name,
            "common_statuses": ["To Do", "In Progress", "In Review", "Done", "Closed"],
            "is_common_status": issue.fields.status.name
            in ["To Do", "In Progress", "In Review", "Done", "Closed"],
        }
        issue_analysis["filters_analysis"]["priority_analysis"] = {
            "current_priority": (
                issue.fields.priority.name if issue.fields.priority else "None"
            ),
            "common_priorities": ["Highest", "High", "Medium", "Low", "Lowest"],
            "is_common_priority": (
                issue.fields.priority.name
                in ["Highest", "High", "Medium", "Low", "Lowest"]
                if issue.fields.priority
                else False
            ),
        }
        project_key = issue.fields.project.key
        test_queries = [
            {
                "name": "Basic project query",
                "jql": f'project = "{project_key}"',
                "description": "Should include all issues in project",
            },
            {
                "name": "No date filter",
                "jql": f'project = "{project_key}" ORDER BY updated DESC',
                "description": "Project query without date restrictions",
            },
            {
                "name": "Last 30 days",
                "jql": f'project = "{project_key}" AND created >= "{datetime.now() - timedelta(days=30):%Y-%m-%d}" ORDER BY updated DESC',
                "description": "Last 30 days filter",
            },
            {
                "name": "Last 90 days",
                "jql": f'project = "{project_key}" AND created >= "{datetime.now() - timedelta(days=90):%Y-%m-%d}" ORDER BY updated DESC',
                "description": "Last 90 days filter",
            },
            {
                "name": "All time",
                "jql": f'project = "{project_key}" ORDER BY updated DESC',
                "description": "All time, no date filter",
            },
        ]
        for test_query in test_queries:
            try:
                results = _search_issues_with_fallback(
                    jira, jira_config, test_query["jql"], maxResults=10
                )
                issue_found = any((iss.key == issue_key for iss in results))
                test_query["issue_found"] = issue_found
                test_query["total_results"] = len(results)
                test_query["sample_keys"] = [iss.key for iss in results[:5]]
            except Exception as e:
                test_query["error"] = str(e)
                test_query["issue_found"] = False
        issue_analysis["jql_tests"] = test_queries
        return issue_analysis
    except Exception as e:
        log.error(f"Failed to debug specific issue: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to debug specific issue: {str(e)}"
        )


@enhanced_jira_router.post("/create_issue_links")
def create_issue_links(request: Dict[str, Any]):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        parent_story_key = request.get("parent_story_key")
        test_case_keys = request.get("test_case_keys", [])
        link_type = request.get("link_type", "Relates")
        if not parent_story_key:
            raise HTTPException(status_code=400, detail="Missing parent_story_key")
        if not test_case_keys:
            raise HTTPException(status_code=400, detail="Missing test_case_keys")
        results = []
        for test_case_key in test_case_keys:
            try:
                jira.create_issue_link(
                    type=link_type,
                    inwardIssue=test_case_key,
                    outwardIssue=parent_story_key,
                    comment={
                        "body": f"Manually linked test case to {parent_story_key}"
                    },
                )
                results.append(
                    {
                        "test_case_key": test_case_key,
                        "status": "success",
                        "message": f"Successfully linked to {parent_story_key}",
                    }
                )
                log.info(f"Successfully linked {test_case_key} to {parent_story_key}")
            except Exception as e:
                results.append(
                    {
                        "test_case_key": test_case_key,
                        "status": "failed",
                        "message": str(e),
                    }
                )
                log.error(f"Failed to link {test_case_key} to {parent_story_key}: {e}")
        success_count = sum((1 for r in results if r["status"] == "success"))
        return {
            "message": f"Successfully linked {success_count}/{len(test_case_keys)} test cases",
            "results": results,
            "parent_story": parent_story_key,
            "link_type": link_type,
        }
    except Exception as e:
        log.error(f"Failed to create issue links: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to create issue links: {str(e)}"
        )


@enhanced_jira_router.get("/test_search_issues")
def test_search_issues(
    project_key: str = Query("TES", description="Project key to test")
):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        test_results = {
            "project_key": project_key,
            "jira_url": jira_config["JiraUrl"],
            "username": jira_config["Username"],
            "tests": [],
        }
        test_queries = [
            {
                "name": "Simple project query",
                "jql": f'project = "{project_key}"',
                "maxResults": 10,
            },
            {
                "name": "Project with order by",
                "jql": f'project = "{project_key}" ORDER BY updated DESC',
                "maxResults": 10,
            },
            {
                "name": "Project with created date",
                "jql": f'project = "{project_key}" AND created >= "2024-01-01" ORDER BY updated DESC',
                "maxResults": 10,
            },
            {
                "name": "All issues (no filter)",
                "jql": f'project = "{project_key}"',
                "maxResults": 100,
            },
        ]
        for test in test_queries:
            log.info(f"\n{'=' * 50}")
            log.info(f"Running test: {test['name']}")
            log.info(f"JQL: {test['jql']}")
            log.info(f"{'=' * 50}")
            try:
                issues = _search_issues_with_fallback(
                    jira, jira_config, test["jql"], maxResults=test["maxResults"]
                )
                test["success"] = True
                test["issue_count"] = len(issues)
                test["issues"] = []
                for issue in issues[:5]:
                    test["issues"].append(
                        {
                            "key": issue.key,
                            "summary": issue.fields.summary,
                            "issue_type": issue.fields.issuetype.name,
                            "status": issue.fields.status.name,
                            "created": issue.fields.created,
                            "updated": issue.fields.updated,
                        }
                    )
                log.info(f"Test passed: Found {len(issues)} issues")
            except Exception as e:
                test["success"] = False
                test["error"] = str(e)
                test["error_type"] = type(e).__name__
                log.error(f"✗ Test failed: {str(e)}")
            test_results["tests"].append(test)
        total_tests = len(test_results["tests"])
        passed_tests = sum(
            (1 for t in test_results["tests"] if t.get("success", False))
        )
        test_results["summary"] = {
            "total_tests": total_tests,
            "passed": passed_tests,
            "failed": total_tests - passed_tests,
        }
        return test_results
    except Exception as e:
        log.error(f"Failed to run search tests: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to run search tests: {str(e)}"
        )


@enhanced_jira_router.get("/debug_test_cases")
def debug_test_cases(story_key: str = Query(..., description="Jira issue key")):
    try:
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        issue = jira.issue(story_key)
        project_key = issue.fields.project.key
        debug_info = {
            "story_key": story_key,
            "project_key": project_key,
            "story_summary": issue.fields.summary,
            "story_issue_type": issue.fields.issuetype.name,
            "searches": [],
        }
        try:
            project = jira.project(project_key)
            available_issue_types = [it.name for it in project.issueTypes]
            test_case_issue_types = []
            for it_name in available_issue_types:
                it_lower = it_name.lower()
                if any(
                    (
                        keyword in it_lower
                        for keyword in [
                            "task",
                            "bug",
                            "testcase",
                            "sub-task",
                            "subtask",
                        ]
                    )
                ):
                    test_case_issue_types.append(it_name)
            if not test_case_issue_types:
                test_case_issue_types = ["Task", "Bug"]
            debug_info["available_issue_types"] = available_issue_types
            debug_info["test_case_issue_types"] = test_case_issue_types
        except Exception as e:
            debug_info["issue_type_error"] = str(e)
            test_case_issue_types = ["Task", "Bug"]
        search_queries = [
            {
                "name": "Sub-tasks only",
                "query": f'parent = "{story_key}" AND issuetype = "Sub-task"',
            },
            {"name": "All sub-tasks", "query": f'parent = "{story_key}"'},
        ]
        if test_case_issue_types:
            issue_type_filter = " OR ".join(
                [f'issuetype = "{it}"' for it in test_case_issue_types]
            )
            search_queries.append(
                {
                    "name": "Linked test cases",
                    "query": f'(description ~ "{story_key}" OR summary ~ "{story_key}") AND ({issue_type_filter}) AND project = "{project_key}"',
                }
            )
        search_queries.append(
            {
                "name": "All issues in project",
                "query": f'project = "{project_key}" ORDER BY created DESC',
            }
        )
        for search in search_queries:
            try:
                results = _search_issues_with_fallback(
                    jira, jira_config, search["query"], maxResults=10
                )
                search["results"] = [
                    {
                        "key": issue.key,
                        "summary": issue.fields.summary,
                        "issue_type": issue.fields.issuetype.name,
                        "status": issue.fields.status.name,
                        "description_preview": (
                            (issue.fields.description or "")[:100] + "..."
                            if issue.fields.description
                            else "No description"
                        ),
                    }
                    for issue in results
                ]
                search["count"] = len(results)
            except Exception as e:
                search["error"] = str(e)
                search["results"] = []
                search["count"] = 0
        debug_info["searches"] = search_queries
        return debug_info
    except Exception as e:
        log.error(f"Failed to debug test cases: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to debug test cases: {str(e)}"
        )


@enhanced_jira_router.post("/pull-jira-to-index")
async def pull_jira_to_index(request: Dict[str, Any] = Body(...)):
    try:
        project_key = request.get("project_key")
        index_name = request.get("index_name", "sdlc-demo")
        pull_mode = request.get("pull_mode", "all")
        if not project_key:
            raise HTTPException(status_code=400, detail="project_key is required")
        active_instance = config_manager.get_active_instance()
        if not active_instance:
            raise HTTPException(
                status_code=400, detail="No active Jira instance configured"
            )
        jira_config = active_instance.get("config", {})
        jira = JIRA(
            server=jira_config["JiraUrl"],
            basic_auth=(jira_config["Username"], jira_config["Jira_API_Token"]),
            options={
                "server": jira_config["JiraUrl"],
                "rest_api_version": jira_config.get("ApiVersion", "3"),
            },
        )
        log.info(
            f"Pulling test cases directly from project {project_key} using active instance: {active_instance.get('name')}"
        )
        test_case_issue_types = []
        try:
            project = jira.project(project_key)
            available_issue_types = [it.name for it in project.issueTypes]
            log.info(
                f"Available issue types in project {project_key}: {available_issue_types}"
            )
            excluded_types = ["feature", "story", "epic", "bug"]
            for it_name in available_issue_types:
                it_lower = it_name.lower()
                if any((excluded in it_lower for excluded in excluded_types)):
                    log.debug(
                        f"Excluding issue type: {it_name} (matches excluded pattern)"
                    )
                    continue
                if any(
                    (
                        keyword in it_lower
                        for keyword in [
                            "test",
                            "task",
                            "sub-task",
                            "subtask",
                            "testcase",
                        ]
                    )
                ):
                    test_case_issue_types.append(it_name)
                    log.debug(f"Including issue type as test case: {it_name}")
            if not test_case_issue_types:
                test_case_issue_types = ["Sub-task", "Test", "Test Case", "Testcase"]
                log.warning(
                    f"No specific test case types found, using fallback types: {test_case_issue_types}"
                )
        except Exception as e:
            log.warning(f"Could not fetch available issue types: {e}")
            test_case_issue_types = ["Sub-task", "Test", "Test Case", "Testcase"]
        all_test_cases = []
        for issue_type in test_case_issue_types:
            try:
                jql = f'project = "{project_key}" AND issuetype = "{issue_type}"'
                issues = _search_issues_with_fallback(
                    jira, jira_config, jql, maxResults=1000, expand="changelog"
                )
                if issues:
                    all_test_cases.extend(issues)
                    log.info(f"Found {len(issues)} test cases of type {issue_type}")
            except Exception as e:
                log.warning(f"Could not fetch {issue_type}: {e}")
                continue
        seen_keys = set()
        unique_test_cases = []
        excluded_count = 0
        for tc in all_test_cases:
            tc_key = tc.key
            if tc_key in seen_keys:
                continue
            seen_keys.add(tc_key)
            try:
                issue_type_name = tc.fields.issuetype.name.lower()
                excluded_keywords = ["feature", "story", "epic", "bug"]
                if any((excluded in issue_type_name for excluded in excluded_keywords)):
                    excluded_count += 1
                    log.info(
                        f"Excluding {tc_key} - issue type is '{tc.fields.issuetype.name}' (not a test case)"
                    )
                    continue
                valid_keywords = ["test", "task", "sub-task", "subtask", "testcase"]
                if not any((valid in issue_type_name for valid in valid_keywords)):
                    excluded_count += 1
                    log.info(
                        f"Excluding {tc_key} - issue type '{tc.fields.issuetype.name}' doesn't match test case patterns"
                    )
                    continue
                unique_test_cases.append(tc)
            except Exception as e:
                log.warning(
                    f"Could not verify issue type for {tc_key}: {e}, excluding to be safe"
                )
                excluded_count += 1
                continue
        all_test_cases = unique_test_cases
        log.info(
            f"Found {len(all_test_cases)} unique test cases in project {project_key} (excluded {excluded_count} non-test-case issues)"
        )
        if not all_test_cases:
            log.warning(f"No test cases found for project {project_key}")
            return {
                "success": False,
                "message": f"No test cases found in project {project_key}. Check if test case issue types exist.",
                "project_key": project_key,
                "test_cases_processed": 0,
                "records_uploaded": 0,
                "pull_mode": pull_mode,
            }
        records = []
        test_cases_processed = 0
        skipped_count = 0
        for tc in all_test_cases:
            try:
                tc_key = tc.key
                try:
                    issue_type_name = tc.fields.issuetype.name.lower()
                    excluded_keywords = ["feature", "story", "epic", "bug"]
                    if any(
                        (excluded in issue_type_name for excluded in excluded_keywords)
                    ):
                        log.info(
                            f"Final filter: Excluding {tc_key} - issue type is '{tc.fields.issuetype.name}' (not a test case)"
                        )
                        skipped_count += 1
                        continue
                    valid_keywords = ["test", "task", "sub-task", "subtask", "testcase"]
                    if not any((valid in issue_type_name for valid in valid_keywords)):
                        log.info(
                            f"Final filter: Excluding {tc_key} - issue type '{tc.fields.issuetype.name}' doesn't match test case patterns"
                        )
                        skipped_count += 1
                        continue
                except Exception as e:
                    log.warning(
                        f"Could not verify issue type for {tc_key}: {e}, excluding to be safe"
                    )
                    skipped_count += 1
                    continue
                tc_summary = tc.fields.summary
                tc_description = tc.fields.description or ""
                parent_story_key = None
                parent_story_title = None
                parent_story_description = None
                if hasattr(tc.fields, "parent") and tc.fields.parent:
                    parent_story_key = tc.fields.parent.key
                    if hasattr(tc.fields.parent, "fields"):
                        parent_story_title = tc.fields.parent.fields.summary
                        try:
                            parent_story = jira.issue(parent_story_key)
                            if parent_story and hasattr(
                                parent_story.fields, "description"
                            ):
                                story_desc = parent_story.fields.description
                                if (
                                    isinstance(story_desc, dict)
                                    and "content" in story_desc
                                ):
                                    parent_story_description = _extract_text_from_adf(
                                        story_desc
                                    )
                                else:
                                    parent_story_description = (
                                        str(story_desc) if story_desc else ""
                                    )
                        except Exception as e:
                            log.debug(
                                f"Could not fetch full story details for {parent_story_key}: {e}"
                            )
                if not parent_story_key and hasattr(tc.fields, "issuelinks"):
                    for link in tc.fields.issuelinks:
                        if hasattr(link, "inwardIssue"):
                            linked = link.inwardIssue
                            linked_type = linked.fields.issuetype.name.lower()
                            if "story" in linked_type and "feature" not in linked_type:
                                parent_story_key = linked.key
                                parent_story_title = linked.fields.summary
                                try:
                                    parent_story = jira.issue(parent_story_key)
                                    if parent_story and hasattr(
                                        parent_story.fields, "description"
                                    ):
                                        story_desc = parent_story.fields.description
                                        if (
                                            isinstance(story_desc, dict)
                                            and "content" in story_desc
                                        ):
                                            parent_story_description = (
                                                _extract_text_from_adf(story_desc)
                                            )
                                        else:
                                            parent_story_description = (
                                                str(story_desc) if story_desc else ""
                                            )
                                except Exception as e:
                                    log.debug(
                                        f"Could not fetch full story details for {parent_story_key}: {e}"
                                    )
                                break
                        elif hasattr(link, "outwardIssue"):
                            linked = link.outwardIssue
                            linked_type = linked.fields.issuetype.name.lower()
                            if "story" in linked_type and "feature" not in linked_type:
                                parent_story_key = linked.key
                                parent_story_title = linked.fields.summary
                                try:
                                    parent_story = jira.issue(parent_story_key)
                                    if parent_story and hasattr(
                                        parent_story.fields, "description"
                                    ):
                                        story_desc = parent_story.fields.description
                                        if (
                                            isinstance(story_desc, dict)
                                            and "content" in story_desc
                                        ):
                                            parent_story_description = (
                                                _extract_text_from_adf(story_desc)
                                            )
                                        else:
                                            parent_story_description = (
                                                str(story_desc) if story_desc else ""
                                            )
                                except Exception as e:
                                    log.debug(
                                        f"Could not fetch full story details for {parent_story_key}: {e}"
                                    )
                                break
                if pull_mode == "append_mode":
                    existing_test_case_ids = _get_existing_test_case_ids(
                        index_name, [tc_key]
                    )
                    if tc_key in existing_test_case_ids:
                        log.info(
                            f"Test case {tc_key} already exists in index, skipping (mode: append_mode)"
                        )
                        skipped_count += 1
                        continue
                if isinstance(tc_description, dict) and "content" in tc_description:
                    tc_description = _extract_text_from_adf(tc_description)
                parsed = extract_content_components(str(tc_description))
                parsed_title = parsed.get("title", "").strip()
                if tc_summary and len(tc_summary.strip()) > 5:
                    title = tc_summary.strip()
                    if (
                        parsed_title
                        and parsed_title != title
                        and (len(parsed_title) > 10)
                    ):
                        log.debug(
                            f"Title mismatch for {tc_key}: Summary='{title[:50]}' vs Parsed='{parsed_title[:50]}'"
                        )
                else:
                    title = parsed_title or "Untitled Test Case"
                parsed_desc = parsed.get("description", "").strip()
                full_desc = str(tc_description).strip()
                if (
                    parsed_desc
                    and len(parsed_desc) > 50
                    and (len(parsed_desc) < len(full_desc) * 0.8)
                ):
                    description = parsed_desc
                elif full_desc and len(full_desc) > 20:
                    description = full_desc
                else:
                    description = parsed_desc or full_desc
                preconditions = parsed.get("preconditions", [])
                test_steps = parsed.get("steps", [])
                parsed_expected = parsed.get("expected_result", "").strip()
                full_desc_str = str(tc_description).strip()
                expected_result = ""
                jira_expected_result = None
                try:
                    if hasattr(tc.fields, "customfield_10002"):
                        jira_expected_result = getattr(
                            tc.fields, "customfield_10002", None
                        )
                    for attr_name in dir(tc.fields):
                        if (
                            "expected" in attr_name.lower()
                            or "result" in attr_name.lower()
                        ):
                            if not attr_name.startswith("_") and attr_name not in [
                                "expected_result"
                            ]:
                                try:
                                    field_value = getattr(tc.fields, attr_name, None)
                                    if (
                                        field_value
                                        and isinstance(field_value, str)
                                        and (len(field_value.strip()) > 10)
                                    ):
                                        jira_expected_result = field_value.strip()
                                        log.debug(
                                            f"Found expected result in custom field '{attr_name}' for {tc_key}"
                                        )
                                        break
                                except:
                                    pass
                except Exception as e:
                    log.debug(
                        f"Could not check custom fields for expected result in {tc_key}: {e}"
                    )
                if jira_expected_result and len(jira_expected_result) > 10:
                    expected_result = jira_expected_result
                elif parsed_expected and len(parsed_expected) > 10:
                    expected_result = parsed_expected
                else:
                    extracted_expected = ""
                    summary_str = str(tc_summary).strip() if tc_summary else ""
                    if summary_str:
                        expected_patterns = [
                            "Expected Result:\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                            "Expected Outcome:\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                            "Expected:\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                            "Result:\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                            "(?:Expected Result|Expected Outcome|Expected|Result)[:\\s]+\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                            "[|;]\\s*(?:Expected|Result)[:\\s]+\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                            "[-–—]\\s*(?:Expected|Result)[:\\s]+\\s*(.+?)(?:\\s*$|\\s*[|;]|\\s*\\.\\s*$)",
                        ]
                        for pattern in expected_patterns:
                            match = re.search(
                                pattern,
                                summary_str,
                                re.IGNORECASE | re.MULTILINE | re.DOTALL,
                            )
                            if match:
                                extracted_expected = match.group(1).strip()
                                extracted_expected = re.sub(
                                    "\\*\\*", "", extracted_expected
                                )
                                extracted_expected = re.sub(
                                    "\\s+", " ", extracted_expected
                                ).strip()
                                extracted_expected = re.sub(
                                    "[|;]\\s*$", "", extracted_expected
                                ).strip()
                                if len(extracted_expected) > 10:
                                    log.debug(
                                        f"Extracted expected result from summary for {tc_key}: {extracted_expected[:50]}..."
                                    )
                                    break
                    if not extracted_expected or len(extracted_expected) < 10:
                        expected_patterns = [
                            "\\*\\*Expected Result:\\*\\*\\s*(.+?)(?=\\n\\n|\\n\\*\\*(?:Title|Description|Precondition|Step|Test|Related|$)|$)",
                            "\\*\\*Expected Outcome:\\*\\*\\s*(.+?)(?=\\n\\n|\\n\\*\\*(?:Title|Description|Precondition|Step|Test|Related|$)|$)",
                            "Expected Result:\\s*(.+?)(?=\\n\\n|\\n(?:Title|Description|Precondition|Step|Test|Related|\\*\\*|$)|$)",
                            "Expected Outcome:\\s*(.+?)(?=\\n\\n|\\n(?:Title|Description|Precondition|Step|Test|Related|\\*\\*|$)|$)",
                            "Expected:\\s*(.+?)(?=\\n\\n|\\n(?:Title|Description|Precondition|Step|Test|Related|\\*\\*|$)|$)",
                            "Result:\\s*(.+?)(?=\\n\\n|\\n(?:Title|Description|Precondition|Step|Test|Related|\\*\\*|$)|$)",
                            "(?:Expected Result|Expected Outcome|Expected|Result)[:\\s]+\\s*(.+?)(?=\\n\\n|$)",
                        ]
                        for pattern in expected_patterns:
                            match = re.search(
                                pattern,
                                full_desc_str,
                                re.IGNORECASE | re.MULTILINE | re.DOTALL,
                            )
                            if match:
                                extracted_expected = match.group(1).strip()
                                extracted_expected = re.sub(
                                    "\\*\\*", "", extracted_expected
                                )
                                extracted_expected = re.sub(
                                    "\\n+", " ", extracted_expected
                                )
                                extracted_expected = re.sub(
                                    "\\s+", " ", extracted_expected
                                ).strip()
                                if len(extracted_expected) > 10:
                                    break
                        if not extracted_expected or len(extracted_expected) < 10:
                            sections = re.split(
                                "\\n\\n+|\\n\\*\\*|\\n(?=Title:|Description:|Precondition:|Step:|Test:|Related:)",
                                full_desc_str,
                            )
                            for section in sections:
                                section_lower = section.lower().strip()
                                if (
                                    "expected" in section_lower
                                    and "result" in section_lower
                                ):
                                    for marker in [
                                        "expected result:",
                                        "expected outcome:",
                                        "expected:",
                                        "result:",
                                    ]:
                                        if marker in section_lower:
                                            idx = section_lower.find(marker)
                                            if idx >= 0:
                                                extracted_text = section[
                                                    idx + len(marker) :
                                                ].strip()
                                                extracted_text = re.sub(
                                                    "\\*\\*", "", extracted_text
                                                )
                                                extracted_text = re.sub(
                                                    "\\n+", " ", extracted_text
                                                )
                                                extracted_text = re.sub(
                                                    "\\s+", " ", extracted_text
                                                ).strip()
                                                if len(extracted_text) > 10:
                                                    extracted_expected = extracted_text
                                                    break
                                    if extracted_expected:
                                        break
                        if not extracted_expected or len(extracted_expected) < 10:
                            lines = full_desc_str.split("\n")
                            for i, line in enumerate(lines):
                                line_lower = line.lower().strip()
                                if (
                                    "expected" in line_lower
                                    and "result" in line_lower
                                    or (
                                        line_lower.startswith("expected")
                                        and ":" in line_lower
                                    )
                                    or (
                                        line_lower.startswith("result")
                                        and ":" in line_lower
                                    )
                                ):
                                    if ":" in line:
                                        parts = line.split(":", 1)
                                        if len(parts) > 1:
                                            candidate = parts[1].strip()
                                            if i + 1 < len(lines):
                                                next_line = lines[i + 1].strip()
                                                if next_line and (
                                                    not any(
                                                        (
                                                            next_line.lower().startswith(
                                                                m
                                                            )
                                                            for m in [
                                                                "title:",
                                                                "description:",
                                                                "precondition:",
                                                                "step:",
                                                                "test:",
                                                                "**",
                                                            ]
                                                        )
                                                    )
                                                ):
                                                    candidate += " " + next_line
                                            candidate = re.sub("\\*\\*", "", candidate)
                                            candidate = re.sub("\\n+", " ", candidate)
                                            candidate = re.sub(
                                                "\\s+", " ", candidate
                                            ).strip()
                                            if len(candidate) > 10:
                                                extracted_expected = candidate
                                                break
                    expected_result = (
                        extracted_expected
                        if extracted_expected and len(extracted_expected) > 10
                        else parsed_expected
                    )
                    if extracted_expected and len(extracted_expected) > 10:
                        log.debug(
                            f"Extracted expected result for {tc_key} from {('summary' if summary_str and extracted_expected in summary_str else 'description')} (length: {len(extracted_expected)})"
                        )
                if not expected_result or len(expected_result.strip()) < 5:
                    if full_desc_str:
                        lines = full_desc_str.split("\n")
                        for line in lines:
                            line_clean = line.strip()
                            if line_clean and len(line_clean) > 15:
                                line_lower = line_clean.lower()
                                if (
                                    ("expected" in line_lower or "result" in line_lower)
                                    and ":" in line_clean
                                    and (
                                        not any(
                                            (
                                                line_lower.startswith(s)
                                                for s in [
                                                    "title:",
                                                    "description:",
                                                    "precondition:",
                                                    "step:",
                                                    "test:",
                                                ]
                                            )
                                        )
                                    )
                                ):
                                    if ":" in line_clean:
                                        parts = line_clean.split(":", 1)
                                        if len(parts) > 1:
                                            candidate = parts[1].strip()
                                            if len(candidate) > 10:
                                                expected_result = candidate
                                                log.debug(
                                                    f"Found expected result via last-resort extraction for {tc_key}"
                                                )
                                                break
                if project_key in ["SA2", "IN"]:
                    log.info(
                        f"Field extraction for {tc_key} (project {project_key}): title_len={len(title)}, desc_len={len(description)}, steps_count={len(test_steps)}, expected_len={len(expected_result)}, has_expected={bool(expected_result)}, expected_preview={(expected_result[:50] if expected_result else 'NONE')}"
                    )
                preconditions_text = (
                    " ".join((str(p) for p in preconditions)) if preconditions else ""
                )
                steps_text = (
                    " ".join((str(s) for s in test_steps)) if test_steps else ""
                )
                story_info = ""
                if parent_story_key:
                    story_title_part = (
                        f"Story {parent_story_key}: {parent_story_title}"
                        if parent_story_title
                        else f"Story {parent_story_key}"
                    )
                    story_desc_part = (
                        f" {parent_story_description}"
                        if parent_story_description
                        else ""
                    )
                    story_info = f"{story_title_part}{story_desc_part}"
                combined_text = f"{story_info} {title} {description} {preconditions_text} {steps_text} {expected_result}".strip()
                embedding_url = f"{AZURE_ENDPOINT}/openai/deployments/{EMBEDDING_MODEL}/embeddings?api-version=2023-03-15-preview"
                headers = {"Content-Type": "application/json", "api-key": AZURE_API_KEY}
                embedding_response = requests.post(
                    embedding_url,
                    headers=headers,
                    json={"input": combined_text},
                    timeout=30,
                )
                if embedding_response.status_code == 200:
                    embedding = embedding_response.json()["data"][0]["embedding"]
                else:
                    log.warning(
                        f"Failed to generate embedding for {tc_key}, using zero vector"
                    )
                    embedding = [0.0] * 1536
                record = {
                    "@search.action": "upload",
                    "id": tc_key,
                    "test_case_id": tc_key,
                    "test_case_title": title,
                    "test_case_description": description,
                    "test_steps_plain_english": (
                        test_steps
                        if isinstance(test_steps, list)
                        else [steps_text] if steps_text else []
                    ),
                    "expected_result": expected_result,
                    "preconditions_text": preconditions_text,
                    "test_case_content": combined_text,
                    "content_vector": embedding,
                    "user_story_id": parent_story_key if parent_story_key else "",
                    "user_story_title": (
                        parent_story_title if parent_story_title else ""
                    ),
                    "user_story_description": (
                        parent_story_description if parent_story_description else ""
                    ),
                }
                records.append(record)
                test_cases_processed += 1
                log.info(
                    f"Processed test case {tc_key}"
                    + (
                        f" (linked to story {parent_story_key})"
                        if parent_story_key
                        else " (standalone)"
                    )
                )
            except Exception as e:
                log.error(
                    f"Error processing test case {(tc.key if hasattr(tc, 'key') else 'unknown')}: {e}"
                )
                skipped_count += 1
                continue
        if records:
            search_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{index_name}/docs/index?api-version=2024-07-01"
            search_headers = {
                "Content-Type": "application/json",
                "api-key": SEARCH_ADMIN_KEY,
            }
            batch_size = 1000
            uploaded_count = 0
            for i in range(0, len(records), batch_size):
                batch = records[i : i + batch_size]
                payload = {"value": batch}
                response = requests.post(
                    search_url, headers=search_headers, json=payload, timeout=60
                )
                if response.status_code in [200, 201]:
                    uploaded_count += len(batch)
                    log.info(
                        f"Uploaded batch {i // batch_size + 1}: {len(batch)} records"
                    )
                else:
                    log.error(
                        f"Failed to upload batch {i // batch_size + 1}: {response.status_code} - {response.text}"
                    )
            return {
                "success": True,
                "index_name": index_name,
                "test_cases_processed": test_cases_processed,
                "test_cases_skipped": skipped_count,
                "records_uploaded": uploaded_count,
                "project_key": project_key,
                "pull_mode": pull_mode,
                "instance_name": active_instance.get("name"),
                "message": f"Successfully pulled and indexed {uploaded_count} test cases directly from project {project_key} (mode: {pull_mode})",
            }
        else:
            return {
                "success": False,
                "message": f"No test cases processed in project {project_key}",
                "test_cases_processed": test_cases_processed,
                "test_cases_skipped": skipped_count,
            }
    except Exception as e:
        log.error(f"Error in pull_jira_to_index: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to pull from Jira: {str(e)}"
        )


@enhanced_jira_router.post("/clear-index")
def clear_index(request: Dict[str, Any] = Body(...)):
    try:
        index_name = request.get("index_name", "sdlc-demo")
        log.info(f"Clearing index: {index_name}")
        search_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{index_name}/docs/search?api-version=2024-07-01"
        search_headers = {
            "Content-Type": "application/json",
            "api-key": SEARCH_ADMIN_KEY,
        }
        search_body = {"search": "*", "select": "id", "top": 1000}
        all_doc_ids = []
        skip = 0
        while True:
            search_body["skip"] = skip
            response = requests.post(
                search_url, headers=search_headers, json=search_body, timeout=30
            )
            if response.status_code != 200:
                log.error(
                    f"Failed to search documents: {response.status_code} - {response.text}"
                )
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to retrieve documents: {response.text}",
                )
            search_results = response.json()
            docs = search_results.get("value", [])
            if not docs:
                break
            doc_ids = [doc.get("id") for doc in docs if doc.get("id")]
            all_doc_ids.extend(doc_ids)
            if len(docs) < 1000:
                break
            skip += 1000
        if not all_doc_ids:
            return {
                "success": True,
                "index_name": index_name,
                "documents_deleted": 0,
                "message": f"Index {index_name} is already empty",
            }
        log.info(
            f"Found {len(all_doc_ids)} documents to delete from index {index_name}"
        )
        delete_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{index_name}/docs/index?api-version=2024-07-01"
        deleted_count = 0
        batch_size = 1000
        for i in range(0, len(all_doc_ids), batch_size):
            batch_ids = all_doc_ids[i : i + batch_size]
            delete_batch = [
                {"@search.action": "delete", "id": doc_id} for doc_id in batch_ids
            ]
            delete_payload = {"value": delete_batch}
            delete_response = requests.post(
                delete_url, headers=search_headers, json=delete_payload, timeout=60
            )
            if delete_response.status_code in [200, 201]:
                deleted_count += len(batch_ids)
                log.info(
                    f"Deleted batch {i // batch_size + 1}: {len(batch_ids)} documents"
                )
            else:
                log.error(
                    f"Failed to delete batch {i // batch_size + 1}: {delete_response.status_code} - {delete_response.text}"
                )
        return {
            "success": True,
            "index_name": index_name,
            "documents_deleted": deleted_count,
            "total_documents_found": len(all_doc_ids),
            "message": f"Successfully deleted {deleted_count} documents from index {index_name}",
        }
    except Exception as e:
        log.error(f"Error in clear_index: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to clear index: {str(e)}")


def _get_existing_test_case_ids(index_name: str, test_case_ids: List[str]) -> List[str]:
    try:
        search_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{index_name}/docs/search?api-version=2024-07-01"
        search_headers = {
            "Content-Type": "application/json",
            "api-key": SEARCH_ADMIN_KEY,
        }
        if not test_case_ids:
            return []
        filter_parts = [f"test_case_id eq '{tc_id}'" for tc_id in test_case_ids]
        filter_query = " OR ".join(filter_parts)
        search_body = {"filter": filter_query, "select": "test_case_id,id", "top": 1000}
        existing_ids = []
        skip = 0
        while True:
            search_body["skip"] = skip
            response = requests.post(
                search_url, headers=search_headers, json=search_body, timeout=30
            )
            if response.status_code != 200:
                log.warning(
                    f"Failed to check existing test cases: {response.status_code} - {response.text}"
                )
                break
            search_results = response.json()
            docs = search_results.get("value", [])
            if not docs:
                break
            for doc in docs:
                test_case_id = doc.get("test_case_id")
                if test_case_id:
                    existing_ids.append(test_case_id)
            if len(docs) < 1000:
                break
            skip += 1000
        log.info(f"Found {len(existing_ids)} existing test cases in index")
        return existing_ids
    except Exception as e:
        log.error(f"Error checking existing test cases: {str(e)}")
        return []


def _extract_text_from_adf(adf_node):
    if isinstance(adf_node, str):
        return adf_node
    if isinstance(adf_node, dict):
        if adf_node.get("type") == "text":
            return adf_node.get("text", "")
        elif adf_node.get("type") == "paragraph" and "content" in adf_node:
            text_parts = [_extract_text_from_adf(item) for item in adf_node["content"]]
            return " ".join(text_parts)
        elif "content" in adf_node:
            text_parts = [_extract_text_from_adf(item) for item in adf_node["content"]]
            return " ".join(text_parts)
    if isinstance(adf_node, list):
        text_parts = [_extract_text_from_adf(item) for item in adf_node]
        return " ".join(text_parts)
    return str(adf_node)
