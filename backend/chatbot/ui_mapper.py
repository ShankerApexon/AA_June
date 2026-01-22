from typing import Any, Dict, List, Optional

UI_NAVIGATION_MAP: Dict[str, Dict[str, Any]] = {
    "paste_requirements": {
        "path": ["Sidebar", "Generate Test Cases", "Paste Requirements"],
        "description": "Paste requirements text directly to generate test cases. You can paste user stories or requirements and the system will generate test cases from them.",
        "url": "/generate/paste-requirements",
        "keywords": [
            "paste",
            "requirements",
            "text",
            "user stories",
            "generate",
            "test cases",
        ],
    },
    "upload_requirements": {
        "path": ["Sidebar", "Generate Test Cases", "Upload Requirements"],
        "description": "Upload requirement documents (Word, PDF, etc.) to generate test cases automatically.",
        "url": "/generate/upload-requirements",
        "keywords": ["upload", "file", "document", "requirements", "word", "pdf"],
    },
    "import_from_jira": {
        "path": ["Sidebar", "Generate Test Cases", "Import from Jira"],
        "description": "Import user stories and requirements directly from Jira to generate test cases.",
        "url": "/generate/import-jira",
        "keywords": ["jira", "import", "stories", "epics", "tickets"],
    },
    "sync_jira_data": {
        "path": ["Sidebar", "Test Amplifier", "Sync Jira Data"],
        "description": "Synchronize test cases with Jira. Push generated test cases to Jira or pull updates.",
        "url": "/amplifier/sync-jira",
        "keywords": ["sync", "jira", "synchronize", "push", "pull"],
    },
    "more_test_cases": {
        "path": ["Sidebar", "Test Amplifier", "More Test Cases"],
        "description": "Generate additional test cases from existing ones. Amplify your test coverage by creating variations and edge cases.",
        "url": "/amplifier/more-test-cases",
        "keywords": [
            "more",
            "additional",
            "amplify",
            "variations",
            "edge cases",
            "expand",
        ],
    },
    "coverage_analysis": {
        "path": ["Sidebar", "Test Amplifier", "Coverage Analysis"],
        "description": "Analyze test coverage to identify gaps in your test suite.",
        "url": "/amplifier/coverage",
        "keywords": ["coverage", "analysis", "gaps", "missing", "tests"],
    },
    "duplication_analysis": {
        "path": ["Sidebar", "Test Amplifier", "Duplication Analysis"],
        "description": "Find and remove duplicate test cases to optimize your test suite.",
        "url": "/amplifier/duplication",
        "keywords": ["duplicate", "duplication", "remove", "optimize", "redundant"],
    },
    "author_scripts": {
        "path": ["Sidebar", "Script Authoring", "Author Scripts"],
        "description": "Create automation scripts from test cases. Generate Playwright, Selenium, or other automation framework scripts.",
        "url": "/script/author",
        "keywords": [
            "author",
            "scripts",
            "automation",
            "playwright",
            "selenium",
            "create",
        ],
    },
    "test_script_from_artifacts": {
        "path": ["Sidebar", "Script Authoring", "Test Script from existing artifacts"],
        "description": "Generate test scripts from existing test artifacts like manual test cases or test documentation.",
        "url": "/script/from-artifacts",
        "keywords": ["artifacts", "existing", "convert", "manual", "documentation"],
    },
    "migration_to_playwright": {
        "path": ["Sidebar", "Script Authoring", "Migration to Playwright"],
        "description": "Migrate existing automation scripts to Playwright framework.",
        "url": "/script/migration",
        "keywords": ["migration", "playwright", "convert", "upgrade", "framework"],
    },
    "export_test_cases": {
        "path": ["Sidebar", "Export & Import", "Export Test Cases"],
        "description": "Export generated test cases to various formats like Excel, CSV, or Jira.",
        "url": "/export/test-cases",
        "keywords": ["export", "download", "excel", "csv", "test cases"],
    },
    "import_test_cases": {
        "path": ["Sidebar", "Export & Import", "Import Test Cases"],
        "description": "Import existing test cases from Excel, CSV, or other sources.",
        "url": "/import/test-cases",
        "keywords": ["import", "upload", "excel", "csv", "existing"],
    },
    "test_data_generator": {
        "path": ["Sidebar", "Synthetic Test Data", "Test Data Generator"],
        "description": "Generate synthetic test data for your test cases. Create realistic mock data for testing.",
        "url": "/synthetic/generator",
        "keywords": ["synthetic", "data", "generator", "mock", "fake", "test data"],
    },
    "model_configuration": {
        "path": ["Sidebar", "System Settings", "Model Configuration"],
        "description": "Configure AI model settings including API endpoints, model selection, and parameters.",
        "url": "/settings/model",
        "keywords": ["model", "configuration", "ai", "api", "openai", "azure", "llm"],
    },
    "general_settings": {
        "path": ["Sidebar", "System Settings", "General Settings"],
        "description": "Configure general application settings including default priority, auto-save, email notifications, API timeout, and integration settings (Slack).",
        "url": "/settings/general",
        "keywords": [
            "general",
            "settings",
            "priority",
            "auto-save",
            "notifications",
            "timeout",
            "preferences",
        ],
        "options": [
            "Default Priority (Low/Medium/High/Critical)",
            "Auto Save",
            "Email Notifications",
            "Slack Integration",
            "API Timeout (seconds)",
        ],
    },
    "jira_configuration": {
        "path": ["Sidebar", "System Settings", "Jira Configuration"],
        "description": "Configure Jira integration settings including server URL, credentials, and project mapping.",
        "url": "/settings/jira",
        "keywords": [
            "jira",
            "configuration",
            "integration",
            "server",
            "credentials",
            "project",
        ],
    },
    "admin_management": {
        "path": ["Sidebar", "System Settings", "Admin Management"],
        "description": "Manage users, roles, and permissions. Add or remove admin users.",
        "url": "/settings/admin",
        "keywords": ["admin", "management", "users", "roles", "permissions", "access"],
    },
    "domain_management": {
        "path": ["Sidebar", "System Settings", "Domain Management"],
        "description": "Manage domain-specific configurations and settings.",
        "url": "/settings/domain",
        "keywords": ["domain", "management", "configuration", "specific"],
    },
    "default_index": {
        "path": [
            "Sidebar",
            "System Settings",
            "Jira Configuration",
            "Index Settings Tab",
        ],
        "description": "The default index setting is located in Jira Configuration page under the 'Index Settings' tab. This controls which vector index is used by default when saving and retrieving test cases. You can select from available indexes and save the default.",
        "url": "/settings/jira",
        "keywords": [
            "default",
            "index",
            "configuration",
            "settings",
            "change",
            "update",
            "vector",
        ],
    },
    "index_settings": {
        "path": [
            "Sidebar",
            "System Settings",
            "Jira Configuration",
            "Index Settings Tab",
        ],
        "description": "Index settings are found in Jira Configuration under the 'Index Settings' tab. This includes: selecting available indexes, setting the default index, and managing index configurations.",
        "url": "/settings/jira",
        "keywords": [
            "index",
            "settings",
            "search",
            "vector",
            "embeddings",
            "configuration",
            "change",
        ],
    },
    "change_index": {
        "path": [
            "Sidebar",
            "System Settings",
            "Jira Configuration",
            "Index Settings Tab",
        ],
        "description": "To change the default index: 1) Go to Sidebar > System Settings > Jira Configuration, 2) Click on the 'Index Settings' tab, 3) Select the desired index from the dropdown, 4) Click 'Save Default Index'.",
        "url": "/settings/jira",
        "keywords": ["change", "index", "switch", "update", "default", "modify"],
    },
    "login": {
        "path": ["Login Page"],
        "description": "The login page where users authenticate with username and password.",
        "url": "/login",
        "keywords": [
            "login",
            "signin",
            "authenticate",
            "credentials",
            "username",
            "password",
        ],
    },
    "logout": {
        "path": ["Sidebar", "Logout Button"],
        "description": "The logout button is located at the bottom of the sidebar. Click it to sign out of the application.",
        "url": "/logout",
        "keywords": ["logout", "signout", "exit", "sign out"],
    },
    "dashboard": {
        "path": ["Main Dashboard"],
        "description": "The main dashboard displays an overview of your test generation activities and recent projects.",
        "url": "/",
        "keywords": ["dashboard", "home", "main", "overview"],
    },
}


def get_ui_navigation(topic: str) -> Optional[List[str]]:
    topic_lower = topic.lower()
    topic_normalized = topic_lower.replace(" ", "_").replace("-", "_")
    if topic_normalized in UI_NAVIGATION_MAP:
        return UI_NAVIGATION_MAP[topic_normalized]["path"]
    best_match = None
    best_score = 0
    for key, data in UI_NAVIGATION_MAP.items():
        score = 0
        keywords = data.get("keywords", [])
        for keyword in keywords:
            if keyword.lower() in topic_lower:
                score += 2
        if key.replace("_", " ") in topic_lower:
            score += 3
        description = data.get("description", "").lower()
        topic_words = topic_lower.split()
        for word in topic_words:
            if len(word) > 3 and word in description:
                score += 1
        if score > best_score:
            best_score = score
            best_match = key
    if best_match and best_score >= 2:
        return UI_NAVIGATION_MAP[best_match]["path"]
    return None


def get_ui_context(topic: str) -> str:
    topic_lower = topic.lower()
    results = []
    for key, data in UI_NAVIGATION_MAP.items():
        keywords = data.get("keywords", [])
        match = False
        for keyword in keywords:
            if keyword.lower() in topic_lower:
                match = True
                break
        if key.replace("_", " ") in topic_lower or topic_lower.replace(" ", "_") == key:
            match = True
        if match:
            path_str = " > ".join(data["path"])
            results.append(
                f"**{key.replace('_', ' ').title()}**\n  - Path: {path_str}\n  - Description: {data['description']}"
            )
            if "options" in data:
                results.append(f"  - Available Options: {', '.join(data['options'])}")
    return "\n\n".join(results) if results else ""


def get_all_ui_paths() -> str:
    sections = {
        "Generate Test Cases": [],
        "Test Amplifier": [],
        "Script Authoring": [],
        "Export & Import": [],
        "Synthetic Test Data": [],
        "System Settings": [],
        "Other": [],
    }
    for key, data in UI_NAVIGATION_MAP.items():
        path = data["path"]
        path_str = " > ".join(path)
        entry = f"- **{key.replace('_', ' ').title()}**: {path_str}\n  {data['description']}"
        if len(path) >= 2:
            section = path[1] if path[0] == "Sidebar" else path[0]
            if section in sections:
                sections[section].append(entry)
            else:
                sections["Other"].append(entry)
        else:
            sections["Other"].append(entry)
    output = []
    for section_name, items in sections.items():
        if items:
            output.append(f"\n### {section_name}\n")
            output.extend(items)
    return "\n".join(output)
