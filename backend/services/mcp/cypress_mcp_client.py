import asyncio
import json
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional, Union

from logger import putlog

log = putlog("CypressMCPClient")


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


class CypressMCPClient:
    MCP_PACKAGE = "@jprealini/cypress-mcp"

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
            log.warning("Cypress MCP server already running")
            return True
        try:
            npx_path = shutil.which("npx")
            if not npx_path:
                if self._is_windows:
                    npx_path = shutil.which("npx.cmd")
                if not npx_path:
                    log.error("npx not found in PATH")
                    return False
            log.info(f"Starting Cypress MCP server using: {npx_path}")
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
            log.info("Cypress MCP server started successfully")
            return True
        except Exception as e:
            log.error(f"Failed to start Cypress MCP server: {e}")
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
                log.warning(f"Error stopping Cypress MCP server: {e}")
            finally:
                self.process = None
                self._initialized = False
                log.info("Cypress MCP server stopped")

    async def _initialize(self):
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "AssureAlpha-Cypress", "version": "1.0.0"},
            },
        }
        response = await self._send_request(init_request)
        if response and "result" in response:
            self._initialized = True
            log.info(
                f"Cypress MCP initialized: {response.get('result', {}).get('serverInfo', {})}"
            )
        else:
            raise RuntimeError(f"Cypress MCP initialization failed: {response}")

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    async def _send_request(self, request: Dict) -> Optional[Dict]:
        if self.process is None or self.process.stdin is None:
            log.error("Cypress MCP server not running")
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
                        timeout=120.0,
                    )
                else:
                    response_line = await asyncio.wait_for(
                        self.process.stdout.readline(), timeout=120.0
                    )
                if not response_line:
                    return None
                return json.loads(
                    response_line.decode()
                    if isinstance(response_line, bytes)
                    else response_line
                )
            except asyncio.TimeoutError:
                log.error("Cypress MCP request timed out")
                return None
            except Exception as e:
                log.error(f"Cypress MCP request failed: {e}")
                return None

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("Cypress MCP not initialized")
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
            log.error(f"Cypress MCP tool error: {response['error']}")
            return None
        return None

    async def generate_page_object(
        self, url: str, page_name: str = "Page"
    ) -> Optional[str]:
        result = await self.call_tool(
            "cypress_generate_page_object", {"url": url, "pageName": page_name}
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def generate_test_suite(
        self, url: str, test_cases: list = None, description: str = ""
    ) -> Optional[str]:
        args = {"url": url}
        if test_cases:
            args["testCases"] = test_cases
        if description:
            args["description"] = description
        result = await self.call_tool("cypress_generate_test_suite", args)
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def discover_elements(self, url: str) -> Optional[Dict]:
        result = await self.call_tool("cypress_discover_elements", {"url": url})
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "{}"))
                except json.JSONDecodeError:
                    return {"raw": content[0].get("text", "")}
        return None

    async def get_selectors(self, url: str) -> Optional[Dict]:
        result = await self.call_tool("cypress_get_selectors", {"url": url})
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "{}"))
                except json.JSONDecodeError:
                    return {"raw": content[0].get("text", "")}
        return None

    async def validate_selectors(self, url: str, selectors: Dict) -> Optional[Dict]:
        return await self.call_tool(
            "cypress_validate_selectors", {"url": url, "selectors": selectors}
        )

    async def run_test(self, test_file: str, spec: str = None) -> Optional[Dict]:
        args = {"testFile": test_file}
        if spec:
            args["spec"] = spec
        return await self.call_tool("cypress_run_test", args)

    async def analyze_page(self, url: str) -> Optional[Dict]:
        return await self.call_tool("cypress_analyze_page", {"url": url})

    async def generate_fixtures(self, url: str) -> Optional[str]:
        result = await self.call_tool("cypress_generate_fixtures", {"url": url})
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


_cypress_mcp_client_instance: Optional[CypressMCPClient] = None


def get_cypress_mcp_client() -> CypressMCPClient:
    global _cypress_mcp_client_instance
    if _cypress_mcp_client_instance is None:
        _cypress_mcp_client_instance = CypressMCPClient()
    return _cypress_mcp_client_instance
