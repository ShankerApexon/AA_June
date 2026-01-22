import os
import sys
from typing import Any, Dict, Optional, TypedDict

from langgraph.graph import END, StateGraph
from logger import putlog
from services.langgraph_agents import (
    agent1_ui_reader,
    agent2_test_case_reader,
    agent3_locator_scraper,
    agent4_sub_healing,
    agent4_test_executor,
    agent5_result_downloader,
)

os.environ["PYTHONUNBUFFERED"] = "1"
(
    sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stdout, "reconfigure")
    else None
)
log = putlog("LangGraphWorkflow")


class WorkflowStateTypedDict(TypedDict):
    document_file: bytes
    document_file_base64: str
    file_name: str
    framework_structure_zip: Optional[bytes]
    application_url: Optional[str]
    auth_username: Optional[str]
    auth_password: Optional[str]
    framework: str
    email: str
    bdd_mode: Optional[bool]
    workflow_state: Any
    session_id: str
    agent1_output: Optional[Dict[str, Any]]
    agent2_output: Optional[Dict[str, Any]]
    agent3_output: Optional[Dict[str, Any]]
    agent4_output: Optional[Dict[str, Any]]
    agent4_sub_output: Optional[Dict[str, Any]]
    agent5_output: Optional[Dict[str, Any]]
    last_agent4_output: Optional[Dict[str, Any]]
    zip_data: Optional[bytes]
    zip_file_path: Optional[str]
    current_agent: str
    status: str
    error: Optional[str]
    agent4_retry_count: Optional[int]


async def process_agent1(state: WorkflowStateTypedDict) -> WorkflowStateTypedDict:
    log.info("Agent 1: UI Reader & Framework Selector - STARTING")
    print("\n" + "-" * 80, flush=True)
    print("AGENT 1: UI Reader & Framework Selector - STARTING", flush=True)
    print("-" * 80, flush=True)
    try:
        document_file = state.get("document_file")
        file_name = state.get("file_name")
        application_url = state.get("application_url")
        auth_username = state.get("auth_username")
        auth_password = state.get("auth_password")
        framework = state.get("framework")
        email = state.get("email")
        workflow_state = state.get("workflow_state")
        framework_structure_zip = state.get("framework_structure_zip")
        bdd_mode = state.get("bdd_mode")
        if not document_file:
            raise ValueError("document_file is required")
        if not file_name:
            raise ValueError("file_name is required")
        if not framework:
            raise ValueError("framework is required")
        if not email:
            raise ValueError("email is required")
        if workflow_state:
            workflow_state.start_agent_execution("agent1")
        print("   [AGENT 1] Calling process_agent1 function...", flush=True)
        agent1_output = await agent1_ui_reader.process_agent1(
            document_file,
            file_name,
            application_url,
            email,
            auth_username,
            auth_password,
        )
        print("   [AGENT 1] process_agent1 function completed", flush=True)
        if framework_structure_zip:
            agent1_output["framework_structure_zip"] = framework_structure_zip
        if bdd_mode:
            agent1_output["bdd_mode"] = bdd_mode
            log.info(f"BDD mode enabled: {bdd_mode}")
        if workflow_state:
            state_safe_output = {
                k: v
                for (k, v) in agent1_output.items()
                if k != "framework_structure_zip"
            }
            if framework_structure_zip:
                state_safe_output["framework_structure_zip_uploaded"] = True
            workflow_state.update_agent_output("agent1", state_safe_output)
            workflow_state.save_agent_file("agent1", "output.json", state_safe_output)
        new_state = {
            **state,
            "agent1_output": agent1_output,
            "current_agent": "agent1",
            "status": "agent1_completed",
        }
        print("AGENT 1: UI Reader & Framework Selector - COMPLETED", flush=True)
        log.info("Agent 1: UI Reader & Framework Selector - COMPLETED")
        return new_state
    except Exception as e:
        error_msg = f"Agent 1 error: {str(e)}"
        print(f"   ERROR: {error_msg}", flush=True)
        log.error(error_msg, exc_info=True)
        if workflow_state:
            workflow_state.mark_agent_failed("agent1", error_msg)
        new_state = {**state, "error": error_msg, "status": "failed"}
        return new_state


async def process_agent2(state: WorkflowStateTypedDict) -> WorkflowStateTypedDict:
    log.info("Agent 2: Manual Testcase → Automated Flow Generator - STARTING")
    print("\n" + "-" * 80, flush=True)
    print("AGENT 2: Manual Testcase → Automated Flow Generator - STARTING", flush=True)
    print("-" * 80, flush=True)
    try:
        agent1_output = state.get("agent1_output")
        workflow_state = state.get("workflow_state")
        if not agent1_output:
            raise ValueError("agent1_output is required")
        if workflow_state:
            workflow_state.start_agent_execution("agent2")
        print("   [AGENT 2] Calling process_agent2 function...", flush=True)
        agent2_output = await agent2_test_case_reader.process_agent2(agent1_output)
        print("   [AGENT 2] process_agent2 function completed", flush=True)
        if workflow_state:
            workflow_state.update_agent_output("agent2", agent2_output)
            workflow_state.save_agent_file("agent2", "output.json", agent2_output)
        new_state = {
            **state,
            "agent2_output": agent2_output,
            "current_agent": "agent2",
            "status": "agent2_completed",
        }
        print(
            "AGENT 2: Manual Testcase → Automated Flow Generator - COMPLETED",
            flush=True,
        )
        log.info("Agent 2: Manual Testcase → Automated Flow Generator - COMPLETED")
        return new_state
    except Exception as e:
        error_msg = f"Agent 2 error: {str(e)}"
        print(f"   ERROR: {error_msg}", flush=True)
        log.error(error_msg, exc_info=True)
        if workflow_state:
            workflow_state.mark_agent_failed("agent2", error_msg)
        new_state = {**state, "error": error_msg, "status": "failed"}
        return new_state


async def process_agent3(state: WorkflowStateTypedDict) -> WorkflowStateTypedDict:
    log.info("Agent 3: DOM Scanner + Locator Updater - STARTING")
    print("\n" + "-" * 80, flush=True)
    print("AGENT 3: DOM Scanner + Locator Updater - STARTING", flush=True)
    print("-" * 80, flush=True)
    try:
        agent2_output = state.get("agent2_output")
        workflow_state = state.get("workflow_state")
        if not agent2_output:
            raise ValueError("agent2_output is required")
        if workflow_state:
            workflow_state.start_agent_execution("agent3")
        print("   [AGENT 3] Calling process_agent3 function...", flush=True)
        agent3_output = await agent3_locator_scraper.process_agent3(agent2_output)
        print("   [AGENT 3] process_agent3 function completed", flush=True)
        if workflow_state:
            workflow_state.update_agent_output("agent3", agent3_output)
            workflow_state.save_agent_file(
                "agent3", "locators.json", agent3_output.get("locator_map", {})
            )
        new_state = {
            **state,
            "agent3_output": agent3_output,
            "current_agent": "agent3",
            "status": "agent3_completed",
        }
        print("AGENT 3: DOM Scanner + Locator Updater - COMPLETED", flush=True)
        log.info("Agent 3: DOM Scanner + Locator Updater - COMPLETED")
        return new_state
    except Exception as e:
        error_msg = f"Agent 3 error: {str(e)}"
        print(f"   ERROR: {error_msg}", flush=True)
        log.error(error_msg, exc_info=True)
        if workflow_state:
            workflow_state.mark_agent_failed("agent3", error_msg)
        new_state = {**state, "error": error_msg, "status": "failed"}
        return new_state


async def process_agent4(state: WorkflowStateTypedDict) -> WorkflowStateTypedDict:
    log.info("Agent 4: Execution + MCP Integration + Result Updater - STARTING")
    print("\n" + "-" * 80, flush=True)
    print(
        "AGENT 4: Execution + MCP Integration + Result Updater - STARTING", flush=True
    )
    print("-" * 80, flush=True)
    try:
        agent3_output = state.get("agent3_output")
        framework = state.get("framework")
        email = state.get("email")
        file_name = state.get("file_name")
        document_file = state.get("document_file")
        workflow_state = state.get("workflow_state")
        if not agent3_output:
            raise ValueError("agent3_output is required")
        if not framework:
            raise ValueError("framework is required")
        if not email:
            raise ValueError("email is required")
        if not file_name:
            raise ValueError("file_name is required")
        if not document_file:
            raise ValueError("document_file is required")
        if workflow_state:
            workflow_state.start_agent_execution("agent4")
        agent1_output = state.get("agent1_output", {})
        framework_structure_zip = agent1_output.get("framework_structure_zip")
        auth_username = state.get("auth_username")
        auth_password = state.get("auth_password")
        agent4_retry_count = state.get("agent4_retry_count", 0)
        previous_agent4_output = (
            state.get("agent4_output") or state.get("last_agent4_output") or {}
        )
        existing_test_folder = (
            previous_agent4_output.get("test_folder", "")
            if agent4_retry_count > 0
            else ""
        )
        skip_generation = agent4_retry_count > 0 and bool(existing_test_folder)
        if skip_generation:
            print(
                f"   [AGENT 4] Healing retry #{agent4_retry_count} - using existing test folder",
                flush=True,
            )
            log.info(
                f"Agent 4: Healing retry #{agent4_retry_count} - skipping file generation"
            )
        print("   [AGENT 4] Calling process_agent4 function...", flush=True)
        agent4_output = await agent4_test_executor.process_agent4(
            agent3_output,
            framework,
            email,
            file_name,
            document_file,
            framework_structure_zip,
            auth_username,
            auth_password,
            skip_generation=skip_generation,
            existing_test_folder=existing_test_folder,
        )
        print("   [AGENT 4] process_agent4 function completed", flush=True)
        if workflow_state:
            state_safe_output = {
                k: v for (k, v) in agent4_output.items() if k != "zip_data"
            }
            workflow_state.update_agent_output("agent4", state_safe_output)
            workflow_state.save_agent_file(
                "agent4", "execution_results.json", state_safe_output
            )
        new_state = {
            **state,
            "agent4_output": agent4_output,
            "current_agent": "agent4",
            "status": "agent4_completed",
        }
        print(
            "AGENT 4: Execution + MCP Integration + Result Updater - COMPLETED",
            flush=True,
        )
        log.info("Agent 4: Execution + MCP Integration + Result Updater - COMPLETED")
        return new_state
    except Exception as e:
        error_msg = f"Agent 4 error: {str(e)}"
        print(f"   ERROR: {error_msg}", flush=True)
        log.error(error_msg, exc_info=True)
        if workflow_state:
            workflow_state.mark_agent_failed("agent4", error_msg)
        agent4_output_error = {
            "success": False,
            "error": error_msg,
            "test_files_generated": False,
            "test_folder": "",
            "results_folder": "",
            "failed_tests": [],
            "needs_healing": False,
        }
        new_state = {
            **state,
            "agent4_output": agent4_output_error,
            "error": error_msg,
            "status": "failed",
        }
        return new_state


async def process_agent4_sub(state: WorkflowStateTypedDict) -> WorkflowStateTypedDict:
    log.info("Agent 4B: Intelligent Retry & Self-Healing - STARTING")
    print("\n" + "-" * 80, flush=True)
    print("AGENT 4B: Intelligent Retry & Self-Healing - STARTING", flush=True)
    print("-" * 80, flush=True)
    workflow_state = state.get("workflow_state")
    try:
        agent4_output = state.get("agent4_output")
        agent3_output = state.get("agent3_output")
        application_url = state.get("application_url")
        if not agent4_output:
            raise ValueError("agent4_output is required")
        if not agent3_output:
            raise ValueError("agent3_output is required")
        needs_healing = agent4_output.get("needs_healing", False)
        if not needs_healing:
            print("   No healing needed, skipping Agent 4B", flush=True)
            new_state = {
                **state,
                "agent4_sub_output": {"skipped": True, "reason": "no_healing_needed"},
                "current_agent": "agent4b",
                "status": "agent4b_skipped",
            }
            return new_state
        if workflow_state:
            workflow_state.start_agent_execution("agent4_sub")
        failed_tests = agent4_output.get("failed_tests", [])
        locator_map = agent3_output.get("locator_map", {})
        test_folder = agent4_output.get("test_folder", "")
        healing_results = []
        print(
            f"WARNING: Found {len(failed_tests)} failed tests. Attempting self-healing...",
            flush=True,
        )
        log.info(f"Found {len(failed_tests)} failed tests. Attempting self-healing...")
        max_retries = 3
        retry_count = 0
        for failed_test in failed_tests:
            if retry_count >= max_retries:
                print(
                    f"   Max retries ({max_retries}) reached. Stopping healing.",
                    flush=True,
                )
                break
            print(
                f"   Healing attempt {retry_count + 1}/{max_retries} for test: {failed_test.get('name', 'Unknown')}...",
                flush=True,
            )
            log.info(
                f"Healing attempt {retry_count + 1}/{max_retries} for test: {failed_test.get('name', 'Unknown')}"
            )
            try:
                error_msg = failed_test.get("error", {})
                if isinstance(error_msg, dict):
                    error_str = error_msg.get("message", str(error_msg))
                else:
                    error_str = str(error_msg)
                print(f"   → Analyzing error: {error_str[:100]}...", flush=True)
                log.info(
                    f"Analyzing error for {failed_test.get('name', 'Unknown')}: {error_str}"
                )
                healing_result = await agent4_sub_healing.process_agent4_sub(
                    failed_test, locator_map, application_url, test_folder
                )
                failure_type = healing_result.get("failure_type", "unknown")
                healing_strategy = healing_result.get("healing_strategy", "none")
                changes_made = healing_result.get("changes_made", [])
                print(f"   → Detected failure type: {failure_type}", flush=True)
                log.info(f"Detected failure type: {failure_type}")
                if healing_strategy:
                    print(f"   → Applied strategy: {healing_strategy}", flush=True)
                    log.info(f"Applied healing strategy: {healing_strategy}")
                if changes_made:
                    print("   → Changes made:", flush=True)
                    for change in changes_made:
                        print(f"      • {change}", flush=True)
                        log.info(f"Change: {change}")
                is_ui_issue = healing_result.get("healing_successful", False)
                if is_ui_issue:
                    healing_results.append(healing_result)
                    retry_count += 1
                    print(
                        f"   ✓ Healing successful for test: {failed_test.get('name', 'Unknown')}",
                        flush=True,
                    )
                    log.info(
                        f"Healing successful for {failed_test.get('name', 'Unknown')}"
                    )
                else:
                    failure_reason = healing_result.get("failure_reason", "Unknown")
                    print(f"   ✗ Healing failed: {failure_reason}", flush=True)
                    log.info(
                        f"Healing failed for {failed_test.get('name', 'Unknown')}: {failure_reason}"
                    )
                    if (
                        "flow" in failure_reason.lower()
                        or "logical" in failure_reason.lower()
                    ):
                        print(
                            f"   → Logical failure detected. Stopping retries for test: {failed_test.get('name', 'Unknown')}",
                            flush=True,
                        )
                        healing_result["stopped_retry"] = True
                        healing_result["reason"] = "logical_failure"
                    healing_results.append(healing_result)
            except Exception as e:
                error_msg = f"Error during healing for test {failed_test.get('name', 'Unknown')}: {str(e)}"
                print(f"   ERROR: {error_msg}", flush=True)
                log.error(error_msg, exc_info=True)
                healing_results.append(
                    {
                        "healing_successful": False,
                        "error": error_msg,
                        "test_name": failed_test.get("name", "Unknown"),
                    }
                )
        if workflow_state:
            workflow_state.update_agent_output(
                "agent4_sub", {"healing_results": healing_results}
            )
            workflow_state.save_agent_file(
                "agent4_sub",
                "healing_results.json",
                {"healing_results": healing_results},
            )
        any_successful = any(
            (result.get("healing_successful", False) for result in healing_results)
        )
        retry_count = state.get("agent4_retry_count", 0)
        max_retries = 3
        if any_successful:
            if retry_count >= max_retries:
                log.warning(
                    f"Max retries ({max_retries}) reached. Restoring agent4_output and proceeding to Agent 5."
                )
                print(
                    f"   ⚠ Max retries ({max_retries}) reached. Proceeding to final results.",
                    flush=True,
                )
                last_agent4_output = state.get("last_agent4_output") or agent4_output
                new_state = {
                    **state,
                    "agent4_sub_output": {"healing_results": healing_results},
                    "agent4_output": last_agent4_output,
                    "agent4_retry_count": retry_count,
                    "current_agent": "agent4b",
                    "status": "agent4b_completed",
                }
            else:
                retry_count += 1
                log.info(
                    f"Healing successful. Will retry Agent 4 (attempt {retry_count})"
                )
                print(
                    f"   ✓ Healing completed successfully. Will retry Agent 4 (attempt {retry_count})...",
                    flush=True,
                )
                last_agent4_output = agent4_output
                new_state = {
                    **state,
                    "agent4_sub_output": {"healing_results": healing_results},
                    "agent4_output": None,
                    "last_agent4_output": last_agent4_output,
                    "agent4_retry_count": retry_count,
                    "current_agent": "agent4b",
                    "status": "agent4b_completed",
                }
        else:
            log.info("Healing was not successful. Proceeding to final results.")
            new_state = {
                **state,
                "agent4_sub_output": {"healing_results": healing_results},
                "current_agent": "agent4b",
                "status": "agent4b_completed",
            }
        print(
            f"AGENT 4B: Intelligent Retry & Self-Healing - COMPLETED ({len(healing_results)} attempts)",
            flush=True,
        )
        log.info(
            f"Agent 4B: Intelligent Retry & Self-Healing - COMPLETED ({len(healing_results)} attempts)"
        )
        return new_state
    except Exception as e:
        error_msg = f"Agent 4B error: {str(e)}"
        print(f"   ERROR: {error_msg}", flush=True)
        log.error(error_msg, exc_info=True)
        if workflow_state:
            workflow_state.mark_agent_failed("agent4_sub", error_msg)
        new_state = {**state, "error": error_msg, "status": "failed"}
        return new_state


async def process_agent5(state: WorkflowStateTypedDict) -> WorkflowStateTypedDict:
    log.info("Agent 5: Final Output Packager & Downloader - STARTING")
    print("\n" + "-" * 80, flush=True)
    print("AGENT 5: Final Output Packager & Downloader - STARTING", flush=True)
    print("-" * 80, flush=True)
    try:
        status = state.get("status", "")
        workflow_state = state.get("workflow_state")
        if status == "failed":
            error_msg = state.get("error", "Previous agent failed")
            print(f"   Workflow failed in previous agent: {error_msg}", flush=True)
            log.error(f"Workflow failed in previous agent: {error_msg}")
            if workflow_state:
                workflow_state.update_agent_output(
                    "agent5", {"error": error_msg, "success": False}
                )
                workflow_state.update_status("failed")
            new_state = {
                **state,
                "agent5_output": {"error": error_msg, "success": False},
                "current_agent": "agent5",
                "status": "failed",
            }
            print(
                "AGENT 5: Final Output Packager & Downloader - COMPLETED (with failure)",
                flush=True,
            )
            log.info(
                "Agent 5: Final Output Packager & Downloader - COMPLETED (with prior failure)"
            )
            return new_state
        agent4_output = state.get("agent4_output")
        agent3_output = state.get("agent3_output")
        framework = state.get("framework")
        file_name = state.get("file_name")
        if not agent4_output:
            last_agent4_output = state.get("last_agent4_output")
            if last_agent4_output:
                log.warning(
                    "agent4_output is missing, restoring from last_agent4_output"
                )
                agent4_output = last_agent4_output
                state["agent4_output"] = agent4_output
            else:
                raise ValueError(
                    "agent4_output is required and last_agent4_output is not available"
                )
        if not agent3_output:
            raise ValueError("agent3_output is required")
        if not framework:
            raise ValueError("framework is required")
        if workflow_state:
            workflow_state.start_agent_execution("agent5")
        print("   [AGENT 5] Calling process_agent5 function...", flush=True)
        zip_data = await agent5_result_downloader.process_agent5(
            agent4_output, agent3_output, framework, file_name
        )
        print("   [AGENT 5] process_agent5 function completed", flush=True)
        base_name = os.path.splitext(file_name)[0] if file_name else "test_suite"
        zip_file_name = f"{base_name}.zip"
        if workflow_state:
            zip_file_path = workflow_state.save_agent_file(
                "agent5", zip_file_name, zip_data
            )
            workflow_state.update_agent_output(
                "agent5", {"zip_file": zip_file_path, "size": len(zip_data)}
            )
            workflow_state.update_status("completed")
        else:
            zip_file_path = None
        new_state = {
            **state,
            "agent5_output": {"zip_file": zip_file_path, "size": len(zip_data)},
            "zip_data": zip_data,
            "zip_file_path": zip_file_path,
            "current_agent": "agent5",
            "status": "completed",
        }
        print(
            f"AGENT 5: Final Output Packager & Downloader - COMPLETED (ZIP size: {len(zip_data)} bytes)",
            flush=True,
        )
        log.info(
            f"Agent 5: Final Output Packager & Downloader - COMPLETED (ZIP size: {len(zip_data)} bytes)"
        )
        return new_state
    except Exception as e:
        error_msg = f"Agent 5 error: {str(e)}"
        print(f"   ERROR: {error_msg}", flush=True)
        log.error(error_msg, exc_info=True)
        if workflow_state:
            workflow_state.mark_agent_failed("agent5", error_msg)
        new_state = {**state, "error": error_msg, "status": "failed"}
        return new_state


def should_heal(state: WorkflowStateTypedDict) -> str:
    status = state.get("status", "")
    if status == "failed":
        return "agent5"
    agent4_output = state.get("agent4_output")
    if not agent4_output:
        return "agent5"
    retry_count = state.get("agent4_retry_count", 0)
    max_retries = 3
    if retry_count >= max_retries:
        log.info(f"Max retries ({max_retries}) reached. Proceeding to Agent 5.")
        print(
            f"   Max retries ({max_retries}) reached. Proceeding to final results.",
            flush=True,
        )
        return "agent5"
    if agent4_output.get("needs_healing", False):
        return "agent4b"
    return "agent5"


def route_after_agent4b(state: WorkflowStateTypedDict) -> str:
    status = state.get("status", "")
    if status == "failed":
        return "agent5"
    agent4_sub_output = state.get("agent4_sub_output")
    if not agent4_sub_output:
        return "agent5"
    if agent4_sub_output.get("skipped", False):
        log.info("Agent 4b was skipped. Proceeding to Agent 5.")
        return "agent5"
    healing_results = agent4_sub_output.get("healing_results", [])
    if not healing_results:
        log.info("No healing results. Proceeding to Agent 5.")
        return "agent5"
    any_successful = any(
        (result.get("healing_successful", False) for result in healing_results)
    )
    if any_successful:
        current_retry_count = state.get("agent4_retry_count", 0)
        max_retries = 3
        if current_retry_count >= max_retries:
            log.warning(
                f"Max retries ({max_retries}) reached (current: {current_retry_count}). Proceeding to Agent 5."
            )
            print(
                f"   ⚠ Max retries ({max_retries}) reached. Proceeding to final results.",
                flush=True,
            )
            if not state.get("agent4_output") and state.get("last_agent4_output"):
                log.info("Restoring last_agent4_output for Agent 5")
            return "agent5"
        log.info(
            f"Healing successful. Retrying Agent 4 (attempt {current_retry_count + 1}/{max_retries})..."
        )
        print(
            f"\n   ✓ Healing successful! Retrying Agent 4 (attempt {current_retry_count + 1}/{max_retries})...",
            flush=True,
        )
        return "agent4"
    else:
        log.info("Healing was not successful. Proceeding to Agent 5.")
        print(
            "   ✗ Healing was not successful. Proceeding to final results.", flush=True
        )
        return "agent5"


def route_after_agent1(state: WorkflowStateTypedDict) -> str:
    if state.get("status") == "failed":
        return "agent5"
    return "agent2"


def route_after_agent2(state: WorkflowStateTypedDict) -> str:
    if state.get("status") == "failed":
        return "agent5"
    return "agent3"


def route_after_agent3(state: WorkflowStateTypedDict) -> str:
    if state.get("status") == "failed":
        return "agent5"
    return "agent4"


def build_workflow() -> StateGraph:
    workflow = StateGraph(WorkflowStateTypedDict)
    workflow.add_node("agent1", process_agent1)
    workflow.add_node("agent2", process_agent2)
    workflow.add_node("agent3", process_agent3)
    workflow.add_node("agent4", process_agent4)
    workflow.add_node("agent4b", process_agent4_sub)
    workflow.add_node("agent5", process_agent5)
    workflow.set_entry_point("agent1")
    workflow.add_conditional_edges(
        "agent1", route_after_agent1, {"agent2": "agent2", "agent5": "agent5"}
    )
    workflow.add_conditional_edges(
        "agent2", route_after_agent2, {"agent3": "agent3", "agent5": "agent5"}
    )
    workflow.add_conditional_edges(
        "agent3", route_after_agent3, {"agent4": "agent4", "agent5": "agent5"}
    )
    workflow.add_conditional_edges(
        "agent4", should_heal, {"agent4b": "agent4b", "agent5": "agent5"}
    )
    workflow.add_conditional_edges(
        "agent4b", route_after_agent4b, {"agent4": "agent4", "agent5": "agent5"}
    )
    workflow.add_edge("agent5", END)
    return workflow


_workflow_app = None


def get_workflow_app():
    global _workflow_app
    if _workflow_app is None:
        workflow = build_workflow()
        _workflow_app = workflow.compile()
    return _workflow_app
