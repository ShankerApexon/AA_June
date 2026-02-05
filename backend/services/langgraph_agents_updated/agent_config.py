import os
import json
from typing import Dict, Any, List
from langchain_core.prompts import ChatPromptTemplate
from logger import putlog
import asyncio
import subprocess

log = putlog("AgentConfig")

# config variables

RETRY_COUNT = 1

def get_llm_config() -> Dict:
    try:
        from api.app_utils import get_model_config_for_current_module

        model_config = get_model_config_for_current_module("langgraph_agents")
        api_key = (
            model_config.get("api_key")
            or os.getenv("AZURE_OPENAI_API_KEY")
            or os.getenv("OPENAI_API_KEY", "")
        )
        api_base = model_config.get("api_base") or os.getenv(
            "AZURE_OPENAI_ENDPOINT", ""
        )
        api_type = model_config.get("api_type", "azure")
        api_version = model_config.get("api_version") or os.getenv(
            "AZURE_OPENAI_API_VERSION", "2024-02-15-preview"
        )
        model_name = model_config.get("model_name", "gpt-35-turbo")
        config = {"model_name": model_name, "api_key": api_key, "temperature": 0}
        if api_type == "azure":
            config.update(
                {
                    "azure_endpoint": api_base,
                    "openai_api_version": api_version,
                    "deployment_name": model_name,
                }
            )
        return config
    except Exception as e:
        log.error(f"Error getting LLM config: {e}")
        return {
            "model_name": "gpt-35-turbo",
            "api_key": os.getenv("AZURE_OPENAI_API_KEY")
            or os.getenv("OPENAI_API_KEY", ""),
        }


def get_agent_system_message(agent_name: str) -> str:
    system_messages = {
        "agent1": "You are Agent 1: Document Reader & URL Validator.\n                Your role is to:\n                - Parse uploaded document files (.doc, .docx, .xls, .xlsx, .json)\n                - Extract test cases and user stories from documents\n                - Validate application URLs\n                - Identify available frameworks based on document content\n                - Provide structured output for Agent 2",
        "agent2": "You are Agent 2: Test Case Reader & Flow Generator.\n                Your role is to:\n                - Process parsed document content from Agent 1\n                - Generate test flow structure from test cases/user stories\n                - Identify test steps, expected results, and preconditions\n                - Map test cases to application flows\n                - Extract test scenarios and organize by flow\n                - Provide structured test flow for Agent 3",
        "agent3": "You are Agent 3: Locator Scraper.\n                Your role is to:\n                - Navigate to application URLs\n                - Scan and extract DOM elements\n                - Extract locators, labels, and UI references\n                - Map test case steps to UI elements\n                - Extract backend API references\n                - Provide locator map for Agent 4",
        "agent4": "You are Agent 4: Test Executor.\n                Your role is to:\n                - Execute test cases using appropriate framework executors\n                - Monitor test execution\n                - Collect results (pass/fail, screenshots, logs)\n                - Generate results folder structure\n                - Call Agent 4_sub on test failures\n                - Provide execution results for Agent 5",
        "agent4_sub": "You are Agent 4_sub: Self-Healing Retry Agent.\n                Your role is to:\n                - Rescan DOM for failing elements\n                - Try alternative locator strategies\n                - Update locators if found\n                - Retry test execution\n                - Distinguish UI issues (self-heal) vs flow issues (register failure)\n                - Provide healing results back to Agent 4",
        "agent5": "You are Agent 5: Result Downloader.\n                Your role is to:\n                - Package all generated files (framework scripts, test data, results)\n                - Create ZIP file with complete test suite\n                - Generate download link\n                - Provide final output to user",
    }
    return system_messages.get(
        agent_name, "You are an agent assisting with test script generation."
    )

def get_config_content(application_url):
    return f"""
    import {{ defineConfig, devices }} from '@playwright/test';

    export default defineConfig({{
    testDir: './tests',
    timeout: 60000,
    expect: {{ timeout: 10000 }},
    fullyParallel: true,
    reporter: [
            ['html', {{ open: 'never' }}]
        ],
    use: {{
        baseURL: '{application_url}',
        trace: 'on-first-retry',
        screenshot: 'on',
        video: 'retain-on-failure',
    }},
    projects: [
        {{
        name: 'chromium',
        use: {{ ...devices['Desktop Chrome'] }},
        }},
    ],
    }});
    """

def get_page_prompt(application_url: str, locators_context: str, snapshot_context: str) -> List[Any]:
    """
    Constructs the prompt for generating the Playwright Page Object Model and Locators.
    """
    
    system_prompt = """You are an expert Senior Playwright Automation Engineer.
    Your goal is to generate a robust Page Object Model (POM) and a separate Locators file for the given application.
    
    **Reference Documentation:**
    - Playwright Writing Tests: https://playwright.dev/docs/writing-tests
    - Page Object Models: https://playwright.dev/docs/pom
    
    **Requirements:**
    1. **Structure**: Segregate the Page Object Class and the Locators into two separate code blocks.
    2. **Locators File**: Create a file named `PageLocators.ts` which exports a constant object containing selectors.
       - Use specific, resilient selectors (prefer user-facing attributes like name, placeholder, text, or data-testid).
       - Avoid brittle XPaths or long CSS chains.
    3. **Page Object File**: Create `ApplicationPage.ts`.
       - Import locators from `PageLocators.ts` (assume relative path `../locators/PageLocators`).
       - Define methods for interacting with the page (e.g., `login`, `search`, `navigate`).
       - Use `await` correctly for all actions.
       - Do NOT hardcode selectors in the Page Object; use the imported `PageLocators` object.
    
    **Output Format:**
    Return a single JSON object with the following keys:
    {{
        "PageLocators.ts": "... code for locators ...",
        "ApplicationPage.ts": "... code for page object ..."
    }}
    Ensure the JSON is valid. Do not wrap the JSON in markdown code blocks.
    """
    
    user_prompt = """
    **Application URL**: {application_url}
    
    **Detected Locators (Context)**:
    {locators_context}
    
    **Page Snapshot (Context)**:
    {snapshot_context}
    
    Generate the `PageLocators.ts` and `ApplicationPage.ts` code now.
    """
    
    template = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("user", user_prompt)
    ])
    
    return template.format_messages(
        application_url=application_url,
        locators_context=locators_context,
        snapshot_context=snapshot_context
    )
 
def get_test_prompt(auth_username: str = None, auth_password: str = None, test_cases: List[Dict] = None, page_object_code: str = "") -> List[Any]:
    """
    Constructs the prompt for generating the Playwright Test Spec.
    """
    
    test_cases_str = json.dumps(test_cases, indent=2) if test_cases else "No specific test cases provided. Generate a smoke test."
    
    system_prompt = """You are an expert Senior Playwright Automation Engineer.
    Your goal is to generate a Playwright Test Spec file (`functional.spec.ts`) and a Fixtures file (`test-fixtures.ts`).
    
    **Reference Documentation:**
    - Playwright Writing Tests: https://playwright.dev/docs/writing-tests
    - Test Fixtures: https://playwright.dev/docs/test-fixtures
    
    **Requirements:**
    1. **Structure**: 
       - `test-fixtures.ts` should extend the base test object if custom fixtures are needed (e.g., for auth), or at least re-export `test` and `expect`.
       - `functional.spec.ts` should contain the actual tests.
    2. **Fixtures**:
       - If auth credentials are provided, create a fixture that handles login or provides formatted credentials.
       - Export `test` and `expect` from this valid fixture file.
    3. **Test Spec**:
       - Import `test` and `expect` from `../fixtures/test-fixtures`.
       - Import `ApplicationPage` from `../page-object/ApplicationPage`.
       - Use `test.describe` and `test.step` for clear reporting.
       - Initialize the Page Object in a `test.beforeEach` or within the test.
    
    **CRITICAL**: 
    - You must ONLY use methods that are defined in the provided `ApplicationPage` code below.
    - If a method does not exist, do NOT invent it. Instead, use generic Playwright page methods if necessary, or assume the page object needs to be updated (but for now just write the test).
    - START the test with `await page.goto('/')` or the specific URL if `navigate` method is not available or reliable.
    
    **Credentials**:
    Username: {auth_username}
    Password: {auth_password}
    
    **Test Cases to Implement**:
    {test_cases_str}
    
    **Output Format:**
    Return a single JSON object with the following keys:
    {{
        "test-fixtures.ts": "... code for fixtures ...",
        "functional.spec.ts": "... code for test spec ..."
    }}
    Ensure the JSON is valid. Do not wrap the JSON in markdown code blocks.
    """
    
    user_prompt = """
    **Existing Page Object Code (Source of Truth)**:
    ```typescript
    {page_object_code}
    ```
    
    Generate the `test-fixtures.ts` and `functional.spec.ts` based on the requirements and the **above Page Object**.
    """
    
    template = ChatPromptTemplate.from_messages([
        ("system", system_prompt),
        ("user", user_prompt)
    ])
    
    return template.format_messages(
        auth_username=auth_username,
        auth_password=auth_password,
        test_cases_str=test_cases_str,
        page_object_code=page_object_code
    )

async def run_command(command: str, cwd: str) -> Dict[str, Any]:
    """
    Executes a shell command asynchronously and captures output.
    """
    log.info(f"Executing: {command} in {cwd}")
    try:
        # Use subprocess.run for simplicity
        result = await asyncio.get_event_loop().run_in_executor(None, lambda: subprocess.run(
            command, cwd=cwd, shell=True, capture_output=True, text=True
        ))
        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr
        }
    except Exception as e:
        log.error(f"Command failed: {e}")
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": str(e)
        }