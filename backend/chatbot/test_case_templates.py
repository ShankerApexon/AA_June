from typing import Any, Dict, List

SAMPLE_TEST_DATA = {
    "user_credentials": {
        "valid_username": "testuser@example.com",
        "valid_password": "SecureP@ss123",
        "invalid_username": "invalid@test",
        "invalid_password": "123",
        "empty_username": "",
        "empty_password": "",
        "admin_username": "admin@assurealpha.com",
        "admin_password": "Admin@123",
    },
    "jira": {
        "project_key": "AA",
        "epic_id": "AA-100",
        "story_id": "AA-150",
        "jira_url": "https://company.atlassian.net",
        "api_token": "ATATT3xFfGF0xxxx",
        "invalid_project_key": "INVALID123",
        "invalid_url": "not-a-url",
    },
    "test_case": {
        "title": "Verify login functionality with valid credentials",
        "description": "User should be able to login with valid username and password",
        "priority": "High",
        "type": "Functional",
        "steps": [
            "Navigate to login page",
            "Enter valid username",
            "Enter valid password",
            "Click login button",
        ],
        "expected_result": "User is redirected to dashboard",
        "preconditions": "User account exists in the system",
    },
    "requirements": {
        "sample_text": "As a user, I want to login to the application so that I can access my dashboard.",
        "sample_file_path": "requirements/user_story_001.docx",
        "sample_jira_story": "AA-101: Implement user authentication module",
    },
    "settings": {
        "default_priority": "High",
        "api_timeout": 30,
        "email_notification": True,
        "auto_save": True,
    },
    "model_configuration": {
        "model_name": "gpt-4-32k",
        "api_version": "2023-07-01-preview",
        "api_base": "https://genaimodels.openai.azure.com/",
        "temperature": 0.7,
        "max_tokens": 4000,
    },
}
TEST_CASE_TEMPLATES = {
    "login": [
        {
            "id": "TC_LOGIN_001",
            "title": "Successful Login with Valid Credentials",
            "description": "Verify user can login with valid username and password",
            "preconditions": "User account exists and is active",
            "steps": [
                "Navigate to login page",
                "Enter valid username: testuser@example.com",
                "Enter valid password: SecureP@ss123",
                "Click Login button",
            ],
            "test_data": {
                "username": "testuser@example.com",
                "password": "SecureP@ss123",
            },
            "expected_result": "User is redirected to the dashboard",
            "priority": "High",
        },
        {
            "id": "TC_LOGIN_002",
            "title": "Failed Login with Invalid Password",
            "description": "Verify error message when login with invalid password",
            "preconditions": "User account exists",
            "steps": [
                "Navigate to login page",
                "Enter valid username: testuser@example.com",
                "Enter invalid password: wrongpassword",
                "Click Login button",
            ],
            "test_data": {
                "username": "testuser@example.com",
                "password": "wrongpassword",
            },
            "expected_result": "Error message displayed: Invalid credentials",
            "priority": "High",
        },
        {
            "id": "TC_LOGIN_003",
            "title": "Login with Empty Fields",
            "description": "Verify validation when submitting empty login form",
            "preconditions": "None",
            "steps": [
                "Navigate to login page",
                "Leave username field empty",
                "Leave password field empty",
                "Click Login button",
            ],
            "test_data": {"username": "", "password": ""},
            "expected_result": "Validation errors displayed for required fields",
            "priority": "Medium",
        },
    ],
    "jira_configuration": [
        {
            "id": "TC_JIRA_001",
            "title": "Configure Jira Integration Successfully",
            "description": "Verify Jira integration can be configured with valid credentials",
            "preconditions": "Admin user is logged in",
            "steps": [
                "Navigate to Sidebar > System Settings > Jira Configuration",
                "Enter Jira URL: https://company.atlassian.net",
                "Enter Email: admin@company.com",
                "Enter API Token: ATATT3xFfGF0xxxx",
                "Enter Project Key: AA",
                "Click Save Configuration",
            ],
            "test_data": {
                "jira_url": "https://company.atlassian.net",
                "email": "admin@company.com",
                "api_token": "ATATT3xFfGF0xxxx",
                "project_key": "AA",
            },
            "expected_result": "Success message: Jira configuration saved successfully",
            "priority": "High",
        },
        {
            "id": "TC_JIRA_002",
            "title": "Test Jira Connection",
            "description": "Verify connection test works with valid Jira credentials",
            "preconditions": "Jira credentials are configured",
            "steps": [
                "Navigate to Jira Configuration page",
                "Click Test Connection button",
            ],
            "test_data": {},
            "expected_result": "Connection test successful message displayed",
            "priority": "High",
        },
    ],
    "generate_test_cases": [
        {
            "id": "TC_GEN_001",
            "title": "Generate Test Cases from Pasted Requirements",
            "description": "Verify test cases are generated from pasted requirement text",
            "preconditions": "User is logged in",
            "steps": [
                "Navigate to Sidebar > Generate Test Cases > Paste Requirements",
                "Paste requirement text: 'As a user, I want to login to the application'",
                "Click Generate button",
                "Wait for processing to complete",
            ],
            "test_data": {
                "requirement_text": "As a user, I want to login to the application so that I can access my dashboard."
            },
            "expected_result": "Test cases are generated and displayed in the table",
            "priority": "High",
        },
        {
            "id": "TC_GEN_002",
            "title": "Generate Test Cases from Uploaded File",
            "description": "Verify test cases are generated from uploaded document",
            "preconditions": "User is logged in, valid requirement document available",
            "steps": [
                "Navigate to Sidebar > Generate Test Cases > Upload Requirements",
                "Click Browse and select requirements.docx",
                "Click Upload",
                "Wait for processing to complete",
            ],
            "test_data": {
                "file_name": "requirements.docx",
                "file_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            },
            "expected_result": "Test cases are generated from the uploaded document",
            "priority": "High",
        },
    ],
    "export_test_cases": [
        {
            "id": "TC_EXP_001",
            "title": "Export Test Cases to Excel",
            "description": "Verify test cases can be exported to Excel format",
            "preconditions": "Test cases are present in the system",
            "steps": [
                "Navigate to Sidebar > Export & Import > Export Test Cases",
                "Select test cases to export",
                "Choose Excel format",
                "Click Export button",
            ],
            "test_data": {"format": "xlsx", "selected_count": 10},
            "expected_result": "Excel file is downloaded with all selected test cases",
            "priority": "Medium",
        }
    ],
    "model_configuration": [
        {
            "id": "TC_MODEL_001",
            "title": "Configure AI Model Settings",
            "description": "Verify AI model can be configured with valid parameters",
            "preconditions": "Admin user is logged in",
            "steps": [
                "Navigate to Sidebar > System Settings > Model Configuration",
                "Enter Model Name: gpt-4-32k",
                "Enter API Base URL: https://genaimodels.openai.azure.com/",
                "Enter API Key: sk-xxxx...",
                "Enter API Version: 2023-07-01-preview",
                "Click Save",
            ],
            "test_data": {
                "model_name": "gpt-4-32k",
                "api_base": "https://genaimodels.openai.azure.com/",
                "api_version": "2023-07-01-preview",
            },
            "expected_result": "Model configuration saved successfully",
            "priority": "High",
        }
    ],
    "general_settings": [
        {
            "id": "TC_SET_001",
            "title": "Update Default Priority Setting",
            "description": "Verify default priority can be changed",
            "preconditions": "User is logged in",
            "steps": [
                "Navigate to Sidebar > System Settings > General Settings",
                "Change Default Priority dropdown to 'Medium'",
                "Click Save Settings",
            ],
            "test_data": {"default_priority": "Medium"},
            "expected_result": "Settings saved successfully, new test cases use Medium priority",
            "priority": "Medium",
        },
        {
            "id": "TC_SET_002",
            "title": "Configure API Timeout",
            "description": "Verify API timeout can be configured",
            "preconditions": "User is logged in",
            "steps": [
                "Navigate to General Settings",
                "Set API Timeout to 60 seconds",
                "Click Save",
            ],
            "test_data": {"api_timeout": 60},
            "expected_result": "API timeout is updated to 60 seconds",
            "priority": "Low",
        },
    ],
}


def get_test_case_template(functionality: str) -> List[Dict[str, Any]]:
    functionality_lower = functionality.lower()
    for key, templates in TEST_CASE_TEMPLATES.items():
        if key in functionality_lower or functionality_lower in key:
            return templates
    keywords_map = {
        "login": ["login", "signin", "sign in", "authentication", "credential"],
        "jira_configuration": ["jira", "atlassian", "integration"],
        "generate_test_cases": [
            "generate",
            "create",
            "paste",
            "upload",
            "requirements",
        ],
        "export_test_cases": ["export", "download", "excel", "csv"],
        "model_configuration": ["model", "ai", "openai", "azure", "llm", "gpt"],
        "general_settings": [
            "settings",
            "general",
            "priority",
            "timeout",
            "notification",
        ],
    }
    for key, keywords in keywords_map.items():
        if any((kw in functionality_lower for kw in keywords)):
            return TEST_CASE_TEMPLATES.get(key, [])
    return []


def get_sample_data_for_functionality(functionality: str) -> Dict[str, Any]:
    functionality_lower = functionality.lower()
    if any((kw in functionality_lower for kw in ["login", "auth", "credential"])):
        return SAMPLE_TEST_DATA["user_credentials"]
    elif any((kw in functionality_lower for kw in ["jira", "atlassian"])):
        return SAMPLE_TEST_DATA["jira"]
    elif any((kw in functionality_lower for kw in ["test case", "generate"])):
        return SAMPLE_TEST_DATA["test_case"]
    elif any((kw in functionality_lower for kw in ["requirement", "story"])):
        return SAMPLE_TEST_DATA["requirements"]
    elif any((kw in functionality_lower for kw in ["setting", "config"])):
        return SAMPLE_TEST_DATA["settings"]
    elif any((kw in functionality_lower for kw in ["model", "ai", "openai"])):
        return SAMPLE_TEST_DATA["model_configuration"]
    return {}


def format_test_cases_for_display(templates: List[Dict[str, Any]]) -> str:
    if not templates:
        return ""
    output = "**Sample Test Cases:**\n\n"
    for tc in templates:
        output += f"**Test Case: [{tc['id']}] - {tc['title']}**\n"
        output += f"- **Description:** {tc['description']}\n"
        output += f"- **Preconditions:** {tc['preconditions']}\n"
        output += "- **Test Steps:**\n"
        for i, step in enumerate(tc["steps"], 1):
            output += f"  {i}. {step}\n"
        output += "- **Test Data:**\n"
        for key, value in tc["test_data"].items():
            output += f"  - {key}: {value}\n"
        output += f"- **Expected Result:** {tc['expected_result']}\n"
        output += f"- **Priority:** {tc['priority']}\n\n"
    return output


API_PAYLOAD_SAMPLES = {
    "login": {
        "endpoint": "POST /api/auth/login",
        "description": "Authenticate user and get access token",
        "request": {"username": "user@example.com", "password": "SecureP@ss123"},
        "response_success": {
            "status": 200,
            "data": {
                "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
                "token_type": "bearer",
                "expires_in": 3600,
                "user": {
                    "id": "user-uuid-123",
                    "email": "user@example.com",
                    "role": "admin",
                },
            },
        },
        "response_error": {"status": 401, "error": "Invalid credentials"},
    },
    "generate_test_cases": {
        "endpoint": "POST /api/generate-tests",
        "description": "Generate test cases from requirements",
        "request": {
            "requirements": "As a user, I want to login to the application so that I can access my dashboard.",
            "format": "detailed",
            "priority": "High",
            "test_type": "functional",
        },
        "response_success": {
            "status": 200,
            "data": {
                "test_cases": [
                    {
                        "id": "TC001",
                        "title": "Verify successful login",
                        "steps": [
                            "Navigate to login",
                            "Enter credentials",
                            "Click submit",
                        ],
                        "expected_result": "User logged in successfully",
                        "priority": "High",
                    }
                ],
                "count": 1,
            },
        },
    },
    "jira_configuration": {
        "endpoint": "POST /api/jira/configure",
        "description": "Configure Jira integration settings",
        "request": {
            "jira_url": "https://company.atlassian.net",
            "email": "admin@company.com",
            "api_token": "ATATT3xFfGF0xxxxxxxxxxxxxx",
            "project_key": "AA",
        },
        "response_success": {
            "status": 200,
            "message": "Jira configuration saved successfully",
            "connection_status": "connected",
        },
    },
    "jira_import": {
        "endpoint": "POST /api/jira/import",
        "description": "Import stories from Jira",
        "request": {
            "project_key": "AA",
            "jql": "project = AA AND type = Story AND status = 'To Do'",
            "max_results": 50,
        },
        "response_success": {
            "status": 200,
            "data": {
                "stories": [
                    {
                        "key": "AA-101",
                        "summary": "Implement user authentication",
                        "description": "As a user, I want to login...",
                        "status": "To Do",
                        "priority": "High",
                    }
                ],
                "total": 1,
            },
        },
    },
    "export_test_cases": {
        "endpoint": "POST /api/export",
        "description": "Export test cases to file",
        "request": {
            "test_case_ids": ["TC001", "TC002", "TC003"],
            "format": "xlsx",
            "include_steps": True,
            "include_data": True,
        },
        "response_success": {
            "status": 200,
            "data": {
                "download_url": "/api/download/export_12345.xlsx",
                "file_name": "test_cases_export.xlsx",
                "expires_in": 3600,
            },
        },
    },
    "model_configuration": {
        "endpoint": "POST /api/settings/model",
        "description": "Configure AI model settings",
        "request": {
            "api_type": "azure",
            "api_base": "https://genaimodels.openai.azure.com/",
            "api_key": "sk-xxxxxxxxxxxxxxxx",
            "api_version": "2023-07-01-preview",
            "engine": "gpt-4-32k",
            "temperature": 0.7,
            "max_tokens": 4000,
        },
        "response_success": {
            "status": 200,
            "message": "Model configuration saved successfully",
        },
    },
    "general_settings": {
        "endpoint": "POST /api/settings/general",
        "description": "Update general application settings",
        "request": {
            "default_priority": "High",
            "auto_save": True,
            "email_notifications": True,
            "api_timeout": 30,
            "slack_integration": False,
        },
        "response_success": {"status": 200, "message": "Settings saved successfully"},
    },
    "chatbot_ask": {
        "endpoint": "POST /api/chatbot/ask",
        "description": "Ask a question to the project chatbot",
        "request": {"query": "Where can I find the login functionality?"},
        "response_success": {
            "status": 200,
            "data": {
                "answer": "The login functionality is in...",
                "sources": [
                    "backend/auth/service.py",
                    "react_frontend/src/components/Login.jsx",
                ],
                "ui_navigation": ["Login Page"],
            },
        },
    },
    "sync_jira": {
        "endpoint": "POST /api/jira/sync",
        "description": "Sync test cases with Jira",
        "request": {
            "project_key": "AA",
            "test_case_ids": ["TC001", "TC002"],
            "sync_direction": "push",
            "create_if_missing": True,
        },
        "response_success": {
            "status": 200,
            "data": {
                "synced_count": 2,
                "created_count": 1,
                "updated_count": 1,
                "errors": [],
            },
        },
    },
    "upload_requirements": {
        "endpoint": "POST /api/requirements/upload",
        "description": "Upload requirements document",
        "request": {
            "file": "<binary file data>",
            "file_name": "requirements.docx",
            "parse_images": True,
        },
        "response_success": {
            "status": 200,
            "data": {
                "document_id": "doc-uuid-123",
                "extracted_stories": 5,
                "status": "processed",
            },
        },
    },
    "test_data_generator": {
        "endpoint": "POST /api/test-data/generate",
        "description": "Generate synthetic test data",
        "request": {
            "schema": {
                "name": "string",
                "email": "email",
                "age": "integer(18-65)",
                "phone": "phone",
            },
            "count": 10,
            "format": "json",
        },
        "response_success": {
            "status": 200,
            "data": [
                {
                    "name": "John Doe",
                    "email": "john.doe@example.com",
                    "age": 32,
                    "phone": "+1-555-0123",
                },
                {
                    "name": "Jane Smith",
                    "email": "jane.smith@example.com",
                    "age": 28,
                    "phone": "+1-555-0456",
                },
            ],
        },
    },
}


def get_api_payload_sample(api_name: str) -> Dict[str, Any]:
    api_name_lower = api_name.lower()
    for key in API_PAYLOAD_SAMPLES:
        if key in api_name_lower or api_name_lower in key:
            return API_PAYLOAD_SAMPLES[key]
    keywords_map = {
        "login": ["login", "auth", "authenticate", "signin", "sign in"],
        "generate_test_cases": ["generate", "create test", "test case"],
        "jira_configuration": ["jira config", "configure jira", "jira setup"],
        "jira_import": ["jira import", "import from jira", "fetch jira"],
        "export_test_cases": ["export", "download"],
        "model_configuration": ["model", "ai config", "openai", "azure"],
        "general_settings": ["settings", "general", "preferences"],
        "chatbot_ask": ["chatbot", "ask", "chat"],
        "sync_jira": ["sync", "jira sync", "push jira"],
        "upload_requirements": ["upload", "requirements", "document"],
        "test_data_generator": ["test data", "synthetic", "generate data", "mock data"],
    }
    for key, keywords in keywords_map.items():
        if any((kw in api_name_lower for kw in keywords)):
            return API_PAYLOAD_SAMPLES.get(key, {})
    return {}


def format_api_payload_for_display(payload: Dict[str, Any]) -> str:
    if not payload:
        return ""
    import json

    output = f"**API Endpoint:** `{payload.get('endpoint', 'N/A')}`\n"
    output += f"**Description:** {payload.get('description', 'N/A')}\n\n"
    output += "**Request Payload:**\n```json\n"
    output += json.dumps(payload.get("request", {}), indent=2)
    output += "\n```\n\n"
    output += "**Success Response:**\n```json\n"
    output += json.dumps(payload.get("response_success", {}), indent=2)
    output += "\n```\n"
    if "response_error" in payload:
        output += "\n**Error Response:**\n```json\n"
        output += json.dumps(payload.get("response_error", {}), indent=2)
        output += "\n```\n"
    return output


def get_all_api_endpoints() -> str:
    output = "**Available API Endpoints:**\n\n"
    for key, data in API_PAYLOAD_SAMPLES.items():
        output += f"- `{data['endpoint']}` - {data['description']}\n"
    return output
