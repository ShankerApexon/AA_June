import os
import platform
from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator, Dict, List, Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from services.mcp.playwright_mcp_client import PlaywrightMCPClient
from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("MCPClient")

MCP_TOOL_DESCRIPTIONS: Dict[str, str] = {
    "browser_click": 'Click an element. arguments: {"selector": "css-or-aria-selector"} or {"ref": "element-ref"}',
    "browser_console_messages": "Get browser console messages. arguments: {}",
    "browser_drag": 'Drag from one element to another. arguments: {"sourceSelector": "...", "targetSelector": "..."}',
    "browser_evaluate": 'Run JavaScript in the page. arguments: {"expression": "document.title"}',
    "browser_file_upload": 'Upload a file. arguments: {"selector": "input[type=file]", "filePath": "/path/to/file"}',
    "browser_fill_form": 'Fill multiple form fields. arguments: {"fields": [{"selector": "...", "value": "..."}]}',
    "browser_generate_locator": 'Generate a robust locator for an element. arguments: {"selector": "...", "ref": "..."}',
    "browser_handle_dialog": 'Accept or dismiss a dialog. arguments: {"action": "accept"} or {"action": "dismiss"}',
    "browser_hover": 'Hover over an element. arguments: {"selector": "css-selector"} or {"ref": "element-ref"}',
    "browser_install": "Install browser binaries. arguments: {}",
    "browser_mouse_click_xy": 'Click at exact coordinates. arguments: {"x": 100, "y": 200}',
    "browser_mouse_drag_xy": 'Drag from coordinates to coordinates. arguments: {"startX": 10, "startY": 20, "endX": 100, "endY": 200}',
    "browser_mouse_move_xy": 'Move mouse to coordinates. arguments: {"x": 100, "y": 200}',
    "browser_navigate": 'Navigate to a URL. arguments: {"url": "https://example.com"}',
    "browser_navigate_back": "Navigate back in browser history. arguments: {}",
    "browser_network_requests": "Get captured network requests. arguments: {}",
    "browser_open": 'Open a URL in a new tab. arguments: {"url": "https://example.com"}',
    "browser_pdf_save": 'Save page as PDF. arguments: {"path": "/output/page.pdf"}',
    "browser_press_key": 'Press a keyboard key. arguments: {"key": "Enter"} or {"key": "Tab"}',
    "browser_press_sequentially": 'Type text character by character. arguments: {"selector": "input", "text": "hello world"}',
    "browser_run_code": 'Run Playwright code snippet. arguments: {"code": "await page.click(...)"}',
    "browser_select_option": 'Select option from a <select>. arguments: {"selector": "select#id", "value": "option-value"}',
    "browser_snapshot": "Get the accessibility tree snapshot of the current page. arguments: {}",
    "browser_start_tracing": 'Start recording a trace. arguments: {"path": "/output/trace.zip"}',
    "browser_stop_tracing": "Stop recording a trace. arguments: {}",
    "browser_tabs": "List all open tabs. arguments: {}",
    "browser_take_screenshot": 'Take a screenshot. arguments: {"path": "/output/screenshot.png"} or arguments: {} for base64',
    "browser_type": 'Type text into an element (clears first). arguments: {"selector": "input#email", "text": "user@example.com"}',
    "browser_verify_element_visible": 'Verify an element is visible. arguments: {"selector": "css-selector"}',
    "browser_verify_list_visible": 'Verify a list of elements are visible. arguments: {"selectors": ["sel1", "sel2"]}',
    "browser_verify_text_visible": 'Verify text is visible on the page. arguments: {"text": "Add to cart"}',
    "browser_verify_value": 'Verify an input has a value. arguments: {"selector": "input#qty", "value": "1"}',
    "browser_wait_for": 'Wait for an element state. arguments: {"selector": "css", "state": "visible"} states: visible|hidden|attached|detached',
    "generator_read_log": 'Read generator log. arguments: {"outputDir": "/path/to/output"}',
    "generator_setup_page": 'Setup generator page. arguments: {"outputDir": "/path/to/output", "url": "https://..."}',
    "generator_write_test": 'Write a test file. arguments: {"outputDir": "/path/to/output", "fileName": "test.spec.ts", "content": "..."}',
    "planner_save_plan": 'Save a test plan. arguments: {"outputDir": "...", "plan": {...}}',
    "planner_setup_page": 'Setup planner. arguments: {"outputDir": "...", "url": "..."}',
    "planner_submit_plan": 'Submit a plan. arguments: {"outputDir": "...", "plan": {...}}',
    "test_debug": 'Debug a failing test. arguments: {"outputDir": "...", "testName": "TC_001"}',
    "test_list": 'List tests in output dir. arguments: {"outputDir": "/path/to/output"}',
    "test_run": 'Run tests. arguments: {"outputDir": "/path/to/output", "testFile": "tests/functional.spec.ts"}',
}


class McpToolCallArgs(BaseModel):
    arguments: Dict[str, Any] = Field(default_factory=dict, description="Tool-specific arguments as a JSON object. See tool description for required keys.")


def build_mcp_toolkit(client: PlaywrightMCPClient) -> List[StructuredTool]:
    tools: List[StructuredTool] = []
    for tool_name in MCP_TOOL_DESCRIPTIONS:
        description = MCP_TOOL_DESCRIPTIONS[tool_name]

        async def _call(arguments: Dict[str, Any] = {}, _tool_name: str = tool_name) -> Any:
            return await client.call_tool(_tool_name, arguments)

        tools.append(
            StructuredTool.from_function(
                func=None,
                coroutine=_call,
                name=tool_name,
                description=description,
                args_schema=McpToolCallArgs,
            )
        )
    return tools


build_healer_toolkit = build_mcp_toolkit


def _mcp_snapshot_settle_ms() -> int:
    raw = os.environ.get("MCP_SNAPSHOT_SETTLE_MS")
    if raw:
        try:
            return max(400, int(raw.strip()))
        except ValueError:
            pass
    if (
        platform.system() == "Linux"
        or os.environ.get("WEBSITE_INSTANCE_ID")
        or os.environ.get("KUBERNETES_SERVICE_HOST")
    ):
        return 10000
    if os.environ.get("CI") or os.environ.get("CONTAINER"):
        return 5500
    return 2800


async def _wait_for_substantive_dom(client: PlaywrightMCPClient, min_chars: int, timeout_ms: int) -> None:
    expr = f"""
    () => new Promise((resolve) => {{
      const deadline = Date.now() + {timeout_ms};
      const tick = () => {{
        const body = document.body;
        const n = body ? (body.innerText || body.textContent || '').trim().length : 0;
        if (n >= {min_chars} || Date.now() > deadline) {{
          resolve(n);
        }} else {{
          setTimeout(tick, 500);
        }}
      }};
      tick();
    }})
    """
    try:
        await client.call_tool("browser_evaluate", {"expression": expr})
    except Exception:
        pass


@asynccontextmanager
async def get_mcp_session() -> AsyncGenerator[PlaywrightMCPClient, None]:
    client = PlaywrightMCPClient()
    try:
        started = await client.start()
        if not started:
            raise RuntimeError("Failed to start Playwright MCP client")
        log.info("MCP session started")
        yield client
    finally:
        await client.stop()
        log.info("MCP session stopped")


async def capture_page_snapshot(
    client: PlaywrightMCPClient,
    url: str,
) -> Optional[str]:
    log.info(f"Navigating to {url}")
    nav_result = await client.navigate(url)
    if not nav_result:
        log.warning(f"Navigation to {url} may have failed")

    settle_ms = _mcp_snapshot_settle_ms()
    dom_wait_ms = (
        45000
        if (
            platform.system() == "Linux"
            or os.environ.get("WEBSITE_INSTANCE_ID")
            or os.environ.get("KUBERNETES_SERVICE_HOST")
        )
        else 16000
    )
    min_dom = 80

    try:
        await client.call_tool(
            "browser_evaluate",
            {
                "expression": f"""
            () => new Promise(resolve => {{
                const delay = {settle_ms};
                if (document.readyState === 'complete') {{
                    setTimeout(resolve, delay);
                }} else {{
                    window.addEventListener('load', () => setTimeout(resolve, delay));
                }}
            }})
            """
            },
        )
    except Exception:
        pass

    await _wait_for_substantive_dom(client, min_dom, dom_wait_ms)

    snapshot = await client.get_snapshot()
    short_threshold = 800
    if snapshot and len(snapshot) < short_threshold and nav_result:
        log.warning(
            "Snapshot is very short (%s chars); retrying navigation once for cold start / SPA",
            len(snapshot),
        )
        try:
            await client.navigate(url)
            retry_delay = settle_ms + 3000
            await client.call_tool(
                "browser_evaluate",
                {
                    "expression": f"""
            () => new Promise(resolve => {{
                const delay = {retry_delay};
                if (document.readyState === 'complete') {{
                    setTimeout(resolve, delay);
                }} else {{
                    window.addEventListener('load', () => setTimeout(resolve, delay));
                    setTimeout(resolve, delay + 8000);
                }}
            }})
            """
                },
            )
            await _wait_for_substantive_dom(client, min_dom, dom_wait_ms)
        except Exception:
            pass
        snapshot = await client.get_snapshot()

    if snapshot:
        log.info(f"Captured snapshot ({len(snapshot)} chars)")
        if len(snapshot) < short_threshold:
            log.warning(
                "Snapshot still short after waits — generated tests may be inaccurate on this host"
            )
    else:
        log.warning("Failed to capture page snapshot")
    return snapshot
