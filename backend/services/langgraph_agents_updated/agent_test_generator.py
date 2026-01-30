import os
import json
import re
import shutil
import asyncio
from typing import Dict, Any, List, Optional
from contextlib import asynccontextmanager
from logger import putlog
from utilities.script_generation_utils import extract_information_from_document, create_folder, generate_script_folder, zip_and_send_folder
from services.langgraph_agents_updated.agent_utils import convert_word_to_testcases
from services.langgraph_agents_updated.agent_config import get_llm_config, get_config_content, get_page_prompt, get_test_prompt
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import AzureChatOpenAI
from api.app_utils import load_config

log = putlog("AgentTestGenerator")

def get_llm():
    config = load_config()
    
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0.2,
    )



async def generate_custom_playwright_tests(
    destination_folder: str,
    application_url: str,
    locator_map: Dict[str, str],
    page_snapshot: str,
    test_cases: List[Dict] = None,
    auth_username: str = None,
    auth_password: str = None
):
    """
    Generates Playwright tests using custom prompts and structure.
    """
    log.info(f"Generating custom Playwright tests in {destination_folder}")
    
    # 1. Create Structure
    # 1. Create Structure (New)
    # src_regression path removed as per user request to flatten structure
    tests_folder = os.path.join(destination_folder, "tests")
    pages_folder = os.path.join(destination_folder, "page-object")
    locators_folder = os.path.join(destination_folder, "locators")
    fixtures_folder = os.path.join(destination_folder, "fixtures")
    config_folder = os.path.join(destination_folder, "config")
    results_folder = os.path.join(destination_folder, "test-results")
    
    create_folder(tests_folder)
    create_folder(pages_folder)
    create_folder(locators_folder)
    create_folder(fixtures_folder)
    create_folder(config_folder)
    create_folder(results_folder)

    # 2. Generate Config (Root)
    config_content = get_config_content(application_url)

    with open(os.path.join(destination_folder, "playwright.config.ts"), "w", encoding="utf-8") as f:
        f.write(config_content)

    # 3. Generate Package.json (Root)
    package_json = {
        "name": "playwright-tests",
        "version": "1.0.0",
        "scripts": {
            "test": "playwright test",
            "report": "playwright show-report"
        },
        "devDependencies": {
            "@playwright/test": "^1.40.0",
            "typescript": "^5.0.0",
             "@types/node": "^20.0.0"
        }
    }
    with open(os.path.join(destination_folder, "package.json"), "w", encoding="utf-8") as f:
        json.dump(package_json, f, indent=2)

    # 4. Generate Page Objects & Locators
    llm = get_llm()
    
    # Prepare context for LLM
    locators_str = json.dumps(locator_map, indent=2) if locator_map else "No locators extracted."
    snapshot_summary = page_snapshot[:2000] if page_snapshot else "No snapshot."

    # print("locators_str: ", snapshot_summary)
    
    page_prompt = get_page_prompt(application_url, locators_str, str(snapshot_summary))
    
    log.info("Generating Page Object and Locators...")
    page_response = await llm.ainvoke(page_prompt)
    
    # Store page code for context in next step
    generated_page_code = ""

    try:
        page_data = json.loads(page_response.content.replace("```json", "").replace("```", "").strip())
        
        # Write PageLocators.ts
        if "PageLocators.ts" in page_data:
            with open(os.path.join(locators_folder, "PageLocators.ts"), "w", encoding="utf-8") as f:
                f.write(page_data["PageLocators.ts"])
                
        # Write ApplicationPage.ts
        if "ApplicationPage.ts" in page_data:
            generated_page_code = page_data["ApplicationPage.ts"]
            with open(os.path.join(pages_folder, "ApplicationPage.ts"), "w", encoding="utf-8") as f:
                f.write(generated_page_code)
                
    except json.JSONDecodeError:
        log.error("Failed to parse Page Object JSON response. Falling back to simple file write.")
        # Fallback (Simulate old behavior but incorrectly placed possibly)
        generated_page_code = page_response.content
        with open(os.path.join(pages_folder, "ApplicationPage.ts"), "w", encoding="utf-8") as f:
            f.write(generated_page_code)

    # 5. Generate Test Spec & Fixtures
    # Pass the generated page code as context to prevent hallucinations
    test_prompt = get_test_prompt(auth_username, auth_password, test_cases, page_object_code=generated_page_code)
    
    log.info("Generating Test Spec and Fixtures...")
    test_response = await llm.ainvoke(test_prompt)
    
    try:
        test_data = json.loads(test_response.content.replace("```json", "").replace("```", "").strip())
        
        # Write test-fixtures.ts
        if "test-fixtures.ts" in test_data:
             with open(os.path.join(fixtures_folder, "test-fixtures.ts"), "w", encoding="utf-8") as f:
                f.write(test_data["test-fixtures.ts"])
                
        # Write functional.spec.ts
        if "functional.spec.ts" in test_data:
             with open(os.path.join(tests_folder, "functional.spec.ts"), "w", encoding="utf-8") as f:
                f.write(test_data["functional.spec.ts"])
                
    except json.JSONDecodeError:
         log.error("Failed to parse Test Spec JSON response.")
         with open(os.path.join(tests_folder, "functional.spec.ts"), "w", encoding="utf-8") as f:
            f.write(test_response.content)




async def fix_custom_playwright_tests(destination_folder: str, errors: List[str], test_cases: List[Dict]):
    """
    Attempts to fix the Playwright tests based on the execution errors.
    """
    log.info(f"Fixing tests in {destination_folder} based on errors.")
    
    # Update paths to match structure (flattened)
    tests_folder = os.path.join(destination_folder, "tests")
    pages_folder = os.path.join(destination_folder, "page-object")
    locators_folder = os.path.join(destination_folder, "locators")
    fixtures_folder = os.path.join(destination_folder, "fixtures")
    
    # Read existing files
    spec_path = os.path.join(tests_folder, "functional.spec.ts")
    page_path = os.path.join(pages_folder, "ApplicationPage.ts")
    locators_path = os.path.join(locators_folder, "PageLocators.ts")
    fixtures_path = os.path.join(fixtures_folder, "test-fixtures.ts")
    
    existing_spec = ""
    existing_page = ""
    existing_locators = ""
    existing_fixtures = ""
    
    if os.path.exists(spec_path):
        with open(spec_path, "r", encoding="utf-8") as f:
            existing_spec = f.read()
            
    if os.path.exists(page_path):
        with open(page_path, "r", encoding="utf-8") as f:
            existing_page = f.read()

    if os.path.exists(locators_path):
        with open(locators_path, "r", encoding="utf-8") as f:
            existing_locators = f.read()
            
    if os.path.exists(fixtures_path):
        with open(fixtures_path, "r", encoding="utf-8") as f:
            existing_fixtures = f.read()
            
    # Generate Fix
    llm = get_llm()
    
    error_summary = "\n".join(errors)
    
    prompt = ChatPromptTemplate.from_messages([
        ("system", "You are an expert Playwright automation engineer. Your goal is to fix the provided Playwright tests based on the error logs."),
        ("user", """
        The following Playwright tests failed.
        
        Error Logs:
        {error_summary}
        
        Existing Files:
        
        ### PageLocators.ts
        {existing_locators}
        
        ### ApplicationPage.ts
        {existing_page}
        
        ### test-fixtures.ts
        {existing_fixtures}
        
        ### functional.spec.ts
        {existing_spec}
        
        Please provide the fixed code for ANY file that needs changes.
        Return the response in the following JSON format:
        
        {{
            "PageLocators.ts": "... fixed code ...",
            "ApplicationPage.ts": "... fixed code ...",
            "test-fixtures.ts": "... fixed code ...",
            "functional.spec.ts": "... fixed code ..."
        }}
        
        Only include keys for files that were modified.
        """)
    ])
    
    try:
        response = await llm.ainvoke(prompt)
        content = response.content.replace("```json", "").replace("```", "").strip()
        
        try:
             fixed_data = json.loads(content)
             
             if "PageLocators.ts" in fixed_data:
                with open(locators_path, "w", encoding="utf-8") as f:
                    f.write(fixed_data["PageLocators.ts"])
                    
             if "ApplicationPage.ts" in fixed_data:
                with open(page_path, "w", encoding="utf-8") as f:
                    f.write(fixed_data["ApplicationPage.ts"])
                    
             if "test-fixtures.ts" in fixed_data:
                with open(fixtures_path, "w", encoding="utf-8") as f:
                    f.write(fixed_data["test-fixtures.ts"])
                    
             if "functional.spec.ts" in fixed_data:
                with open(spec_path, "w", encoding="utf-8") as f:
                    f.write(fixed_data["functional.spec.ts"])
                    
             log.info("Applied fixes to test files.")
             
        except json.JSONDecodeError:
            log.error("Failed to parse Fix JSON response.")

    except Exception as e:
        log.error(f"Error during test fix generation: {e}") 


async def process_test_generator(state: Dict[str, Any]) -> Dict[str, Any]:

    log.info("Agent Generator: Starting Custom Flow")
    try:
        # Inputs
        document_buffer = state.get("document_file")
        file_name = state.get("file_name", "test_project")
        email = state.get("email", "unknown")
        application_url = state.get("application_url", "")
        auth_username = state.get("auth_username")
        auth_password = state.get("auth_password")
        
        # UI Reader Outputs
        locator_map = state.get("locator_map", {})
        page_snapshot = state.get("page_snapshot", "")
        enriched_test_cases = convert_word_to_testcases(document_buffer, file_name)
            
        # Prepare destination
        destination_folder, new_name = generate_script_folder(email, file_name, "generated_tests")
        
        # Generate Tests
        retry_count = state.get("retry_count", 0)
        
        # Check for feedback from Evaluator OR Executor (legacy support if needed)
        # The user requested "script_evaluator... provides feedback... generator will correct"
        # We check the input state for 'evaluator_errors'
        evaluator_output = state.get("agent_evaluator_output", {})
        evaluator_errors = evaluator_output.get("errors", []) if evaluator_output else []
        
        # Also check for executor errors if that path is still relevant or if we want to support both
        executor_output = state.get("agent_executor_output", {})
        executor_errors = executor_output.get("test_execution_errors", []) if executor_output else []
        
        # Combine errors (prioritize evaluator if in that loop)
        current_errors = evaluator_errors if evaluator_errors else executor_errors
        
        if current_errors and retry_count < 3:
            log.info(f"Fixing tests based on feedback... Retry count: {retry_count + 1}")
            await fix_custom_playwright_tests(
                destination_folder=destination_folder,
                errors=current_errors,
                test_cases=enriched_test_cases
            )
        else:
            if retry_count == 0:
                await generate_custom_playwright_tests(
                    destination_folder=destination_folder,
                    application_url=application_url,
                    locator_map=locator_map,
                    page_snapshot=page_snapshot,
                    test_cases=enriched_test_cases,
                    auth_username=auth_username,
                    auth_password=auth_password
                )
            elif retry_count >= 3:
                 log.info(f"Max retries reached ({retry_count}). Returning existing tests.")
        
        print("destination_folder: ", destination_folder)
        # Zip
        zip_data = zip_and_send_folder(destination_folder, "project.zip", cleanup=False)
        
        return {
            "destination_folder": destination_folder,
            # "zip_data": zip_data,
            "count": 1,
            "status": "generator_completed",
            "current_agent": "generator",
            "retry_count": retry_count + 1 if current_errors else retry_count
        }

    except Exception as e:
        log.error(f"Error in Generator Agent: {e}", exc_info=True)
        return {"error": str(e), "status": "failed"}
