"""
LangGraph Orchestrator for HAR-based JMeter Performance Testing Workflow.

WORKFLOW: HAR Agent -> HAR Executor -> HAR Reporter

This orchestrator generates AND executes JMeter performance tests from HAR (HTTP Archive) files.
Triggered when framework='jmeter_har' is passed to the workflow API.

Workflow Agents:
1. HAR Agent: Parses HAR file and generates complete .jmx test file (combined planner + generator)
2. HAR Executor: Runs JMeter tests and generates .jtl results
3. HAR Reporter: Analyzes results and provides performance insights

Output Files:
- .jmx file (generated from HAR with LLM-powered naming and assertions)
- Results .jtl file
- HTML performance dashboard
- Performance analysis report
"""

import logging
import os
from typing import Any, Callable, Dict, Optional

from langgraph.graph import END, StateGraph

from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_state import (
    SwaggerAgenticState,
    SwaggerWorkflowState,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_har_combined_agentic import (
    jmeter_har_combined_node,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_har_executor_agentic import (
    jmeter_har_executor_node,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_har_reporter_agentic import (
    jmeter_har_reporter_node,
)

log = logging.getLogger("SwaggerAgenticOrchestratorJMeterHAR")
# Respect LOG_LEVEL from environment
log_level_str = os.getenv("LOG_LEVEL", "WARNING").upper()
log.setLevel(getattr(logging, log_level_str, logging.WARNING))

# Status callback for UI updates
_status_callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None

NODE_TO_UI_AGENT = {
    "har_agent": "test_generator",
    "har_executor": "test_executor",
    "har_reporter": "test_reporter",
}


def set_status_callback(callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]]):
    """Set callback for status updates."""
    global _status_callback
    print(f"\n{'#'*80}")
    print(f"[SET_CALLBACK] CALLED with callback: {callback}")
    print(f"[SET_CALLBACK] Callback type: {type(callback)}")
    print(f"[SET_CALLBACK] Callback name: {getattr(callback, '__name__', 'NO_NAME')}")
    print(f"[SET_CALLBACK] Current global _status_callback: {_status_callback}")
    _status_callback = callback
    print(f"[SET_CALLBACK] AFTER assignment - _status_callback is now: {_status_callback}")
    print(f"[SET_CALLBACK] Are they the same object? {_status_callback is callback}")
    print(f"{'#'*80}\n")
    log.warning(f"[SET_CALLBACK] Registered callback: {callback}")


def _notify(node_name: str, event: str, output: Optional[Dict[str, Any]] = None):
    """Notify UI of agent status."""
    print(f"[ORCHESTRATOR_NOTIFY] Called with node={node_name}, event={event}, callback_exists={_status_callback is not None}")
    log.warning(f"[ORCHESTRATOR_NOTIFY] node={node_name}, event={event}, has_callback={_status_callback is not None}")
    
    if _status_callback:
        ui_agent = NODE_TO_UI_AGENT.get(node_name, node_name)
        try:
            print(f"[ORCHESTRATOR_NOTIFY] About to call: {_status_callback}")
            print(f"[ORCHESTRATOR_NOTIFY] Callback type: {type(_status_callback)}")
            print(f"[ORCHESTRATOR_NOTIFY] Calling callback for agent={ui_agent}, event={event}")
            log.warning(f"[ORCHESTRATOR_NOTIFY] Invoking callback: agent={ui_agent}, event={event}")
            
            # Try calling with explicit argument unpacking to see if there's a signature mismatch
            print(f"[ORCHESTRATOR_NOTIFY] Calling with args: agent_name='{ui_agent}', event='{event}', output={output is not None}")
            _status_callback(ui_agent, event, output)
            
            print(f"[ORCHESTRATOR_NOTIFY] Callback completed for {ui_agent}")
            log.warning(f"[ORCHESTRATOR_NOTIFY] Callback returned successfully for {ui_agent}")
        except Exception as e:
            print(f"[ORCHESTRATOR_NOTIFY] ERROR: {e}")
            log.error(f"[ORCHESTRATOR_NOTIFY] Status callback error for {ui_agent}/{event}: {e}", exc_info=True)
    else:
        print(f"[ORCHESTRATOR_NOTIFY] NO CALLBACK SET - cannot notify for {node_name}/{event}")
        log.warning(f"[ORCHESTRATOR_NOTIFY] No status callback set, cannot notify for {node_name}/{event}")


# ─── AGENT NODES ────────────────────────────────────────────────────────────

async def _call_har_agent(state: SwaggerAgenticState) -> Dict[str, Any]:
    """HAR Agent node: Parse HAR file and generate JMX in one step."""
    log.info("\n" + "=" * 80)
    log.info("#### HAR AGENT STARTED ####")
    log.info("=" * 80)
    _notify("har_agent", "start")
    
    try:
        result = await jmeter_har_combined_node(state)
        
        if result.get("status") == "failed":
            raise Exception(result.get("error", "HAR agent failed"))
        
        update = {
            "jmx_file": result.get("jmx_file", ""),
            "jmx_filename": result.get("jmx_filename", ""),
            "test_count": result.get("test_count", 0),
            "base_url": result.get("base_url", ""),
            "target_host": result.get("target_host", ""),
            "uses_jsessionid": result.get("uses_jsessionid", False),
            "csrf_fields": result.get("csrf_fields", []),
            "login_step": result.get("login_step", -1),
            "status": "har_generation_complete",
            "current_agent": "har_agent",
        }
        
        _notify("har_agent", "complete", {
            "jmx_file": result.get("jmx_file", ""),
            "test_count": result.get("test_count", 0),
        })
        log.info("\n" + "=" * 80)
        log.info("#### HAR AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  JMX file: {result.get('jmx_file', '')}")
        log.info(f"  Test count: {result.get('test_count', 0)}")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"HAR Agent error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### HAR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "har_agent",
        }
        _notify("har_agent", "failed", {"error": str(e)})
        return error_update


async def _call_har_executor(state: SwaggerAgenticState) -> Dict[str, Any]:
    """HAR Executor node: Execute JMeter tests."""
    log.info("\n" + "=" * 80)
    log.info("#### HAR EXECUTOR AGENT STARTED ####")
    log.info("=" * 80)
    _notify("har_executor", "start")
    
    try:
        result = await jmeter_har_executor_node(state)
        
        if result.get("status") == "failed":
            raise Exception(result.get("error", "HAR executor failed"))
        
        update = {
            "jtl_file": result.get("jtl_file", ""),
            "jtl_filename": result.get("jtl_filename", ""),
            "html_report_dir": result.get("html_report_dir", ""),
            "html_report_index": result.get("html_report_index", ""),
            "execution_log": result.get("execution_log", ""),
            "file_size": result.get("file_size", 0),
            "output_dir": state.get("output_dir", ""),  # CRITICAL: Pass to reporter for ZIP
            "status": "har_execution_complete",
            "current_agent": "har_executor",
        }
        
        _notify("har_executor", "complete", {
            "jtl_file": result.get("jtl_file", ""),
            "html_report_dir": result.get("html_report_dir", ""),
        })
        log.info("\n" + "=" * 80)
        log.info("#### HAR EXECUTOR AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  JTL file: {result.get('jtl_file', '')}")
        log.info(f"  HTML report: {result.get('html_report_dir', '')}")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"HAR Executor error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### HAR EXECUTOR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "har_executor",
        }
        _notify("har_executor", "failed", {"error": str(e)})
        return error_update


async def _call_har_reporter(state: SwaggerAgenticState) -> Dict[str, Any]:
    """HAR Reporter node: Analyze performance results."""
    log.info("\n" + "=" * 80)
    log.info("#### HAR REPORTER AGENT STARTED ####")
    log.info("=" * 80)
    _notify("har_reporter", "start")
    
    try:
        result = await jmeter_har_reporter_node(state)
        
        if result.get("status") == "failed":
            raise Exception(result.get("error", "HAR reporter failed"))
        
        update = {
            "analysis_report": result.get("analysis_report", ""),
            "analysis_summary": result.get("analysis_summary", ""),
            "performance_metrics": result.get("performance_metrics", {}),
            "bottlenecks": result.get("bottlenecks", []),
            "insights": result.get("insights", []),
            "samples_analyzed": result.get("samples_analyzed", 0),
            "status": "jmeter_har_workflow_complete",  # Final status
            "current_agent": "END",
        }
        
        _notify("har_reporter", "complete", {
            "analysis_report": result.get("analysis_report", ""),
            "performance_metrics": result.get("performance_metrics", {}),
        })
        log.info("\n" + "=" * 80)
        log.info("#### HAR REPORTER AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  Analysis report: {result.get('analysis_report', '')}")
        log.info(f"  Samples analyzed: {result.get('samples_analyzed', 0)}")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"HAR Reporter error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### HAR REPORTER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "har_reporter",
        }
        _notify("har_reporter", "failed", {"error": str(e)})
        return error_update


# ─── BUILD GRAPH ────────────────────────────────────────────────────────────

def create_jmeter_har_workflow_graph() -> Any:
    """Create LangGraph workflow for HAR-based JMeter performance testing."""
    
    builder = StateGraph(SwaggerAgenticState)
    
    # Add nodes: HAR Agent -> HAR Executor -> HAR Reporter
    builder.add_node("har_agent", _call_har_agent)
    builder.add_node("har_executor", _call_har_executor)
    builder.add_node("har_reporter", _call_har_reporter)
    
    # Add edges (linear workflow)
    builder.add_edge("har_agent", "har_executor")
    builder.add_edge("har_executor", "har_reporter")
    builder.add_edge("har_reporter", END)
    
    # Set entry point
    builder.set_entry_point("har_agent")
    
    return builder.compile()


async def run_jmeter_har_workflow(
    har_file_path: str,
    output_dir: str,
    email: str = "user@example.com",
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run HAR-based JMeter performance test workflow.
    
    Workflow: HAR Planner -> HAR Generator -> HAR Executor -> HAR Reporter
    
    Args:
        har_file_path: Path to HAR file
        output_dir: Directory to save generated files (.jmx, .jtl, reports)
        email: Email of workflow initiator
        session_id: Optional session ID for tracking
    
    Returns:
        Workflow execution results with jmx_file, jtl_file, and analysis_report paths
    """
    log.info("\n" + "=" * 80)
    log.info("STARTING JMETER HAR WORKFLOW")
    log.info("=" * 80)
    log.info(f"  HAR File: {har_file_path}")
    log.info(f"  Output Dir: {output_dir}")
    log.info("=" * 80 + "\n")
    
    # Ensure output_dir is an absolute path
    from pathlib import Path
    output_dir = str(Path(output_dir).resolve())
    log.info(f"Resolved output_dir to absolute path: {output_dir}")
    
    # Create initial state
    from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_state import (
        create_initial_state,
        SwaggerWorkflowState,
    )
    
    # Create workflow state for artifacts management
    workflow_state = SwaggerWorkflowState(email=email, session_id=session_id)
    artifacts_path = str(workflow_state.base_path)
    
    # Create initial state for HAR workflow
    initial_state = {
        "session_id": workflow_state.session_id,
        "har_file_path": har_file_path,
        "output_dir": output_dir,
        "email": email,
        "artifacts_path": artifacts_path,
        "status": "initialized",
        "current_agent": "initializing",
    }
    
    log.info(f"Initial state created for HAR workflow")
    log.info(f"  Session ID: {workflow_state.session_id}")
    log.info(f"  Artifacts path: {artifacts_path}")
    
    # NOTE: Status callback is already registered by workflow_routes.py
    # Do NOT call set_status_callback() here as it would overwrite the external callback
    
    # Build and run workflow
    graph = create_jmeter_har_workflow_graph()
    
    log.info("\n" + "=" * 80)
    log.info("EXECUTING HAR WORKFLOW GRAPH")
    log.info("=" * 80)
    
    # Run the workflow
    result = await graph.ainvoke(initial_state)
    
    log.info("\n" + "=" * 80)
    log.info("HAR WORKFLOW COMPLETE")
    log.info("=" * 80)
    log.info(f"  Final status: {result.get('status', 'unknown')}")
    log.info(f"  JMX file: {result.get('jmx_file', 'N/A')}")
    log.info(f"  JTL file: {result.get('jtl_file', 'N/A')}")
    log.info(f"  Analysis report: {result.get('analysis_report', 'N/A')}")
    log.info("=" * 80 + "\n")
    
    # Ensure output_dir is in final result for workflow routes
    result["output_dir"] = output_dir
    
    return result
