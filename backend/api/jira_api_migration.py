import logging
from typing import Any, Dict, List

import requests

log = logging.getLogger(__name__)


class JiraAPIMigration:

    def __init__(self, jira_url: str, username: str, api_token: str):
        self.jira_url = jira_url.rstrip("/")
        self.username = username
        self.api_token = api_token
        self.auth = (username, api_token)
        self.headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }

    def search_issues_migrated(
        self,
        jql_query: str,
        max_results: int = 100,
        start_at: int = 0,
        fields: List[str] = None,
        expand: List[str] = None,
    ) -> Dict[str, Any]:
        try:
            search_url = f"{self.jira_url}/rest/api/3/search/jql"
            payload = {"jql": jql_query, "maxResults": max_results}
            log.info(f"Using new JQL endpoint: {search_url}")
            log.info(f"JQL Query: {jql_query}")
            log.info(f"Payload: {payload}")
            response = requests.post(
                search_url,
                json=payload,
                auth=self.auth,
                headers=self.headers,
                timeout=30,
            )
            if response.status_code == 200:
                data = response.json()
                log.info(f"Successfully retrieved {len(data.get('issues', []))} issues")
                return data
            else:
                error_msg = (
                    f"JQL search failed: {response.status_code} - {response.text}"
                )
                log.error(error_msg)
                raise Exception(error_msg)
        except Exception as e:
            log.error(f"JQL search error: {str(e)}")
            raise e

    def convert_to_jira_objects(self, search_data: Dict[str, Any]) -> List[Any]:
        issues = []
        for issue_data in search_data.get("issues", []):
            mock_issue = self._create_mock_issue(issue_data)
            issues.append(mock_issue)
        return issues

    def _create_mock_issue(self, issue_data: Dict[str, Any]) -> Any:

        class MockIssue:

            def __init__(self, data):
                self.key = data["key"]
                self.id = data.get("id", "")
                self.self = data.get("self", "")
                self.fields = MockFields(data["fields"])
                self.raw = data

        class MockFields:

            def __init__(self, fields_data):
                self.summary = fields_data.get("summary", "")
                self.description = self._convert_html_to_text(
                    fields_data.get("description", "")
                )
                self.status = MockStatus(fields_data.get("status", {}))
                self.assignee = MockUser(fields_data.get("assignee", {}))
                self.reporter = MockUser(fields_data.get("reporter", {}))
                self.issuetype = MockIssueType(fields_data.get("issuetype", {}))
                self.project = MockProject(fields_data.get("project", {}))
                self.priority = MockPriority(fields_data.get("priority", {}))
                self.created = fields_data.get("created", "")
                self.updated = fields_data.get("updated", "")
                self.labels = fields_data.get("labels", [])
                self.components = [
                    MockComponent(comp) for comp in fields_data.get("components", [])
                ]
                self.fixVersions = [
                    MockVersion(v) for v in fields_data.get("fixVersions", [])
                ]
                self.versions = [
                    MockVersion(v) for v in fields_data.get("versions", [])
                ]
                if "comment" in fields_data:
                    self.comment = MockComment(fields_data["comment"])
                else:
                    self.comment = None
                if "attachment" in fields_data:
                    self.attachment = [
                        MockAttachment(att) for att in fields_data["attachment"]
                    ]
                else:
                    self.attachment = []

            def _convert_html_to_text(self, html_content):
                if not html_content:
                    return ""
                try:
                    from bs4 import BeautifulSoup

                    soup = BeautifulSoup(str(html_content), "html.parser")
                    return soup.get_text().strip()
                except:
                    return str(html_content)

        class MockStatus:

            def __init__(self, status_data):
                self.name = status_data.get("name", "Unknown")
                self.id = status_data.get("id", "")
                self.description = status_data.get("description", "")

        class MockUser:

            def __init__(self, user_data):
                if user_data:
                    self.displayName = user_data.get("displayName", "Unknown")
                    self.emailAddress = user_data.get("emailAddress", "")
                    self.name = user_data.get("name", "")
                    self.active = user_data.get("active", True)
                else:
                    self.displayName = "Unassigned"
                    self.emailAddress = ""
                    self.name = ""
                    self.active = False

        class MockIssueType:

            def __init__(self, type_data):
                self.name = type_data.get("name", "Unknown")
                self.id = type_data.get("id", "")
                self.description = type_data.get("description", "")
                self.subtask = type_data.get("subtask", False)

        class MockProject:

            def __init__(self, project_data):
                self.key = project_data.get("key", "Unknown")
                self.id = project_data.get("id", "")
                self.name = project_data.get("name", "Unknown")
                self.projectTypeKey = project_data.get("projectTypeKey", "unknown")

        class MockPriority:

            def __init__(self, priority_data):
                self.name = priority_data.get("name", "Medium")
                self.id = priority_data.get("id", "")

        class MockComponent:

            def __init__(self, comp_data):
                self.name = comp_data.get("name", "Unknown")
                self.id = comp_data.get("id", "")
                self.description = comp_data.get("description", "")

        class MockVersion:

            def __init__(self, version_data):
                self.name = version_data.get("name", "Unknown")
                self.id = version_data.get("id", "")
                self.description = version_data.get("description", "")
                self.released = version_data.get("released", False)

        class MockComment:

            def __init__(self, comment_data):
                self.comments = []
                self.maxResults = comment_data.get("maxResults", 0)
                self.total = comment_data.get("total", 0)
                for comment in comment_data.get("comments", []):
                    self.comments.append(MockCommentItem(comment))

        class MockCommentItem:

            def __init__(self, comment_item_data):
                self.id = comment_item_data.get("id", "")
                self.body = self._convert_html_to_text(
                    comment_item_data.get("body", "")
                )
                self.created = comment_item_data.get("created", "")
                self.updated = comment_item_data.get("updated", "")
                self.author = MockUser(comment_item_data.get("author", {}))

            def _convert_html_to_text(self, html_content):
                if not html_content:
                    return ""
                try:
                    from bs4 import BeautifulSoup

                    soup = BeautifulSoup(str(html_content), "html.parser")
                    return soup.get_text().strip()
                except:
                    return str(html_content)

        class MockAttachment:

            def __init__(self, attachment_data):
                self.id = attachment_data.get("id", "")
                self.filename = attachment_data.get("filename", "")
                self.size = attachment_data.get("size", 0)
                self.created = attachment_data.get("created", "")
                self.author = MockUser(attachment_data.get("author", {}))

        return MockIssue(issue_data)


def search_issues_with_migration(
    jira_instance,
    jql_query: str,
    max_results: int = 100,
    start_at: int = 0,
    fields: List[str] = None,
    expand: List[str] = None,
) -> List[Any]:
    try:
        return jira_instance.search_issues(
            jql_query,
            maxResults=max_results,
            startAt=start_at,
            fields=fields,
            expand=expand,
        )
    except Exception as e:
        error_str = str(e).lower()
        is_deprecated_api = (
            "410" in error_str
            and ("search" in error_str or "removed" in error_str)
            and ("migrate" in error_str)
        )
        is_invalid_payload = "400" in error_str and (
            "invalid request payload" in error_str or "jql search failed" in error_str
        )
        if is_deprecated_api or is_invalid_payload:
            log.info("Detected API issue, migrating to new JQL endpoint")
            jira_url = jira_instance._options.get("server", "")
            auth = jira_instance._options.get("basic_auth", ("", ""))
            (username, api_token) = auth
            migration = JiraAPIMigration(jira_url, username, api_token)
            search_data = migration.search_issues_migrated(
                jql_query, max_results, 0, None, None
            )
            return migration.convert_to_jira_objects(search_data)
        else:
            raise e
