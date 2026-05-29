from typing import Any, Callable, Dict, Optional

from langgraph.graph import END, StateGraph

from services.playwright_docx_flow.agents.evaluator_node import process_evaluator
from services.playwright_docx_flow.agents.generator_agent import process_generator
from services.playwright_docx_flow.agents.healer_agent import process_healer
from services.playwright_docx_flow.agents.input_parser_node import process_input_parser
from services.playwright_docx_flow.agents.reporter_agent import process_reporter
from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.utils.pw_logger import get_logger
from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_orchestrator import run_swagger_agentic_workflow
# ------------------------------------------------------------------

log = get_logger("PlaywrightDocxFlow")

_status_callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None

NODE_TO_UI_AGENT = {
    "input_parser": "ui_reader",
    "generator": "generator",
    "evaluator": "script_evaluator",
    "healer": "healer",
    "reporter": "reporter",
}


def set_status_callback(callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]]):
    global _status_callback
    _status_callback = callback


def _notify(node_name: str, event: str, output: Optional[Dict[str, Any]] = None):
    if _status_callback:
        ui_agent = NODE_TO_UI_AGENT.get(node_name, node_name)
        try:
            _status_callback(ui_agent, event, output)
        except Exception as e:
            log.warning(f"Status callback error for {ui_agent}/{event}: {e}")


# ─── UI‑DOCX FLOW NODES ──────────────────────────────────────────────────────

async def _call_input_parser(state: PlaywrightDocxState) -> Dict[str, Any]:
    _notify("input_parser", "start")
    result = await process_input_parser(state)
    _notify("input_parser", "complete", {
        "locator_map": result.get("locator_map", {}),
        "success": result.get("status") != "failed",
        "error": result.get("error")
    })
    return result


async def _call_generator(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        _notify("generator", "complete", {"success": False, "error": "Skipped due to upstream failure"})
        return dict(state)
    _notify("generator", "start")
    result = await process_generator(state)
    _notify("generator", "complete", {
        "destination_folder": result.get("output_dir", "tests"),
        "success": result.get("status") != "failed",
        "error": result.get("error")
    })
    return result


async def _call_evaluator(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        _notify("evaluator", "complete", {"success": False, "error": "Skipped due to upstream failure"})
        return dict(state)
    _notify("evaluator", "start")
    result = await process_evaluator(state)

    tests = result.get("execution_results", [])
    passed = sum(1 for t in tests if t.get("status") in ("passed", "expected"))
    failed = sum(1 for t in tests if t.get("status") in ("failed", "unexpected", "timedOut"))
    skipped = sum(1 for t in tests if t.get("status") == "skipped")

    eval_output = {
        "success": result.get("status") != "failed",  # True even when tests fail — agent itself succeeded
        "total_tests": len(tests),
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "tests": tests,
        "failed_tests": result.get("failed_tests", []),
        "errors": [t.get("error", "Test failed") for t in result.get("failed_tests", [])] if result.get("failed_tests") else [],
        "evaluation_details": {"stdout": "Executed"}
    }
    _notify("evaluator", "complete", eval_output)
    return result


async def _call_healer(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        _notify("healer", "complete", {"success": False, "error": "Skipped due to upstream failure"})
        return dict(state)
    _notify("healer", "start")
    result = await process_healer(state)
    _notify("healer", "complete", {
        "healed_tests": result.get("healed_tests", []),
        "permanent_failures": result.get("permanent_failures", []),
        "success": result.get("status") != "failed",
        "error": result.get("error")
    })
    return result


async def _call_reporter(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        _notify("reporter", "complete", {"success": False, "error": "Skipped due to upstream failure"})
        return dict(state)
    _notify("reporter", "start")
    result = await process_reporter(state)
    rep_output = {
        "report": {
            "statistics": result.get("execution_summary", {})
        },
        "tests": result.get("execution_results", []),
        "execution_results": result.get("execution_results", []),  # For UI table
        "healed_tests": result.get("healed_tests", []),  # For UI table
        "permanent_failures": result.get("permanent_failures", []),  # For UI table
        "execution_summary": result.get("execution_summary", {}),  # For final metrics
        "success": result.get("status") != "failed",
        "error": result.get("error")
    }
    _notify("reporter", "complete", rep_output)
    return result


def _check_evaluator_result(state: PlaywrightDocxState) -> str:
    status = state.get("status", "")
    if status == "has_failures":
        log.info("Evaluator found failures → routing to healer")
        return "healer"
    if status == "failed":
        log.info("Evaluator or upstream failed → routing directly to reporter to finalize flow")
        return "reporter"
    log.info("All tests passed → routing to reporter")
    _notify("healer", "complete", {"healed_tests": [], "skipped": True, "details": "Skipped - no failures found", "success": True})
    return "reporter"


def build_playwright_docx_flow() -> StateGraph:
    log.info("Building Playwright Docx LangGraph flow")

    workflow = StateGraph(PlaywrightDocxState)

    workflow.add_node("input_parser", _call_input_parser)
    workflow.add_node("generator", _call_generator)
    workflow.add_node("evaluator", _call_evaluator)
    workflow.add_node("healer", _call_healer)
    workflow.add_node("reporter", _call_reporter)

    workflow.set_entry_point("input_parser")

    workflow.add_edge("input_parser", "generator")
    workflow.add_edge("generator", "evaluator")

    workflow.add_conditional_edges(
        "evaluator",
        _check_evaluator_result,
        {
            "healer": "healer",
            "reporter": "reporter",
        },
    )

    workflow.add_edge("healer", "reporter")
    workflow.add_edge("reporter", END)

    log.info("Flow built: input_parser → generator → evaluator → [healer?] → reporter")
    return workflow


def get_compiled_flow():
    return build_playwright_docx_flow().compile()


# ─── SWAGGER / API FLOW NODES ────────────────────────────────────────────────

async def _call_swagger_orchestrator(state: PlaywrightDocxState) -> Dict[str, Any]:
    """
    Single node that delegates the entire swagger/API processing to the
    dedicated orchestrator module.  the orchestrator returns a new state
    dictionary; we simply forward it on.
    """
    log.info("Swagger orchestrator node: starting")
    result = await run_swagger_flow(
        swagger_uri=state.get("swagger_uri", ""),
        docx_path=state.get("manual_docx", ""),
        output_dir=state.get("output_dir", ""),
        include_swagger_ops=bool(state.get("include_swagger_ops", False)),
        application_url=state.get("application_url", ""),
    )
    return result


def build_swagger_docx_flow() -> StateGraph:
    log.info("Building Swagger/API LangGraph flow")

    workflow = StateGraph(PlaywrightDocxState)
    workflow.add_node("swagger", _call_swagger_orchestrator)
    workflow.set_entry_point("swagger")
    workflow.add_edge("swagger", END)

    return workflow


def get_swagger_flow():
    return build_swagger_docx_flow().compile()