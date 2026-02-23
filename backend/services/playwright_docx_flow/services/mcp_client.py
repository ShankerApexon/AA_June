from contextlib import asynccontextmanager
from typing import AsyncGenerator, Optional

from services.mcp.playwright_mcp_client import PlaywrightMCPClient
from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("MCPClient")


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

    snapshot = await client.get_snapshot()
    if snapshot:
        log.info(f"Captured snapshot ({len(snapshot)} chars)")
    else:
        log.warning("Failed to capture page snapshot")
    return snapshot
