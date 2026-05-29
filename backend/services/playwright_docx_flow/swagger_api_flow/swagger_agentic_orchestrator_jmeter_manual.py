"""
LangGraph Orchestrator for Manual Perf. Test Scenario workflow.

WORKFLOW:
1) Manual HAR Creator (DOCX steps -> HAR)
2) Manual Generator (HAR -> JMX)
3) Manual Executor (run JMX -> JTL/HTML)
4) Manual Reporter (analyze JTL)
"""

import logging
import os
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from langgraph.graph import END, StateGraph

from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_state import (
    SwaggerAgenticState,
    SwaggerWorkflowState,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_manual_har_creator_agentic import (
    jmeter_manual_har_creator_node,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_manual_generator_agentic import (
    jmeter_har_combined_node as jmeter_manual_generator_node,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_manual_executor_agentic import (
    jmeter_har_executor_node as jmeter_manual_executor_node,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_manual_reporter_agentic import (
    jmeter_har_reporter_node as jmeter_manual_reporter_node,
)

log = logging.getLogger("SwaggerAgenticOrchestratorJMeterManual")
log_level_str = os.getenv("LOG_LEVEL", "WARNING").upper()
log.setLevel(getattr(logging, log_level_str, logging.WARNING))

_status_callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None

NODE_TO_UI_AGENT = {
    "manual_har_creator": "test_planner",
    "manual_generator": "test_generator",
    "manual_executor": "test_executor",
    "manual_reporter": "test_reporter",
}


def set_status_callback(callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]]):
    global _status_callback
    _status_callback = callback


def _notify(node_name: str, event: str, output: Optional[Dict[str, Any]] = None):
    if _status_callback:
        try:
            ui_agent = NODE_TO_UI_AGENT.get(node_name, node_name)
            _status_callback(ui_agent, event, output)
        except Exception as e:
            log.error(f"Status callback error for {node_name}/{event}: {e}", exc_info=True)


async def _call_manual_har_creator(state: SwaggerAgenticState) -> Dict[str, Any]:
    _notify("manual_har_creator", "start")
    try:
        result = await jmeter_manual_har_creator_node(state)
        if result.get("status") == "failed":
            raise Exception(result.get("error", "Manual HAR creator failed"))
        update = {
            "har_file_path": result.get("har_file_path", ""),
            "har_filename": result.get("har_filename", ""),
            "steps_count": result.get("steps_count", 0),
            "status": "manual_har_creation_complete",
            "current_agent": "manual_har_creator",
        }
        _notify("manual_har_creator", "complete", update)
        return update
    except Exception as e:
        _notify("manual_har_creator", "failed", {"error": str(e)})
        return {"status": "failed", "error_message": str(e), "current_agent": "manual_har_creator"}


async def _call_manual_generator(state: SwaggerAgenticState) -> Dict[str, Any]:
    _notify("manual_generator", "start")
    try:
        result = await jmeter_manual_generator_node(state)
        if result.get("status") == "failed":
            raise Exception(result.get("error", "Manual generator failed"))
        update = {
            "jmx_file": result.get("jmx_file", ""),
            "jmx_filename": result.get("jmx_filename", ""),
            "test_count": result.get("test_count", 0),
            "base_url": result.get("base_url", ""),
            "target_host": result.get("target_host", ""),
            "uses_jsessionid": result.get("uses_jsessionid", False),
            "csrf_fields": result.get("csrf_fields", []),
            "login_step": result.get("login_step", -1),
            "status": "manual_generation_complete",
            "current_agent": "manual_generator",
        }
        _notify("manual_generator", "complete", update)
        return update
    except Exception as e:
        _notify("manual_generator", "failed", {"error": str(e)})
        return {"status": "failed", "error_message": str(e), "current_agent": "manual_generator"}


async def _call_manual_executor(state: SwaggerAgenticState) -> Dict[str, Any]:
    _notify("manual_executor", "start")
    try:
        result = await jmeter_manual_executor_node(state)
        if result.get("status") == "failed":
            raise Exception(result.get("error", "Manual executor failed"))
        update = {
            "jtl_file": result.get("jtl_file", ""),
            "jtl_filename": result.get("jtl_filename", ""),
            "html_report_dir": result.get("html_report_dir", ""),
            "html_report_index": result.get("html_report_index", ""),
            "execution_log": result.get("execution_log", ""),
            "file_size": result.get("file_size", 0),
            "output_dir": state.get("output_dir", ""),  # CRITICAL: Pass to reporter for ZIP
            "status": "manual_execution_complete",
            "current_agent": "manual_executor",
        }
        _notify("manual_executor", "complete", update)
        return update
    except Exception as e:
        _notify("manual_executor", "failed", {"error": str(e)})
        return {"status": "failed", "error_message": str(e), "current_agent": "manual_executor"}


async def _call_manual_reporter(state: SwaggerAgenticState) -> Dict[str, Any]:
    _notify("manual_reporter", "start")
    try:
        result = await jmeter_manual_reporter_node(state)
        if result.get("status") == "failed":
            raise Exception(result.get("error", "Manual reporter failed"))
        update = {
            "analysis_report": result.get("analysis_report", ""),
            "analysis_summary": result.get("analysis_summary", ""),
            "performance_metrics": result.get("performance_metrics", {}),
            "bottlenecks": result.get("bottlenecks", []),
            "insights": result.get("insights", []),
            "samples_analyzed": result.get("samples_analyzed", 0),
            "status": "jmeter_manual_workflow_complete",
            "current_agent": "END",
        }
        _notify("manual_reporter", "complete", update)
        return update
    except Exception as e:
        _notify("manual_reporter", "failed", {"error": str(e)})
        return {"status": "failed", "error_message": str(e), "current_agent": "manual_reporter"}


def create_jmeter_manual_workflow_graph() -> Any:
    def _route_after_creator(state: SwaggerAgenticState) -> str:
        return END if state.get("status") == "failed" else "manual_generator"

    def _route_after_generator(state: SwaggerAgenticState) -> str:
        return END if state.get("status") == "failed" else "manual_executor"

    def _route_after_executor(state: SwaggerAgenticState) -> str:
        return END if state.get("status") == "failed" else "manual_reporter"

    builder = StateGraph(SwaggerAgenticState)
    builder.add_node("manual_har_creator", _call_manual_har_creator)
    builder.add_node("manual_generator", _call_manual_generator)
    builder.add_node("manual_executor", _call_manual_executor)
    builder.add_node("manual_reporter", _call_manual_reporter)
    builder.add_conditional_edges("manual_har_creator", _route_after_creator, {END: END, "manual_generator": "manual_generator"})
    builder.add_conditional_edges("manual_generator", _route_after_generator, {END: END, "manual_executor": "manual_executor"})
    builder.add_conditional_edges("manual_executor", _route_after_executor, {END: END, "manual_reporter": "manual_reporter"})
    builder.add_edge("manual_reporter", END)
    builder.set_entry_point("manual_har_creator")
    return builder.compile()


async def run_jmeter_manual_workflow(
    docx_path: str,
    output_dir: str,
    email: str = "user@example.com",
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    output_dir = str(Path(output_dir).resolve())
    workflow_state = SwaggerWorkflowState(email=email, session_id=session_id)
    artifacts_path = str(workflow_state.base_path)
    initial_state = {
        "session_id": workflow_state.session_id,
        "docx_path": docx_path,
        "output_dir": output_dir,
        "email": email,
        "artifacts_path": artifacts_path,
        "status": "initialized",
        "current_agent": "initializing",
    }
    graph = create_jmeter_manual_workflow_graph()
    result = await graph.ainvoke(initial_state)
    
    # Ensure output_dir is in result for workflow routes
    result["output_dir"] = output_dir
    
    return result

