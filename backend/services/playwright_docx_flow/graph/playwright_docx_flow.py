from typing import Any, Callable, Dict, Optional

from langgraph.graph import END, StateGraph

from services.playwright_docx_flow.agents.evaluator_node import process_evaluator
from services.playwright_docx_flow.agents.generator_agent import process_generator
from services.playwright_docx_flow.agents.healer_agent import process_healer
from services.playwright_docx_flow.agents.input_parser_node import process_input_parser
from services.playwright_docx_flow.agents.reporter_agent import process_reporter
from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("PlaywrightDocxFlow")

_status_callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None

NODE_TO_UI_AGENT = {
    "input_parser": "ui_reader",
    "generator": "generator",
    "evaluator": "script_evaluator",
    "healer": "script_evaluator",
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


async def _call_input_parser(state: PlaywrightDocxState) -> Dict[str, Any]:
    _notify("input_parser", "start")
    result = await process_input_parser(state)
    _notify("input_parser", "complete")
    return result


async def _call_generator(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return dict(state)
    _notify("generator", "start")
    result = await process_generator(state)
    _notify("generator", "complete")
    return result


async def _call_evaluator(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return dict(state)
    _notify("evaluator", "start")
    result = await process_evaluator(state)
    eval_output = {
        "success": result.get("status") != "has_failures",
        "execution_summary": result.get("execution_summary", {}),
        "failed_tests": result.get("failed_tests", []),
    }
    _notify("evaluator", "complete", eval_output)
    return result


async def _call_healer(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return dict(state)
    _notify("healer", "start")
    result = await process_healer(state)
    _notify("healer", "complete")
    return result


async def _call_reporter(state: PlaywrightDocxState) -> Dict[str, Any]:
    if state.get("status") == "failed":
        return dict(state)
    _notify("reporter", "start")
    result = await process_reporter(state)
    _notify("reporter", "complete")
    return result


def _check_evaluator_result(state: PlaywrightDocxState) -> str:
    status = state.get("status", "")
    if status == "has_failures":
        log.info("Evaluator found failures → routing to healer")
        return "healer"
    log.info("All tests passed → routing to reporter")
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
