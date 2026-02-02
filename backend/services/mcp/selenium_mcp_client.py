import asyncio
import json
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional, Union

from logger import putlog

log = putlog("SeleniumMCPClient")


class WindowsAsyncProcess:

    def __init__(self, process: subprocess.Popen):
        self._process = process
        self.stdin = process.stdin
        self.stdout = process.stdout
        self.stderr = process.stderr
        self.returncode = process.returncode

    def terminate(self):
        self._process.terminate()

    def kill(self):
        self._process.kill()

    async def wait(self):
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, self._process.wait)


class SeleniumMCPClient:
    MCP_PACKAGE = "@dhivakaranthonydoss/mcp-selenium"

    def __init__(self):
        self.process: Optional[
            Union[asyncio.subprocess.Process, WindowsAsyncProcess]
        ] = None
        self.request_id = 0
        self._initialized = False
        self._lock = asyncio.Lock()
        self._is_windows = sys.platform == "win32"

    async def start(self) -> bool:
        if self.process is not None:
            log.warning("Selenium MCP server already running")
            return True
        try:
            npx_path = shutil.which("npx")
            if not npx_path:
                if self._is_windows:
                    npx_path = shutil.which("npx.cmd")
                if not npx_path:
                    log.error("npx not found in PATH")
                    return False
            log.info(f"Starting Selenium MCP server using: {npx_path}")
            if self._is_windows:
                proc = subprocess.Popen(
                    [npx_path, "-y", self.MCP_PACKAGE],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    creationflags=(
                        subprocess.CREATE_NO_WINDOW
                        if hasattr(subprocess, "CREATE_NO_WINDOW")
                        else 0
                    ),
                )
                self.process = WindowsAsyncProcess(proc)
            else:
                self.process = await asyncio.create_subprocess_exec(
                    npx_path,
                    "-y",
                    self.MCP_PACKAGE,
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                )
            await self._initialize()
            log.info("Selenium MCP server started successfully")
            return True
        except Exception as e:
            log.error(f"Failed to start Selenium MCP server: {e}")
            self.process = None
            return False

    async def stop(self):
        if self.process is not None:
            try:
                self.process.terminate()
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self.process.kill()
            except Exception as e:
                log.warning(f"Error stopping Selenium MCP server: {e}")
            finally:
                self.process = None
                self._initialized = False
                log.info("Selenium MCP server stopped")

    async def _initialize(self):
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "AssureAlpha-Selenium", "version": "1.0.0"},
            },
        }
        response = await self._send_request(init_request)
        if response and "result" in response:
            self._initialized = True
            log.info(
                f"Selenium MCP initialized: {response.get('result', {}).get('serverInfo', {})}"
            )
        else:
            raise RuntimeError(f"Selenium MCP initialization failed: {response}")

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    async def _send_request(self, request: Dict) -> Optional[Dict]:
        if self.process is None or self.process.stdin is None:
            log.error("Selenium MCP server not running")
            return None
        async with self._lock:
            try:
                request_json = json.dumps(request) + "\n"
                if self._is_windows:
                    loop = asyncio.get_running_loop()
                    await loop.run_in_executor(
                        None,
                        lambda: (
                            self.process.stdin.write(request_json.encode()),
                            self.process.stdin.flush(),
                        ),
                    )
                else:
                    self.process.stdin.write(request_json.encode())
                    await self.process.stdin.drain()
                if self.process.stdout is None:
                    return None
                if self._is_windows:
                    loop = asyncio.get_running_loop()
                    response_line = await asyncio.wait_for(
                        loop.run_in_executor(None, self.process.stdout.readline),
                        timeout=60.0,
                    )
                else:
                    response_line = await asyncio.wait_for(
                        self.process.stdout.readline(), timeout=60.0
                    )
                if not response_line:
                    return None
                return json.loads(
                    response_line.decode()
                    if isinstance(response_line, bytes)
                    else response_line
                )
            except asyncio.TimeoutError:
                log.error("Selenium MCP request timed out")
                return None
            except Exception as e:
                log.error(f"Selenium MCP request failed: {e}")
                return None

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("Selenium MCP not initialized")
            return None
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments or {}},
        }
        response = await self._send_request(request)
        if response and "result" in response:
            return response["result"]
        elif response and "error" in response:
            log.error(f"Selenium MCP tool error: {response['error']}")
            return None
        return None

    async def navigate(self, url: str) -> bool:
        result = await self.call_tool("selenium_navigate", {"url": url})
        return result is not None

    async def click(self, selector: str, by: str = "css") -> bool:
        result = await self.call_tool(
            "selenium_click", {"selector": selector, "by": by}
        )
        return result is not None

    async def type_text(self, selector: str, text: str, by: str = "css") -> bool:
        result = await self.call_tool(
            "selenium_type", {"selector": selector, "text": text, "by": by}
        )
        return result is not None

    async def get_element(self, selector: str, by: str = "css") -> Optional[Dict]:
        return await self.call_tool(
            "selenium_get_element", {"selector": selector, "by": by}
        )

    async def take_screenshot(self) -> Optional[bytes]:
        result = await self.call_tool("selenium_screenshot")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                import base64

                data = content[0].get("data", "")
                if data:
                    return base64.b64decode(data)
        return None

    async def execute_script(self, script: str, args: list = None) -> Optional[Any]:
        result = await self.call_tool(
            "selenium_execute_script", {"script": script, "args": args or []}
        )
        if result and "content" in result:
            return result["content"]
        return None

    async def get_page_source(self) -> Optional[str]:
        result = await self.call_tool("selenium_get_page_source")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def list_tools(self) -> Optional[list]:
        request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "tools/list",
            "params": {},
        }
        response = await self._send_request(request)
        if response and "result" in response:
            return response["result"].get("tools", [])
        return None


_selenium_mcp_client_instance: Optional[SeleniumMCPClient] = None


def get_selenium_mcp_client() -> SeleniumMCPClient:
    global _selenium_mcp_client_instance
    if _selenium_mcp_client_instance is None:
        _selenium_mcp_client_instance = SeleniumMCPClient()
    return _selenium_mcp_client_instance
