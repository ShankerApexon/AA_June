import asyncio
import json
import os
import sys
from typing import Any, Dict, Optional

from services.playwright_docx_flow.graph.playwright_docx_flow import (
    get_compiled_flow,
    set_status_callback,
)
from services.playwright_docx_flow.utils.pw_logger import get_logger
from api.websocket_manager import ws_mgr

log = get_logger("Main")

# Global to store orchestrator_states reference and session_id for callback
_orchestrator_cache = None
_orchestrator_session_id = None


def setup_status_callback_with_cache(workflow_state, session_id, orchestrator_states_dict):
    """Set up callback that updates both disk-based workflow_state and in-memory orchestrator_states cache."""
    global _orchestrator_cache, _orchestrator_session_id
    _orchestrator_cache = orchestrator_states_dict
    _orchestrator_session_id = session_id
    _setup_status_callback(workflow_state)


async def run_playwright_docx_flow(
    docx_file_path: str,
    application_url: str,
    workflow_state=None,
    auth_username: Optional[str] = None,
    auth_password: Optional[str] = None,
) -> Dict[str, Any]:
    log.info(f"Starting Playwright Docx Flow")
    log.info(f"  Docx: {docx_file_path}")
    log.info(f"  URL:  {application_url}")
    if auth_username:
        log.info(f"  Authentication: Enabled (username provided)")
    else:
        log.info(f"  Authentication: Not required")

    # ONLY set up callback if it hasn't been set up already by the backend
    # (backend calls setup_status_callback_with_cache which already sets up callback with cache support)
    if workflow_state and (_orchestrator_cache is None and _orchestrator_session_id is None):
        log.info("Setting up standalone callback (no cache)")
        _setup_status_callback(workflow_state)
    elif workflow_state and (_orchestrator_cache is not None):
        log.info(f"Using callback with cache support (cache: {_orchestrator_session_id})")
    else:
        log.info("No workflow_state provided")

    initial_state = {
        "docx_file_path": docx_file_path,
        "application_url": application_url,
        "base_url": "",
        "input_filename": "",
        "output_dir": "",
        "auth_username": auth_username,
        "auth_password": auth_password,
        "test_cases": [],
        "generated_scripts": [],
        "execution_results": [],
        "failed_tests": [],
        "healed_tests": [],
        "retry_tracker": {},
        "initial_failure_count": 0,
        "permanent_failures": [],
        "report_path": "",
        "zip_path": "",
        "execution_summary": {},
        "status": "initialized",
        "error": None,
        "current_node": "",
        "evaluator_mcp_notes": None,
    }

    try:
        app = get_compiled_flow()

        log.info("Invoking LangGraph flow...")
        final_state = await app.ainvoke(initial_state)

        status = final_state.get("status", "unknown")
        summary = final_state.get("execution_summary", {})

        if status == "completed":
            log.info("Flow completed successfully")
            log.info(f"  ZIP:    {final_state.get('zip_path', 'N/A')}")
            log.info(f"  Report: {final_state.get('report_path', 'N/A')}")
            log.info(f"  Total:  {summary.get('total_tests', 0)}")
            log.info(f"  Passed: {summary.get('passed', 0)}")
            log.info(f"  Failed: {summary.get('failed', 0)}")
            log.info(f"  Healed: {summary.get('healed_count', 0)}")
        elif status == "failed":
            log.error(f"Flow failed: {final_state.get('error', 'Unknown error')}")
        else:
            log.warning(f"Flow ended with status: {status}")

        return {
            "status": status,
            "zip_path": final_state.get("zip_path", ""),
            "report_path": final_state.get("report_path", ""),
            "execution_summary": summary,
            "execution_results": final_state.get("execution_results", []),
            "healed_tests": final_state.get("healed_tests", []),
            "permanent_failures": final_state.get("permanent_failures", []),
            "error": final_state.get("error"),
            "output_dir": final_state.get("output_dir", ""),
        }
    finally:
        set_status_callback(None)


def _setup_status_callback(workflow_state):
    def _on_status(agent_name: str, event: str, output: Optional[Dict[str, Any]] = None):
        try:
            if event == "start":
                workflow_state.start_agent_execution(agent_name)
            elif event == "complete":
                if isinstance(output, dict) and output.get("status") == "failed":
                    workflow_state.mark_agent_failed(
                        agent_name, str(output.get("error") or "Agent failed")
                    )
                else:
                    workflow_state.update_agent_output(
                        agent_name, output or {"success": True}
                    )
            
            # Also update in-memory orchestrator_states cache if available (for real-time UI updates)
            if _orchestrator_cache is not None and _orchestrator_session_id is not None:
                if _orchestrator_session_id in _orchestrator_cache:
                    _orchestrator_cache[_orchestrator_session_id]["agents"] = workflow_state.state.get("agents", {})
                    _orchestrator_cache[_orchestrator_session_id]["status"] = workflow_state.get_status()
                    _orchestrator_cache[_orchestrator_session_id]["last_update"] = __import__("datetime").datetime.now().isoformat()
                    
                    # Extract and cache healer agent output (for Healer Agent block display)
                    if agent_name == "healer" and event == "complete" and output:
                        log.info(f"HEALER COMPLETE EVENT DETECTED")
                        log.info(f"Output keys: {list(output.keys()) if isinstance(output, dict) else 'NOT_A_DICT'}")
                        
                        # Cache healer details for agent_details display
                        if _orchestrator_session_id and _orchestrator_session_id in _orchestrator_cache:
                            healed_tests = output.get("healed_tests", [])
                            permanent_failures = output.get("permanent_failures", [])
                            
                            _orchestrator_cache[_orchestrator_session_id].setdefault("healer_details", {})
                            _orchestrator_cache[_orchestrator_session_id]["healer_details"] = {
                                "healed_tests": healed_tests,
                                "permanent_failures": permanent_failures,
                                "healed_count": len(healed_tests),
                                "permanent_fail_count": len(permanent_failures),
                            }
                            log.info(f"CACHED HEALER DETAILS: {len(healed_tests)} healed, {len(permanent_failures)} permanent failures")
                    
                    # Extract and cache metrics from reporter agent output
                    if agent_name == "reporter" and event == "complete" and output:
                        log.info(f"REPORTER COMPLETE EVENT DETECTED")
                        log.info(f"Output type: {type(output).__name__}")
                        log.info(f"Output keys: {list(output.keys()) if isinstance(output, dict) else 'NOT_A_DICT'}")
                        log.info(f"Cache status: cache_exists={_orchestrator_cache is not None}, session_exists={_orchestrator_session_id is not None}")
                        if _orchestrator_cache and _orchestrator_session_id:
                            log.info(f"Session in cache: {_orchestrator_session_id in _orchestrator_cache}")
                        
                        # Try to extract metrics from various possible locations in reporter output
                        stats = None
                        stats_source = None
                        es = output.get("execution_summary")
                        if isinstance(es, dict) and es.get("total_tests") is not None:
                            stats = es
                            stats_source = "output['execution_summary']"
                            log.info(f"Found stats in {stats_source}")
                        if not stats and "report" in output and "statistics" in output.get("report", {}):
                            stats = output["report"]["statistics"]
                            stats_source = "output['report']['statistics']"
                            log.info(f"Found stats in {stats_source}")
                        
                        # Try: output["statistics"]
                        if not stats and "statistics" in output:
                            stats = output["statistics"]
                            stats_source = "output['statistics']"
                            log.info(f"Found stats in {stats_source}")
                        
                        # Also try reading from workflow_state if it has execution_summary
                        if not stats and workflow_state.state.get("execution_summary"):
                            stats = workflow_state.state.get("execution_summary")
                            stats_source = "workflow_state['execution_summary']"
                            log.info(f"Found stats in {stats_source}")
                        
                        if stats:
                            total = stats.get("total_tests", 0)
                            passed = stats.get("passed", 0)
                            failed = stats.get("failed", 0)
                            healed = stats.get("healed_count", 0)
                            log.info(f"Stats found: total={total}, passed={passed}, failed={failed}, healed={healed}")
                            
                            if _orchestrator_session_id and _orchestrator_session_id in _orchestrator_cache:
                                _orchestrator_cache[_orchestrator_session_id]["total_tests_executed"] = total
                                _orchestrator_cache[_orchestrator_session_id]["tests_passed"] = passed
                                _orchestrator_cache[_orchestrator_session_id]["tests_failed"] = failed
                                _orchestrator_cache[_orchestrator_session_id]["tests_healed"] = healed
                                log.info(f"CACHED METRICS from {stats_source}")
                                log.info(f"      Cache[total_tests_executed]={_orchestrator_cache[_orchestrator_session_id]['total_tests_executed']}")
                                log.info(f"      Cache[tests_passed]={_orchestrator_cache[_orchestrator_session_id]['tests_passed']}")
                                log.info(f"      Cache[tests_failed]={_orchestrator_cache[_orchestrator_session_id]['tests_failed']}")
                                log.info(f"      Cache[tests_healed]={_orchestrator_cache[_orchestrator_session_id]['tests_healed']}")
                            else:
                                log.error(f"Cannot cache: cache={_orchestrator_cache is not None}, session={_orchestrator_session_id}")
                        else:
                            log.warning(f"Could not extract stats from output. Keys checked: report, execution_summary, statistics")

                        pf_final = output.get("permanent_failures")
                        ht_final = output.get("healed_tests")
                        if (
                            _orchestrator_session_id
                            and _orchestrator_session_id in _orchestrator_cache
                            and isinstance(pf_final, list)
                            and isinstance(ht_final, list)
                        ):
                            _orchestrator_cache[_orchestrator_session_id]["healer_details"] = {
                                "healed_tests": list(ht_final),
                                "permanent_failures": list(pf_final),
                                "healed_count": len(ht_final),
                                "permanent_fail_count": len(pf_final),
                            }
                            log.info(
                                f"SYNCED healer_details after reporter: "
                                f"{len(ht_final)} healed, {len(pf_final)} permanent "
                                f"(aligned with execution_summary)"
                            )
                    
                    log.debug(f"Updated orchestrator cache for {_orchestrator_session_id}: {agent_name} {event}")
            
            # Send WebSocket message
            try:
                payload = workflow_state.get_full_status_payload()
                msg = json.dumps(payload)
                try:
                    asyncio.create_task(ws_mgr.send(workflow_state.session_id, msg))
                except RuntimeError:
                    loop = asyncio.get_event_loop()
                    loop.create_task(ws_mgr.send(workflow_state.session_id, msg))
            except Exception as e:
                log.warning(f"Failed to publish WS message: {e}")
        except Exception as e:
            log.warning(f"Status callback error for {agent_name}/{event}: {e}")

    set_status_callback(_on_status)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python -m services.playwright_docx_flow.main <docx_path> <app_url>")
        sys.exit(1)

    docx_path = sys.argv[1]
    app_url = sys.argv[2]

    result = asyncio.run(run_playwright_docx_flow(docx_path, app_url))
    print(f"\nResult: {result}")
