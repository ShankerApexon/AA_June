import asyncio
import json
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional, Union

from logger import putlog

log = putlog("AppiumMCPClient")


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


class AppiumMCPClient:
    MCP_PACKAGE = "appium-mcp"

    def __init__(self):
        self.process: Optional[
            Union[asyncio.subprocess.Process, WindowsAsyncProcess]
        ] = None
        self.request_id = 0
        self._initialized = False
        self._lock = asyncio.Lock()
        self._is_windows = sys.platform == "win32"
        self._session_id: Optional[str] = None

    async def start(self) -> bool:
        if self.process is not None:
            log.warning("Appium MCP server already running")
            return True
        try:
            npx_path = shutil.which("npx")
            if not npx_path:
                if self._is_windows:
                    npx_path = shutil.which("npx.cmd")
                if not npx_path:
                    log.error("npx not found in PATH")
                    return False
            log.info(f"Starting Appium MCP server using: {npx_path}")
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
            log.info("Appium MCP server started successfully")
            return True
        except Exception as e:
            log.error(f"Failed to start Appium MCP server: {e}")
            self.process = None
            return False

    async def stop(self):
        if self.process is not None:
            try:
                if self._session_id:
                    await self.end_session()
                self.process.terminate()
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self.process.kill()
            except Exception as e:
                log.warning(f"Error stopping Appium MCP server: {e}")
            finally:
                self.process = None
                self._initialized = False
                self._session_id = None
                log.info("Appium MCP server stopped")

    async def _initialize(self):
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "AssureAlpha-Appium", "version": "1.0.0"},
            },
        }
        response = await self._send_request(init_request)
        if response and "result" in response:
            self._initialized = True
            log.info(
                f"Appium MCP initialized: {response.get('result', {}).get('serverInfo', {})}"
            )
        else:
            raise RuntimeError(f"Appium MCP initialization failed: {response}")

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    async def _send_request(self, request: Dict) -> Optional[Dict]:
        if self.process is None or self.process.stdin is None:
            log.error("Appium MCP server not running")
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
                log.error("Appium MCP request timed out")
                return None
            except Exception as e:
                log.error(f"Appium MCP request failed: {e}")
                return None

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("Appium MCP not initialized")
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
            log.error(f"Appium MCP tool error: {response['error']}")
            return None
        return None

    async def start_session(
        self,
        platform: str = "android",
        device_name: str = "emulator-5554",
        app_path: Optional[str] = None,
        capabilities: Optional[Dict] = None,
    ) -> bool:
        args = {"platform": platform, "deviceName": device_name}
        if app_path:
            args["app"] = app_path
        if capabilities:
            args["capabilities"] = capabilities
        result = await self.call_tool("appium_start_session", args)
        if result and "sessionId" in str(result):
            self._session_id = result.get("sessionId")
            return True
        return result is not None

    async def end_session(self) -> bool:
        result = await self.call_tool("appium_end_session")
        if result:
            self._session_id = None
        return result is not None

    async def find_element(
        self, locator: str, strategy: str = "accessibility id"
    ) -> Optional[Dict]:
        return await self.call_tool(
            "appium_find_element", {"using": strategy, "value": locator}
        )

    async def click(self, locator: str, strategy: str = "accessibility id") -> bool:
        result = await self.call_tool(
            "appium_click", {"using": strategy, "value": locator}
        )
        return result is not None

    async def send_keys(
        self, locator: str, text: str, strategy: str = "accessibility id"
    ) -> bool:
        result = await self.call_tool(
            "appium_send_keys", {"using": strategy, "value": locator, "text": text}
        )
        return result is not None

    async def scroll(self, direction: str = "down", percent: float = 0.5) -> bool:
        result = await self.call_tool(
            "appium_scroll", {"direction": direction, "percent": percent}
        )
        return result is not None

    async def swipe(
        self, start_x: int, start_y: int, end_x: int, end_y: int, duration: int = 500
    ) -> bool:
        result = await self.call_tool(
            "appium_swipe",
            {
                "startX": start_x,
                "startY": start_y,
                "endX": end_x,
                "endY": end_y,
                "duration": duration,
            },
        )
        return result is not None

    async def tap(self, x: int, y: int) -> bool:
        result = await self.call_tool("appium_tap", {"x": x, "y": y})
        return result is not None

    async def take_screenshot(self) -> Optional[bytes]:
        result = await self.call_tool("appium_screenshot")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                import base64

                data = content[0].get("data", "")
                if data:
                    return base64.b64decode(data)
        return None

    async def get_page_source(self) -> Optional[str]:
        result = await self.call_tool("appium_get_page_source")
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def install_app(self, app_path: str) -> bool:
        result = await self.call_tool("appium_install_app", {"appPath": app_path})
        return result is not None

    async def launch_app(
        self, bundle_id: Optional[str] = None, package: Optional[str] = None
    ) -> bool:
        args = {}
        if bundle_id:
            args["bundleId"] = bundle_id
        if package:
            args["appPackage"] = package
        result = await self.call_tool("appium_launch_app", args)
        return result is not None

    async def close_app(self) -> bool:
        result = await self.call_tool("appium_close_app")
        return result is not None

    async def press_back(self) -> bool:
        result = await self.call_tool("appium_press_back")
        return result is not None

    async def get_device_info(self) -> Optional[Dict]:
        return await self.call_tool("appium_get_device_info")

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


_appium_mcp_client_instance: Optional[AppiumMCPClient] = None


def get_appium_mcp_client() -> AppiumMCPClient:
    global _appium_mcp_client_instance
    if _appium_mcp_client_instance is None:
        _appium_mcp_client_instance = AppiumMCPClient()
    return _appium_mcp_client_instance
