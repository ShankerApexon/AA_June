PROJECT_INFO = {
    "name": "AssureAlpha Agentic",
    "description": "AssureAlpha Agentic is an AI-powered test automation platform that helps teams generate, \n    manage, and automate test cases. It uses Large Language Models (LLMs) to convert requirements \n    into comprehensive test cases and can generate automation scripts for various frameworks.",
    "tech_stack": {
        "frontend": {
            "framework": "React.js with Vite",
            "styling": "TailwindCSS",
            "state_management": "React Hooks (useState, useEffect)",
            "routing": "React Router (implicit)",
            "icons": "Lucide React",
        },
        "backend": {
            "framework": "FastAPI (Python)",
            "server": "Uvicorn",
            "ai_integration": "OpenAI / Azure OpenAI",
            "database": "JSON file-based storage",
            "authentication": "Encrypted credentials",
        },
        "automation_frameworks": [
            "Playwright (TypeScript)",
            "Selenium TestNG (Java)",
            "Appium (Java)",
            "Cypress (JavaScript)",
        ],
    },
    "main_features": [
        "Generate Test Cases from Requirements (paste text or upload documents)",
        "Import Requirements from Jira",
        "Test Amplification (More Test Cases, Coverage Analysis, Duplication Analysis)",
        "Script Authoring (Author Scripts, Test Script from Artifacts, Migration to Playwright)",
        "Export/Import Test Cases",
        "Synthetic Test Data Generation",
        "Jira Integration (Jira Configuration, Sync Jira Data, Index Settings)",
        "System Settings (Model Configuration, General Settings, Jira Configuration, Admin Management, Domain Management)",
        "Insights Dashboard (usage and activity metrics)",
        "Chatbot (project assistant with code search and UI navigation)",
        "Parivartak integration (optional AI services on ports 5005/3005)",
    ],
    "folder_structure": """
AssureAlpha (AssureAlpha_Agentic)/
├── backend/                    # Python FastAPI backend
│   ├── app_react.py            # Main entry point, Uvicorn server
│   ├── chatbot/                # Chatbot (embeddings, knowledge_base, ui_mapper, service)
│   ├── api/                    # API route handlers (react_routes, jira_config, insights, workflow, script_generation, system_settings)
│   ├── connectors/             # Jira, OpenAI, Claude, AWS connectors
│   ├── services/               # MCP clients, langgraph agents, script_generation, metrics, test_executor, web_scraper
│   ├── models/                 # Data models
│   ├── utilities/              # jsonHelper, prompts, parivartak_manager, script_generation_utils
│   ├── utils/                  # cache, jira_config_manager
│   ├── deduplication_engine.py # Test case deduplication
│   └── config/                 # app.setting.json, jira_instances.json
├── react_frontend/             # React + Vite frontend
│   ├── src/
│   │   ├── components/         # Sidebar, Header, ChatbotWidget, Toast, TestCaseTable
│   │   │   └── pages/          # PasteRequirements, UploadRequirements, ImportFromJira, JiraConfiguration, AuthorScripts, MoreTestCases, CoverageAnalysis, DuplicationAnalysis, ExportTestCases, GeneralSettings, ModelConfiguration, AdminManagement, DomainManagement, InsightsDashboard, TestDataGenerator, etc.
│   │   ├── services/           # api.js, api_direct.js
│   │   ├── app_config.json     # BACKEND_URL, FRONTEND_URL
│   │   └── App.jsx
│   └── vite.config.js
├── config/                     # Root config (used by backend)
│   ├── app.setting.json        # OpenAI/Azure, application settings
│   ├── config_file.py         # Config loader (APP_PORT, BACKEND_URL)
│   └── system_settings.json   # System settings (available_models, claude_config)
├── Parivartak/                 # Parivartak AI services (Node.js)
│   ├── parivartak-azure-open-ai-server/   # Port 5005
│   └── parivartak-azure-open-ai-client/  # Port 3005
├── aws/                        # AWS migration, Bedrock, OpenSearch utilities
├── start_servers.py            # Launcher (backend 9000, frontend 3000, Parivartak 5005/3005)
└── workflows/                  # Generated automation outputs
""",
}
WORKFLOWS = {
    "generate_test_cases_workflow": {
        "name": "Generate Test Cases Workflow",
        "description": "How the system generates test cases from requirements",
        "steps": [
            "1. User provides requirements (paste text, upload file, or import from Jira)",
            "2. Backend parses and extracts user stories/requirements",
            "3. Requirements are sent to the AI model (GPT-4/Azure OpenAI)",
            "4. AI analyzes requirements and generates comprehensive test cases",
            "5. Test cases include: Title, Description, Steps, Expected Results, Priority",
            "6. Generated test cases are displayed in a table for review",
            "7. User can edit, delete, or export the test cases",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/PasteRequirements.jsx",
            "react_frontend/src/components/pages/UploadRequirements.jsx",
            "backend/services/test_generation_service.py",
        ],
    },
    "jira_integration_workflow": {
        "name": "Jira Integration Workflow",
        "description": "How to connect and sync with Jira",
        "steps": [
            "1. Configure Jira in System Settings > Jira Configuration",
            "2. Enter Jira URL, Email, API Token, and Project Key",
            "3. Test the connection to verify credentials",
            "4. Use 'Import from Jira' to fetch user stories",
            "5. Generate test cases from imported stories",
            "6. Use 'Sync Jira Data' to push test cases back to Jira",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/JiraConfiguration.jsx",
            "react_frontend/src/components/pages/ImportFromJira.jsx",
            "react_frontend/src/components/pages/SyncJiraData.jsx",
            "backend/services/jira_service.py",
        ],
    },
    "script_authoring_workflow": {
        "name": "Script Authoring Workflow",
        "description": "How to generate automation scripts from test cases",
        "steps": [
            "1. Navigate to Script Authoring > Author Scripts",
            "2. Select test cases to convert to automation scripts",
            "3. Choose the target framework (Playwright, Selenium, etc.)",
            "4. Configure options (BDD mode, include screenshots, etc.)",
            "5. Click Generate to create automation scripts",
            "6. Review the generated code (Page Objects, Test Files)",
            "7. Download as ZIP or run directly",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/AuthorScripts.jsx",
            "backend/services/script_generation_service.py",
            "backend/mcp_clients/",
        ],
    },
    "test_amplification_workflow": {
        "name": "Test Amplification Workflow",
        "description": "How to generate additional test cases",
        "steps": [
            "1. Navigate to Test Amplifier > More Test Cases",
            "2. Select existing test cases to amplify",
            "3. The AI analyzes the test cases and identifies gaps",
            "4. AI generates additional test cases (edge cases, negative tests)",
            "5. Review and select which new test cases to keep",
            "6. Add to your test suite",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/MoreTestCases.jsx",
            "backend/services/amplification_service.py",
        ],
    },
    "insights_dashboard_workflow": {
        "name": "Insights Dashboard",
        "description": "View usage and activity metrics",
        "steps": [
            "1. After login, the main dashboard shows Insights (or navigate to Insights Dashboard)",
            "2. View metrics for test generation, usage over time (e.g. last 30 days)",
            "3. Data is stored in data/metrics/ (events_log.json, usage_metrics.json)",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/InsightsDashboard.jsx",
            "backend/api/insights_routes.py",
            "backend/services/metrics_service.py",
        ],
    },
    "domain_management_workflow": {
        "name": "Domain Management",
        "description": "Manage domain-specific configurations",
        "steps": [
            "1. Navigate to Sidebar > System Settings > Domain Management",
            "2. Add, edit, or remove domains used for test case categorization",
            "3. Domains are used when generating and organizing test cases",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/DomainManagement.jsx",
            "backend/api/react_routes.py (domains endpoints)",
        ],
    },
    "admin_management_workflow": {
        "name": "Admin Management",
        "description": "Manage users and access",
        "steps": [
            "1. Navigate to Sidebar > System Settings > Admin Management",
            "2. Manage admin users, roles, and permissions",
            "3. Authentication is handled by backend auth_system and encrypted credentials",
        ],
        "files_involved": [
            "react_frontend/src/components/pages/AdminManagement.jsx",
            "backend/auth_system.py",
            "backend/api/react_routes.py",
        ],
    },
}
TROUBLESHOOTING = {
    "500_internal_server_error": {
        "error": "500 Internal Server Error",
        "possible_causes": [
            "Backend server not running",
            "Azure OpenAI API key expired or invalid",
            "Incorrect API endpoint configuration",
            "Rate limiting from OpenAI API",
        ],
        "solutions": [
            "1. Ensure backend is running: python app_react.py --reload",
            "2. Check app.setting.json for correct API credentials",
            "3. Verify Azure OpenAI deployment name matches 'Engine' in config",
            "4. Check browser console and backend logs for detailed errors",
        ],
    },
    "connection_refused": {
        "error": "ECONNREFUSED / Connection Refused",
        "possible_causes": [
            "Backend server not started",
            "Wrong port configuration",
            "Firewall blocking connection",
        ],
        "solutions": [
            "1. Start backend: cd backend && python app_react.py --reload",
            "2. Verify backend runs on port 9000",
            "3. Check react_frontend/src/app_config.json has correct BACKEND_URL",
            "4. Try http://127.0.0.1:9000 instead of localhost:9000",
        ],
    },
    "jira_connection_error": {
        "error": "Jira Connection Failed",
        "possible_causes": [
            "Invalid Jira URL",
            "Expired API token",
            "Wrong email address",
            "Project key doesn't exist",
        ],
        "solutions": [
            "1. Verify Jira URL format: https://yourcompany.atlassian.net",
            "2. Generate new API token from Atlassian account settings",
            "3. Use the email associated with your Atlassian account",
            "4. Verify project key exists in your Jira instance",
        ],
    },
    "test_generation_fails": {
        "error": "Test Case Generation Failed",
        "possible_causes": [
            "Requirements text too long",
            "API rate limit exceeded",
            "Invalid or vague requirements",
        ],
        "solutions": [
            "1. Break large requirements into smaller chunks",
            "2. Wait a few minutes if rate limited",
            "3. Ensure requirements are clear user stories",
            "4. Check Model Configuration settings",
        ],
    },
    "login_failed": {
        "error": "Login Failed / Invalid Credentials",
        "possible_causes": [
            "Wrong username or password",
            "Credential file corrupted",
            "Backend authentication service not running",
        ],
        "solutions": [
            "1. Verify username and password are correct",
            "2. Check if encrypted_credentials.encrypted exists",
            "3. Contact admin to reset credentials",
            "4. Check backend logs for authentication errors",
        ],
    },
}
CONFIGURATION_GUIDE = {
    "app_setting_json": {
        "file": "config/app.setting.json",
        "description": "Main configuration file for the application",
        "sections": {
            "Openai": {
                "description": "OpenAI/Azure OpenAI settings for chat completions",
                "fields": {
                    "API_Type": "Set to 'azure' for Azure OpenAI or 'openai' for OpenAI",
                    "API_Base": "The endpoint URL (e.g., https://your-resource.openai.azure.com/)",
                    "API_Key": "Your API key",
                    "API_Version": "API version (e.g., 2023-07-01-preview)",
                    "Engine": "Deployment/model name (e.g., gpt-4-32k)",
                },
            },
            "Azure": {
                "description": "Azure OpenAI settings specifically for embeddings",
                "fields": {
                    "AzureEndpoint": "Azure OpenAI endpoint",
                    "AzureApiKey": "Azure API key",
                    "EmbeddingModel": "Embedding model deployment name (e.g., text-embedding-ada-002)",
                },
            },
        },
    },
    "frontend_config": {
        "file": "react_frontend/src/app_config.json",
        "description": "Frontend configuration",
        "fields": {"BACKEND_URL": "Backend API URL (default: http://127.0.0.1:9000)"},
    },
}
CODE_EXAMPLES = {
    "api_call_example": {
        "title": "Making API Calls from Frontend",
        "description": "How to call backend APIs from React components",
        "code": "\n// In your React component\nimport { apiService } from '../services/api';\n\nconst handleGenerateTests = async () => {\n    try {\n        const response = await apiService.generateTestCases({\n            requirements: requirementText,\n            priority: 'High'\n        });\n        setTestCases(response.test_cases);\n    } catch (error) {\n        console.error('Error:', error);\n        showToast('Failed to generate test cases', 'error');\n    }\n};\n",
    },
    "add_new_page": {
        "title": "Adding a New Page to the Application",
        "description": "Steps to add a new page/feature",
        "code": "\n// 1. Create new component in react_frontend/src/components/pages/\n// NewFeature.jsx\n\nimport React, { useState } from 'react';\n\nfunction NewFeature() {\n    const [data, setData] = useState('');\n    \n    return (\n        <div className=\"max-w-6xl mx-auto\">\n            <h2 className=\"text-3xl font-bold text-gray-800 mb-2\">\n                New Feature\n            </h2>\n            {/* Your component content */}\n        </div>\n    );\n}\n\nexport default NewFeature;\n\n// 2. Add to Sidebar.jsx in the appropriate section\n// 3. Add to MainContent.jsx to render based on selection\n",
    },
    "add_api_endpoint": {
        "title": "Adding a New API Endpoint",
        "description": "How to add a new backend API endpoint",
        "code": '\n# In backend/routes/your_route.py\n\nfrom fastapi import APIRouter, HTTPException\nfrom pydantic import BaseModel\n\nrouter = APIRouter()\n\nclass YourRequest(BaseModel):\n    field1: str\n    field2: int\n\nclass YourResponse(BaseModel):\n    result: str\n    status: str\n\n@router.post("/your-endpoint", response_model=YourResponse)\nasync def your_endpoint(request: YourRequest):\n    try:\n        # Your logic here\n        result = process_request(request.field1, request.field2)\n        return YourResponse(result=result, status="success")\n    except Exception as e:\n        raise HTTPException(status_code=500, detail=str(e))\n\n# Register in app_react.py:\n# from routes.your_route import router as your_router\n# app.include_router(your_router, prefix="/api")\n',
    },
}
FAQ = [
    {
        "question": "How do I start the application?",
        "answer": "To start AssureAlpha:\n1. **Start Backend**: \n   - Navigate to `backend/` directory\n   - Run: `python app_react.py --reload`\n   - Backend starts on http://localhost:9000\n\n2. **Start Frontend**:\n   - Navigate to `react_frontend/` directory\n   - Run: `npm run dev`\n   - Frontend starts on http://localhost:3000\n\n3. **Access the application** at http://localhost:3000",
    },
    {
        "question": "How do I configure Azure OpenAI?",
        "answer": 'To configure Azure OpenAI:\n1. Go to **Sidebar > System Settings > Model Configuration**\n2. Or edit `config/app.setting.json` directly:\n   - Set `API_Type` to "azure"\n   - Set `API_Base` to your Azure endpoint\n   - Set `API_Key` to your Azure key\n   - Set `Engine` to your deployment name (e.g., gpt-4-32k)',
    },
    {
        "question": "What file formats can I upload for requirements?",
        "answer": "Supported file formats for requirements upload:\n- **Word Documents**: .docx, .doc\n- **PDF Files**: .pdf\n- **Text Files**: .txt\n- **Images**: .png, .jpg (with OCR support)\n\nNavigate to **Sidebar > Generate Test Cases > Upload Requirements** to upload files.",
    },
    {
        "question": "How do I generate Playwright automation scripts?",
        "answer": "To generate Playwright scripts:\n1. First, generate or import test cases\n2. Go to **Sidebar > Script Authoring > Author Scripts**\n3. Select the test cases you want to automate\n4. Choose **Playwright** as the framework\n5. Configure options (BDD mode, screenshots, etc.)\n6. Click **Generate Scripts**\n7. Download the ZIP file containing the Playwright project",
    },
    {
        "question": "How do I connect to Jira?",
        "answer": 'To connect to Jira:\n1. Go to **Sidebar > System Settings > Jira Configuration**\n2. Enter your Jira details:\n   - **Jira URL**: https://yourcompany.atlassian.net\n   - **Email**: Your Atlassian email\n   - **API Token**: Generate from https://id.atlassian.com/manage-profile/security/api-tokens\n   - **Project Key**: e.g., "AA" or "TEST"\n3. Click **Test Connection** to verify\n4. Click **Save Configuration**',
    },
    {
        "question": "Where are generated scripts saved?",
        "answer": "Generated automation scripts are saved in the `workflows/` directory.\nEach run creates a new folder with a unique ID containing:\n- Page Object files\n- Test spec files\n- Configuration files\n- A downloadable ZIP file\n\nYou can also download scripts directly from the UI after generation.",
    },
    {
        "question": "How do I export test cases to Excel?",
        "answer": "To export test cases:\n1. Go to **Sidebar > Export & Import > Export Test Cases**\n2. Select the test cases you want to export\n3. Choose the export format (Excel, CSV)\n4. Click **Export**\n5. The file will be downloaded automatically",
    },
    {
        "question": "What is Test Amplification?",
        "answer": "Test Amplification uses AI to generate additional test cases from existing ones.\nIt helps by:\n- Identifying edge cases you might have missed\n- Creating negative test scenarios\n- Expanding test coverage\n- Suggesting boundary value tests\n\nNavigate to **Sidebar > Test Amplifier > More Test Cases** to use this feature.",
    },
    {
        "question": "How do I change the default priority for test cases?",
        "answer": "To change default priority:\n1. Go to **Sidebar > System Settings > General Settings**\n2. Find **Default Priority** dropdown\n3. Select your preferred priority (Low, Medium, High, Critical)\n4. Click **Save Settings**\n\nAll new test cases will now use this priority by default.",
    },
    {
        "question": "Can I use the chatbot offline?",
        "answer": "The chatbot requires an internet connection because it uses Azure OpenAI/OpenAI APIs for:\n- Generating answers\n- Creating embeddings for code search\n\nHowever, the UI navigation map and static knowledge base work offline.\nThe chatbot will still help with navigation questions even if AI is unavailable.",
    },
    {
        "question": "How do I change the default index?",
        "answer": "To change the default index:\n1. Go to **Sidebar > System Settings > Jira Configuration**\n2. Click on the **Index Settings** tab (the 5th tab)\n3. You will see a dropdown with available indexes\n4. Select the index you want to set as default\n5. Click **Save Default Index**\n\nThis setting controls which vector index is used when saving and retrieving test cases.",
    },
    {
        "question": "Where is the index settings located?",
        "answer": "Index Settings are located in:\n**Sidebar > System Settings > Jira Configuration > Index Settings Tab**\n\nThe Jira Configuration page has 5 tabs:\n1. **Instances** - Manage Jira instances\n2. **Add Instance** - Add new Jira connection\n3. **Settings** - General Jira settings\n4. **Status** - Connection status\n5. **Index Settings** - Configure default index\n\nThe default index determines which vector index is used for storing and retrieving test cases.",
    },
    {
        "question": "What is Parivartak and how do I use it?",
        "answer": "Parivartak is an optional AI service (Node.js) that runs alongside AssureAlpha. It is started automatically by start_servers.py on port 5005 (server) and 3005 (client). The main AssureAlpha backend proxies /parivartak/ to the Parivartak client. You do not need to use Parivartak for core AssureAlpha features (test generation, Jira, script authoring).",
    },
    {
        "question": "How do I start all services (backend, frontend, Parivartak)?",
        "answer": "Run from the project root: **python start_servers.py**\n\nThis starts:\n- Backend (FastAPI) on http://localhost:9000\n- Frontend (React/Vite) on http://localhost:3000\n- Parivartak Server on port 5005\n- Parivartak Client on port 3005\n\nAlternatively, start backend and frontend separately: backend with **python app_react.py** (from backend/) and frontend with **npm run dev** (from react_frontend/).",
    },
    {
        "question": "Where does the chatbot get its knowledge from?",
        "answer": "The chatbot uses: (1) Vector embeddings of project code (backend/chatbot/embeddings.py, scan via /api/chatbot/scan), (2) Dynamic file search (backend/chatbot/file_search.py), (3) Static knowledge base (backend/chatbot/knowledge_base.py) with project overview, workflows, FAQ, troubleshooting, (4) UI navigation map (backend/chatbot/ui_mapper.py), (5) Test case templates and API payload samples. To refresh the code index, trigger a scan from the UI or call POST /api/chatbot/scan.",
    },
    {
        "question": "How do I add a new page or feature to AssureAlpha?",
        "answer": "1. Create a new component in react_frontend/src/components/pages/ (e.g. NewFeature.jsx). 2. Add the route and menu entry in Sidebar.jsx and MainContent.jsx (or App.jsx routing). 3. Add API endpoints in backend/api/ (e.g. react_routes.py or a dedicated router) and register in app_react.py. 4. Add the page to the UI navigation map in backend/chatbot/ui_mapper.py so the chatbot can guide users.",
    },
]


def get_project_overview() -> str:
    info = PROJECT_INFO
    output = f"# {info['name']}\n\n"
    output += f"{info['description']}\n\n"
    output += "## Tech Stack\n"
    for category, items in info["tech_stack"].items():
        output += f"\n### {category.replace('_', ' ').title()}\n"
        if isinstance(items, dict):
            for key, value in items.items():
                output += f"- **{key.replace('_', ' ').title()}**: {value}\n"
        else:
            for item in items:
                output += f"- {item}\n"
    output += "\n## Main Features\n"
    for feature in info["main_features"]:
        output += f"- {feature}\n"
    output += f"\n## Project Structure\n```\n{info['folder_structure']}\n```"
    return output


def get_workflow_explanation(workflow_name: str) -> str:
    workflow_name_lower = workflow_name.lower()
    for key, workflow in WORKFLOWS.items():
        if any((word in workflow_name_lower for word in key.split("_"))):
            output = f"## {workflow['name']}\n\n"
            output += f"{workflow['description']}\n\n"
            output += "### Steps:\n"
            for step in workflow["steps"]:
                output += f"{step}\n"
            output += "\n### Related Files:\n"
            for file in workflow["files_involved"]:
                output += f"- `{file}`\n"
            return output
    return ""


def get_troubleshooting_help(error: str) -> str:
    error_lower = error.lower()
    for key, info in TROUBLESHOOTING.items():
        if (
            any((word in error_lower for word in key.split("_")))
            or info["error"].lower() in error_lower
        ):
            output = f"## Troubleshooting: {info['error']}\n\n"
            output += "### Possible Causes:\n"
            for cause in info["possible_causes"]:
                output += f"- {cause}\n"
            output += "\n### Solutions:\n"
            for solution in info["solutions"]:
                output += f"{solution}\n"
            return output
    return ""


def get_faq_answer(question: str) -> str:
    question_lower = question.lower()
    for faq in FAQ:
        faq_words = set(faq["question"].lower().split())
        question_words = set(question_lower.split())
        if len(faq_words & question_words) >= 3:
            return f"**Q: {faq['question']}**\n\n{faq['answer']}"
    return ""


def get_code_example(topic: str) -> str:
    topic_lower = topic.lower()
    for key, example in CODE_EXAMPLES.items():
        if any((word in topic_lower for word in key.split("_"))):
            output = f"## {example['title']}\n\n"
            output += f"{example['description']}\n\n"
            output += f"```\n{example['code']}\n```"
            return output
    return ""


def get_configuration_help(config_topic: str) -> str:
    topic_lower = config_topic.lower()
    for key, config in CONFIGURATION_GUIDE.items():
        if any((word in topic_lower for word in key.split("_"))):
            output = f"## Configuration: {config['file']}\n\n"
            output += f"{config['description']}\n\n"
            if "sections" in config:
                for section, details in config["sections"].items():
                    output += f"### [{section}]\n"
                    output += f"{details['description']}\n\n"
                    for field, desc in details["fields"].items():
                        output += f"- **{field}**: {desc}\n"
                    output += "\n"
            elif "fields" in config:
                for field, desc in config["fields"].items():
                    output += f"- **{field}**: {desc}\n"
            return output
    return ""


def get_all_knowledge_context(query: str) -> str:
    output = []
    query_lower = query.lower()
    overview_keywords = [
        "what is",
        "about",
        "overview",
        "project",
        "tech stack",
        "architecture",
        "structure",
        "assurealpha",
        "assure alpha",
        "folder",
        "directory",
        "layout",
    ]
    if any((kw in query_lower for kw in overview_keywords)):
        output.append(get_project_overview())
    workflow_keywords = ["workflow", "how does", "how to", "process", "steps"]
    if any((kw in query_lower for kw in workflow_keywords)):
        workflow_info = get_workflow_explanation(query)
        if workflow_info:
            output.append(workflow_info)
    error_keywords = [
        "error",
        "failed",
        "not working",
        "issue",
        "problem",
        "troubleshoot",
        "fix",
    ]
    if any((kw in query_lower for kw in error_keywords)):
        troubleshoot_info = get_troubleshooting_help(query)
        if troubleshoot_info:
            output.append(troubleshoot_info)
    faq_info = get_faq_answer(query)
    if faq_info:
        output.append(faq_info)
    code_keywords = ["code", "example", "how to add", "how to create", "implement"]
    if any((kw in query_lower for kw in code_keywords)):
        code_info = get_code_example(query)
        if code_info:
            output.append(code_info)
    config_keywords = ["config", "setting", "configure", "setup", "app.setting"]
    if any((kw in query_lower for kw in config_keywords)):
        config_info = get_configuration_help(query)
        if config_info:
            output.append(config_info)
    return "\n\n---\n\n".join(output) if output else ""
