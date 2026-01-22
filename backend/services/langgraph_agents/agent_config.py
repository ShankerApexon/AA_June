import os
from typing import Dict

from logger import putlog

log = putlog("AgentConfig")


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
