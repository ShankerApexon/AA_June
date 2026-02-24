import asyncio
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Union

from logger import putlog

log = putlog("PlaywrightMCPClient")


def _find_npx_path() -> Optional[str]:
    npx_path = shutil.which("npx")
    if npx_path:
        return npx_path
    if sys.platform == "win32":
        npx_path = shutil.which("npx.cmd")
        if npx_path:
            return npx_path

    backend_dir = Path(__file__).resolve().parent.parent
    node_base = backend_dir / "bin" / "node_install"
    if node_base.exists():
        for child in node_base.iterdir():
            candidate = child / "bin" / "npx"
            if candidate.exists():
                return str(candidate)
    return None


def _node_env() -> Dict[str, str]:
    env = os.environ.copy()
    backend_dir = Path(__file__).resolve().parent.parent
    node_base = backend_dir / "bin" / "node_install"
    if node_base.exists():
        for child in node_base.iterdir():
            bin_path = child / "bin"
            if bin_path.is_dir() and (bin_path / "node").exists():
                current = env.get("PATH", "")
                bp = str(bin_path)
                if bp not in current:
                    env["PATH"] = f"{bp}:{current}"
                break
    return env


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


class PlaywrightMCPClient:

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
            log.warning("MCP server already running")
            return True
        try:
            npx_path = _find_npx_path()
            if not npx_path:
                log.error("npx not found in PATH")
                return False
            log.info(f"Starting Playwright MCP server using: {npx_path}")
            env = _node_env()
            if self._is_windows:
                proc = subprocess.Popen(
                    [npx_path, "@playwright/mcp@latest"],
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
                    "@playwright/mcp@latest",
                    stdin=asyncio.subprocess.PIPE,
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.PIPE,
                    env=env,
                )
            await self._initialize()
            log.info("Playwright MCP server started successfully")
            return True
        except Exception as e:
            log.error(f"Failed to start Playwright MCP server: {e}")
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
                log.warning(f"Error stopping MCP server: {e}")
            finally:
                self.process = None
                self._initialized = False
                log.info("Playwright MCP server stopped")

    async def _initialize(self):
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "AssureAlpha", "version": "1.0.0"},
            },
        }
        response = await self._send_request(init_request)
        if response and "result" in response:
            self._initialized = True
            log.info(
                f"MCP initialized: {response.get('result', {}).get('serverInfo', {})}"
            )
        else:
            raise RuntimeError(f"MCP initialization failed: {response}")

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    async def _send_request(self, request: Dict) -> Optional[Dict]:
        if self.process is None or self.process.stdin is None:
            log.error("MCP server not running")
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
                log.error("MCP request timed out")
                return None
            except Exception as e:
                log.error(f"MCP request failed: {e}")
                return None

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("MCP not initialized")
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
            log.error(f"MCP tool error: {response['error']}")
            return None
        return None

    async def navigate(self, url: str) -> bool:
        result = await self.call_tool("browser_navigate", {"url": url})
        return result is not None

    async def click(self, element: str, ref: Optional[str] = None) -> bool:
        args = {"element": element}
        if ref:
            args["ref"] = ref
        result = await self.call_tool("browser_click", args)
        return result is not None

    async def fill(self, element: str, value: str, ref: Optional[str] = None) -> bool:
        args = {"element": element, "value": value}
        if ref:
            args["ref"] = ref
        result = await self.call_tool("browser_type", args)
        return result is not None

    async def get_snapshot(self) -> Optional[str]:
        result = await self.call_tool("browser_snapshot")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def take_screenshot(self) -> Optional[bytes]:
        result = await self.call_tool("browser_take_screenshot")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                import base64

                data = content[0].get("data", "")
                if data:
                    return base64.b64decode(data)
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


_mcp_client_instance: Optional[PlaywrightMCPClient] = None


def get_playwright_mcp_client() -> PlaywrightMCPClient:
    global _mcp_client_instance
    if _mcp_client_instance is None:
        _mcp_client_instance = PlaywrightMCPClient()
    return _mcp_client_instance
