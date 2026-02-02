import asyncio
import json
import shutil
import subprocess
import sys
from typing import Any, Dict, List, Optional, Union

from logger import putlog

log = putlog("APITestCaseMCPClient")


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


class APITestCaseMCPClient:
    MCP_PACKAGE = "@automate-io/api-testing-mcp"

    def __init__(self):
        self.process: Optional[
            Union[asyncio.subprocess.Process, WindowsAsyncProcess]
        ] = None
        self.request_id = 0
        self._initialized = False
        self._lock = asyncio.Lock()
        self._is_windows = sys.platform == "win32"
        self._use_internal = False

    async def start(self) -> bool:
        if self.process is not None:
            log.warning("API Test Case MCP server already running")
            return True
        try:
            npx_path = shutil.which("npx")
            if not npx_path:
                if self._is_windows:
                    npx_path = shutil.which("npx.cmd")
                if not npx_path:
                    log.warning("npx not found in PATH, using internal implementation")
                    self._use_internal = True
                    self._initialized = True
                    return True
            log.info(f"Starting API Test Case MCP server using: {npx_path}")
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
            log.info("API Test Case MCP server started successfully")
            return True
        except Exception as e:
            log.warning(
                f"Failed to start external MCP server: {e}, using internal implementation"
            )
            self._use_internal = True
            self._initialized = True
            return True

    async def stop(self):
        if self.process is not None:
            try:
                self.process.terminate()
                await asyncio.wait_for(self.process.wait(), timeout=5.0)
            except asyncio.TimeoutError:
                self.process.kill()
            except Exception as e:
                log.warning(f"Error stopping API Test Case MCP server: {e}")
            finally:
                self.process = None
                self._initialized = False
                self._use_internal = False
                log.info("API Test Case MCP server stopped")

    async def _initialize(self):
        if self._use_internal:
            self._initialized = True
            return
        init_request = {
            "jsonrpc": "2.0",
            "id": self._next_id(),
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "AssureAlpha-API", "version": "1.0.0"},
            },
        }
        response = await self._send_request(init_request)
        if response and "result" in response:
            self._initialized = True
            log.info(
                f"API Test Case MCP initialized: {response.get('result', {}).get('serverInfo', {})}"
            )
        else:
            log.warning(
                "External MCP initialization failed, using internal implementation"
            )
            self._use_internal = True
            self._initialized = True

    def _next_id(self) -> int:
        self.request_id += 1
        return self.request_id

    async def _send_request(self, request: Dict) -> Optional[Dict]:
        if self._use_internal:
            return None
        if self.process is None or self.process.stdin is None:
            log.error("API Test Case MCP server not running")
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
                log.error("API Test Case MCP request timed out")
                return None
            except Exception as e:
                log.error(f"API Test Case MCP request failed: {e}")
                return None

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("API Test Case MCP not initialized")
            return None
        if self._use_internal:
            return await self._handle_internal(name, arguments or {})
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
            log.error(f"API Test Case MCP tool error: {response['error']}")
            return None
        return await self._handle_internal(name, arguments or {})

    async def _handle_internal(self, name: str, args: Dict) -> Optional[Dict]:
        handlers = {
            "api_send_request": self._send_http_request,
            "api_generate_tests": self._generate_api_tests,
            "api_validate_response": self._validate_response,
            "api_import_openapi": self._import_openapi,
        }
        handler = handlers.get(name)
        if handler:
            return await handler(args)
        else:
            log.warning(f"Tool {name} not implemented in internal handler")
            return None

    async def _send_http_request(self, args: Dict) -> Optional[Dict]:
        import aiohttp

        method = args.get("method", "GET").upper()
        url = args.get("url", "")
        headers = args.get("headers", {})
        body = args.get("body")
        timeout = args.get("timeout", 30)
        if not url:
            return {"error": "URL is required"}
        try:
            async with aiohttp.ClientSession() as session:
                request_kwargs = {
                    "headers": headers,
                    "timeout": aiohttp.ClientTimeout(total=timeout),
                }
                if body:
                    if isinstance(body, dict):
                        request_kwargs["json"] = body
                    else:
                        request_kwargs["data"] = body
                async with session.request(method, url, **request_kwargs) as response:
                    response_text = await response.text()
                    try:
                        response_body = json.loads(response_text)
                    except json.JSONDecodeError:
                        response_body = response_text
                    return {
                        "content": [
                            {
                                "type": "json",
                                "text": json.dumps(
                                    {
                                        "status": response.status,
                                        "headers": dict(response.headers),
                                        "body": response_body,
                                    },
                                    indent=2,
                                ),
                            }
                        ]
                    }
        except Exception as e:
            log.error(f"HTTP request failed: {e}")
            return {"error": str(e)}

    async def _generate_api_tests(self, args: Dict) -> Optional[Dict]:
        from api.app_utils import (
            call_ai_model_with_retry,
            get_model_config_for_current_module,
        )

        endpoint = args.get("endpoint", "")
        method = args.get("method", "GET")
        description = args.get("description", "")
        request_schema = args.get("requestSchema", {})
        response_schema = args.get("responseSchema", {})
        prompt = f"Generate comprehensive API test cases for the following endpoint:\n\nEndpoint: {endpoint}\nMethod: {method}\nDescription: {description}\n\nRequest Schema: {(json.dumps(request_schema, indent=2) if request_schema else 'Not specified')}\nResponse Schema: {(json.dumps(response_schema, indent=2) if response_schema else 'Not specified')}\n\nGenerate test cases covering:\n1. Happy path / Success scenarios\n2. Error handling (4xx, 5xx responses)\n3. Input validation (missing fields, invalid formats)\n4. Boundary testing (min/max values, empty strings)\n5. Authentication/Authorization tests\n6. Performance considerations\n\nFor each test case, include:\n- Test ID\n- Title\n- Description\n- Request details (headers, body)\n- Expected response (status code, body structure)\n- Assertions to validate\n\nReturn as JSON array."
        try:
            model_config = get_model_config_for_current_module("api_test_case")
            response = await call_ai_model_with_retry(prompt, config=model_config)
            import re

            json_match = re.search("\\[[\\s\\S]*\\]", response)
            if json_match:
                test_cases = json.loads(json_match.group())
                return {
                    "content": [
                        {"type": "json", "text": json.dumps(test_cases, indent=2)}
                    ]
                }
            else:
                return {"content": [{"type": "text", "text": response}]}
        except Exception as e:
            log.error(f"Failed to generate API tests: {e}")
            return None

    async def _validate_response(self, args: Dict) -> Optional[Dict]:
        response = args.get("response", {})
        schema = args.get("schema", {})
        expected_status = args.get("expectedStatus")
        validation_results = {"valid": True, "errors": []}
        if expected_status and response.get("status") != expected_status:
            validation_results["valid"] = False
            validation_results["errors"].append(
                f"Expected status {expected_status}, got {response.get('status')}"
            )
        if schema and isinstance(response.get("body"), dict):
            body = response.get("body", {})
            required_fields = schema.get("required", [])
            for field in required_fields:
                if field not in body:
                    validation_results["valid"] = False
                    validation_results["errors"].append(
                        f"Missing required field: {field}"
                    )
        return {
            "content": [
                {"type": "json", "text": json.dumps(validation_results, indent=2)}
            ]
        }

    async def _import_openapi(self, args: Dict) -> Optional[Dict]:
        spec_url = args.get("url")
        spec_content = args.get("content")
        if spec_url:
            import aiohttp

            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(spec_url) as response:
                        spec_content = await response.text()
            except Exception as e:
                return {"error": f"Failed to fetch OpenAPI spec: {e}"}
        if not spec_content:
            return {"error": "OpenAPI specification URL or content is required"}
        try:
            if isinstance(spec_content, str):
                try:
                    spec = json.loads(spec_content)
                except json.JSONDecodeError:
                    import yaml

                    spec = yaml.safe_load(spec_content)
            else:
                spec = spec_content
            endpoints = []
            paths = spec.get("paths", {})
            for path, methods in paths.items():
                for method, details in methods.items():
                    if method in ["get", "post", "put", "delete", "patch"]:
                        endpoints.append(
                            {
                                "path": path,
                                "method": method.upper(),
                                "summary": details.get("summary", ""),
                                "operationId": details.get("operationId", ""),
                                "parameters": details.get("parameters", []),
                                "requestBody": details.get("requestBody"),
                                "responses": list(details.get("responses", {}).keys()),
                            }
                        )
            return {
                "content": [
                    {
                        "type": "json",
                        "text": json.dumps(
                            {
                                "title": spec.get("info", {}).get("title", "API"),
                                "version": spec.get("info", {}).get("version", "1.0"),
                                "endpoints": endpoints,
                            },
                            indent=2,
                        ),
                    }
                ]
            }
        except Exception as e:
            log.error(f"Failed to parse OpenAPI spec: {e}")
            return {"error": str(e)}

    async def send_request(
        self,
        url: str,
        method: str = "GET",
        headers: Dict = None,
        body: Any = None,
        timeout: int = 30,
    ) -> Optional[Dict]:
        result = await self.call_tool(
            "api_send_request",
            {
                "url": url,
                "method": method,
                "headers": headers or {},
                "body": body,
                "timeout": timeout,
            },
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "{}"))
                except json.JSONDecodeError:
                    return None
        return None

    async def generate_tests(
        self,
        endpoint: str,
        method: str = "GET",
        description: str = "",
        request_schema: Dict = None,
        response_schema: Dict = None,
    ) -> Optional[List[Dict]]:
        result = await self.call_tool(
            "api_generate_tests",
            {
                "endpoint": endpoint,
                "method": method,
                "description": description,
                "requestSchema": request_schema or {},
                "responseSchema": response_schema or {},
            },
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "[]"))
                except json.JSONDecodeError:
                    return None
        return None

    async def validate_response(
        self, response: Dict, schema: Dict = None, expected_status: int = None
    ) -> Optional[Dict]:
        result = await self.call_tool(
            "api_validate_response",
            {
                "response": response,
                "schema": schema or {},
                "expectedStatus": expected_status,
            },
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "{}"))
                except json.JSONDecodeError:
                    return None
        return None

    async def import_openapi(
        self, url: str = None, content: str = None
    ) -> Optional[Dict]:
        result = await self.call_tool(
            "api_import_openapi", {"url": url, "content": content}
        )
        if result and "content" in result:
            content_list = result["content"]
            if isinstance(content_list, list) and len(content_list) > 0:
                try:
                    return json.loads(content_list[0].get("text", "{}"))
                except json.JSONDecodeError:
                    return None
        return None

    async def list_tools(self) -> Optional[list]:
        if self._use_internal:
            return [
                {"name": "api_send_request", "description": "Send HTTP requests"},
                {
                    "name": "api_generate_tests",
                    "description": "Generate API test cases",
                },
                {
                    "name": "api_validate_response",
                    "description": "Validate response against schema",
                },
                {
                    "name": "api_import_openapi",
                    "description": "Import OpenAPI/Swagger spec",
                },
            ]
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


_api_test_case_mcp_client_instance: Optional[APITestCaseMCPClient] = None


def get_api_test_case_mcp_client() -> APITestCaseMCPClient:
    global _api_test_case_mcp_client_instance
    if _api_test_case_mcp_client_instance is None:
        _api_test_case_mcp_client_instance = APITestCaseMCPClient()
    return _api_test_case_mcp_client_instance
