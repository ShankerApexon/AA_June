import asyncio
import sys
from typing import Any, Dict, Optional

from services.playwright_docx_flow.graph.playwright_docx_flow import (
    get_compiled_flow,
    set_status_callback,
)
from services.playwright_docx_flow.utils.pw_logger import get_logger
import json
from api.websocket_manager import ws_mgr

log = get_logger("Main")


async def run_playwright_docx_flow(
    docx_file_path: str,
    application_url: str,
    workflow_state=None,
) -> Dict[str, Any]:
    log.info(f"Starting Playwright Docx Flow")
    log.info(f"  Docx: {docx_file_path}")
    log.info(f"  URL:  {application_url}")

    loop = asyncio.get_running_loop()
    if workflow_state:
        _setup_status_callback(workflow_state, loop)

    initial_state = {
        "docx_file_path": docx_file_path,
        "application_url": application_url,
        "base_url": "",
        "input_filename": "",
        "output_dir": "",
        "test_cases": [],
        "generated_scripts": [],
        "execution_results": [],
        "failed_tests": [],
        "healed_tests": [],
        "retry_tracker": {},
        "permanent_failures": [],
        "report_path": "",
        "zip_path": "",
        "execution_summary": {},
        "status": "initialized",
        "error": None,
        "current_node": "",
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
            "error": final_state.get("error"),
            "output_dir": final_state.get("output_dir", ""),
        }
    finally:
        set_status_callback(None)


def _setup_status_callback(workflow_state, loop: asyncio.AbstractEventLoop):
    def _on_status(agent_name: str, event: str, output: Optional[Dict[str, Any]] = None):
        try:
            if event == "start":
                workflow_state.start_agent_execution(agent_name)
            elif event == "complete":
                workflow_state.update_agent_output(
                    agent_name, output or {"success": True}
                )
            try:
                msg = json.dumps({"agent": agent_name, "event": event, "output": output})
                log.info(f"Publishing WS message for session {workflow_state.session_id}: {msg}")
                sess_id = workflow_state.session_id

                def _do_send():
                    loop.create_task(ws_mgr.send(sess_id, msg))

                try:
                    asyncio.create_task(ws_mgr.send(sess_id, msg))
                except RuntimeError:
                    loop.call_soon_threadsafe(_do_send)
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
