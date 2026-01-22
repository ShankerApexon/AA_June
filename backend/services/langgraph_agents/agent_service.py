import os
import sys
from typing import Dict, Optional

from logger import putlog
from services.langgraph_agents import (
    agent1_ui_reader,
    agent2_test_case_reader,
    agent3_locator_scraper,
    agent4_sub_healing,
    agent4_test_executor,
    agent5_result_downloader,
)
from services.langgraph_agents.workflow_state import WorkflowState

os.environ["PYTHONUNBUFFERED"] = "1"
(
    sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stdout, "reconfigure")
    else None
)
log = putlog("AgentService")


async def start_workflow(
    document_file: bytes,
    application_url: Optional[str],
    framework: str,
    email: str,
    file_name: str,
    document_content: Optional[Dict] = None,
    workflow_state: Optional[WorkflowState] = None,
) -> Dict:
    print("\n" + "=" * 80, flush=True)
    print("=" * 80, flush=True)
    print("STARTING WORKFLOW", flush=True)
    print("=" * 80, flush=True)
    print(f"File: {file_name}", flush=True)
    print(f"Application URL: {application_url}", flush=True)
    print(f"Framework: {framework}", flush=True)
    print(f"Email: {email}", flush=True)
    print("=" * 80 + "\n", flush=True)
    log.info(
        f"Starting workflow - File: {file_name}, Framework: {framework}, URL: {application_url}"
    )
    if workflow_state is None:
        workflow_state = WorkflowState(email)
    session_id = workflow_state.session_id
    try:
        print("\n" + "-" * 80, flush=True)
        print("AGENT 1: Document Reader & URL Validator - STARTING", flush=True)
        print("-" * 80, flush=True)
        log.info("=" * 50)
        log.info("AGENT 1: Document Reader & URL Validator - STARTING")
        log.info("=" * 50)
        workflow_state.update_status("agent1_running")
        print("   [AGENT 1] Calling process_agent1 function...", flush=True)
        agent1_output = await agent1_ui_reader.process_agent1(
            document_file, file_name, application_url, email
        )
        print("   [AGENT 1] process_agent1 function completed", flush=True)
        workflow_state.update_agent_output("agent1", agent1_output)
        workflow_state.save_agent_file("agent1", "output.json", agent1_output)
        print("AGENT 1: Document Reader & URL Validator - COMPLETED", flush=True)
        log.info("=" * 50)
        log.info("AGENT 1: Document Reader & URL Validator - COMPLETED")
        log.info("=" * 50)
        print("\n" + "-" * 80, flush=True)
        print("AGENT 2: Test Case Reader & Flow Generator - STARTING", flush=True)
        print("-" * 80, flush=True)
        log.info("=" * 50)
        log.info("AGENT 2: Test Case Reader & Flow Generator - STARTING")
        log.info("=" * 50)
        workflow_state.update_status("agent2_running")
        print("   [AGENT 2] Calling process_agent2 function...", flush=True)
        agent2_output = await agent2_test_case_reader.process_agent2(agent1_output)
        print("   [AGENT 2] process_agent2 function completed", flush=True)
        workflow_state.update_agent_output("agent2", agent2_output)
        workflow_state.save_agent_file("agent2", "output.json", agent2_output)
        print("AGENT 2: Test Case Reader & Flow Generator - COMPLETED", flush=True)
        log.info("=" * 50)
        log.info("AGENT 2: Test Case Reader & Flow Generator - COMPLETED")
        log.info("=" * 50)
        print("\n" + "-" * 80, flush=True)
        print("AGENT 3: Locator Scraper - STARTING", flush=True)
        print("-" * 80, flush=True)
        log.info("=" * 50)
        log.info("AGENT 3: Locator Scraper - STARTING")
        log.info("=" * 50)
        workflow_state.update_status("agent3_running")
        print("   [AGENT 3] Calling process_agent3 function...", flush=True)
        agent3_output = await agent3_locator_scraper.process_agent3(agent2_output)
        print("   [AGENT 3] process_agent3 function completed", flush=True)
        workflow_state.update_agent_output("agent3", agent3_output)
        workflow_state.save_agent_file(
            "agent3", "locators.json", agent3_output["locator_map"]
        )
        print("AGENT 3: Locator Scraper - COMPLETED", flush=True)
        log.info("=" * 50)
        log.info("AGENT 3: Locator Scraper - COMPLETED")
        log.info("=" * 50)
        print("\n" + "-" * 80, flush=True)
        print("AGENT 4: Test Executor - STARTING", flush=True)
        print("-" * 80, flush=True)
        log.info("=" * 50)
        log.info("AGENT 4: Test Executor - STARTING")
        log.info("=" * 50)
        workflow_state.update_status("agent4_running")
        print("   [AGENT 4] Calling process_agent4 function...", flush=True)
        agent4_output = await agent4_test_executor.process_agent4(
            agent3_output, framework, email, file_name, document_file
        )
        print("   [AGENT 4] process_agent4 function completed", flush=True)
        workflow_state.update_agent_output("agent4", agent4_output)
        workflow_state.save_agent_file(
            "agent4", "execution_results.json", agent4_output
        )
        print("AGENT 4: Test Executor - COMPLETED", flush=True)
        log.info("=" * 50)
        log.info("AGENT 4: Test Executor - COMPLETED")
        log.info("=" * 50)
        if agent4_output.get("needs_healing", False):
            print("\n" + "-" * 80, flush=True)
            print("AGENT 4_sub: Self-Healing Retry - STARTING", flush=True)
            print("-" * 80, flush=True)
            log.info("=" * 50)
            log.info("AGENT 4_sub: Self-Healing Retry - STARTING")
            log.info("=" * 50)
            workflow_state.update_status("agent4_sub_running")
            failed_tests = agent4_output.get("failed_tests", [])
            healing_results = []
            print(
                f"WARNING: Found {len(failed_tests)} failed tests. Attempting self-healing...",
                flush=True,
            )
            log.info(
                f"Found {len(failed_tests)} failed tests. Attempting self-healing..."
            )
            for idx, failed_test in enumerate(failed_tests[:5], 1):
                print(
                    f"   Healing attempt {idx}/{min(len(failed_tests), 5)}...",
                    flush=True,
                )
                log.info(
                    f"Healing attempt {idx}/{min(len(failed_tests), 5)} for test: {failed_test.get('name', 'Unknown')}"
                )
                healing_result = await agent4_sub_healing.process_agent4_sub(
                    failed_test, agent3_output.get("locator_map", {}), application_url
                )
                healing_results.append(healing_result)
            workflow_state.update_agent_output(
                "agent4_sub", {"healing_results": healing_results}
            )
            workflow_state.save_agent_file(
                "agent4_sub",
                "healing_results.json",
                {"healing_results": healing_results},
            )
            print(
                f"AGENT 4_sub: Self-Healing Retry - COMPLETED ({len(healing_results)} attempts)",
                flush=True,
            )
            log.info("=" * 50)
            log.info(
                f"AGENT 4_sub: Self-Healing Retry - COMPLETED ({len(healing_results)} attempts)"
            )
            log.info("=" * 50)
        print("\n" + "-" * 80, flush=True)
        print("AGENT 5: Result Downloader - STARTING", flush=True)
        print("-" * 80, flush=True)
        log.info("=" * 50)
        log.info("AGENT 5: Result Downloader - STARTING")
        log.info("=" * 50)
        workflow_state.update_status("agent5_running")
        print("   [AGENT 5] Calling process_agent5 function...", flush=True)
        zip_data = await agent5_result_downloader.process_agent5(
            agent4_output, agent3_output, framework
        )
        print("   [AGENT 5] process_agent5 function completed", flush=True)
        zip_file_path = workflow_state.save_agent_file(
            "agent5", "final_output.zip", zip_data
        )
        workflow_state.update_agent_output(
            "agent5", {"zip_file": zip_file_path, "size": len(zip_data)}
        )
        print(
            f"AGENT 5: Result Downloader - COMPLETED (ZIP size: {len(zip_data)} bytes)",
            flush=True,
        )
        log.info("=" * 50)
        log.info(
            f"AGENT 5: Result Downloader - COMPLETED (ZIP size: {len(zip_data)} bytes)"
        )
        log.info("=" * 50)
        workflow_state.update_status("completed")
        print("\n" + "=" * 80, flush=True)
        print("=" * 80, flush=True)
        print("WORKFLOW COMPLETED SUCCESSFULLY!", flush=True)
        print("=" * 80, flush=True)
        print(f"Output ZIP: {len(zip_data)} bytes", flush=True)
        print(f"Session ID: {session_id}", flush=True)
        print("=" * 80 + "\n", flush=True)
        log.info("=" * 50)
        log.info("WORKFLOW COMPLETED SUCCESSFULLY")
        log.info(f"Session ID: {session_id}, ZIP size: {len(zip_data)} bytes")
        log.info("=" * 50)
        return {
            "success": True,
            "session_id": session_id,
            "zip_data": zip_data,
            "workflow_state": {
                "agent1": agent1_output,
                "agent2": agent2_output,
                "agent3": agent3_output,
                "agent4": agent4_output,
                "agent5": {"zip_file": zip_file_path},
            },
        }
    except Exception as e:
        print("\n" + "=" * 80, flush=True)
        print("WORKFLOW FAILED", flush=True)
        print("=" * 80, flush=True)
        print(f"Error: {str(e)}", flush=True)
        print("=" * 80 + "\n", flush=True)
        log.error("=" * 50)
        log.error("WORKFLOW FAILED")
        log.error(f"Error: {e}", exc_info=True)
        log.error("=" * 50)
        workflow_state.update_status("failed")
        raise
