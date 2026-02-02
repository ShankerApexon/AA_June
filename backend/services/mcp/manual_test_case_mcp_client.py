import asyncio
import json
import subprocess
from typing import Any, Dict, List, Optional

from logger import putlog

log = putlog("ManualTestCaseMCPClient")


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


class ManualTestCaseMCPClient:

    def __init__(self):
        self._initialized = False
        self._lock = asyncio.Lock()

    async def start(self) -> bool:
        try:
            self._initialized = True
            log.info("Manual Test Case MCP client initialized successfully")
            return True
        except Exception as e:
            log.error(f"Failed to initialize Manual Test Case MCP client: {e}")
            return False

    async def stop(self):
        self._initialized = False
        log.info("Manual Test Case MCP client stopped")

    async def call_tool(
        self, name: str, arguments: Dict[str, Any] = None
    ) -> Optional[Dict]:
        if not self._initialized:
            log.error("Manual Test Case MCP not initialized")
            return None
        handlers = {
            "test_case_generate": self._generate_test_cases,
            "test_case_template": self._get_template,
            "test_case_optimize": self._optimize_coverage,
            "test_case_export": self._export_test_cases,
            "test_case_validate": self._validate_test_cases,
            "test_data_generate": self._generate_test_data,
        }
        handler = handlers.get(name)
        if handler:
            return await handler(arguments or {})
        else:
            log.error(f"Unknown tool: {name}")
            return None

    async def _generate_test_cases(self, args: Dict) -> Optional[Dict]:
        from api.app_utils import (
            call_ai_model_with_retry,
            get_model_config_for_current_module,
        )

        requirements = args.get("requirements", "")
        test_type = args.get("testType", "functional")
        count = args.get("count", 5)
        prompt = f"Generate {count} comprehensive manual test cases for the following requirements.\nTest Type: {test_type}\n\nRequirements:\n{requirements}\n\nFor each test case, include:\n1. Test Case ID (format: TC_XXX)\n2. Title\n3. Description\n4. Preconditions\n5. Test Steps (numbered)\n6. Expected Results\n7. Test Data requirements\n8. Priority (High/Medium/Low)\n9. Category\n\nReturn the test cases in JSON format as an array."
        try:
            model_config = get_model_config_for_current_module("manual_test_case")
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
            log.error(f"Failed to generate test cases: {e}")
            return None

    async def _get_template(self, args: Dict) -> Optional[Dict]:
        template_type = args.get("type", "standard")
        templates = {
            "standard": {
                "testCaseId": "TC_XXX",
                "title": "",
                "description": "",
                "preconditions": [],
                "steps": [{"stepNumber": 1, "action": "", "expectedResult": ""}],
                "testData": {},
                "priority": "Medium",
                "category": "",
                "status": "Not Executed",
            },
            "bdd": {
                "testCaseId": "TC_XXX",
                "title": "",
                "feature": "",
                "scenario": "",
                "given": [],
                "when": [],
                "then": [],
                "priority": "Medium",
                "tags": [],
            },
            "exploratory": {
                "testCaseId": "TC_XXX",
                "title": "",
                "area": "",
                "charter": "",
                "timeBox": "30 minutes",
                "notes": [],
                "bugs": [],
                "questions": [],
            },
            "api": {
                "testCaseId": "TC_XXX",
                "title": "",
                "endpoint": "",
                "method": "GET",
                "headers": {},
                "requestBody": {},
                "expectedStatusCode": 200,
                "expectedResponseSchema": {},
                "validations": [],
            },
        }
        template = templates.get(template_type, templates["standard"])
        return {"content": [{"type": "json", "text": json.dumps(template, indent=2)}]}

    async def _optimize_coverage(self, args: Dict) -> Optional[Dict]:
        from api.app_utils import (
            call_ai_model_with_retry,
            get_model_config_for_current_module,
        )

        test_cases = args.get("testCases", [])
        requirements = args.get("requirements", "")
        prompt = f"Analyze the following test cases and requirements to optimize test coverage.\n\nRequirements:\n{requirements}\n\nExisting Test Cases:\n{json.dumps(test_cases, indent=2)}\n\nProvide:\n1. Coverage analysis (what's covered, what's missing)\n2. Suggested additional test cases to improve coverage\n3. Redundant test cases that could be consolidated\n4. Risk-based prioritization recommendations\n\nReturn as structured JSON."
        try:
            model_config = get_model_config_for_current_module("manual_test_case")
            response = await call_ai_model_with_retry(prompt, config=model_config)
            return {"content": [{"type": "text", "text": response}]}
        except Exception as e:
            log.error(f"Failed to optimize coverage: {e}")
            return None

    async def _export_test_cases(self, args: Dict) -> Optional[Dict]:
        test_cases = args.get("testCases", [])
        export_format = args.get("format", "excel")
        if export_format == "csv":
            import csv
            import io

            output = io.StringIO()
            if test_cases:
                fieldnames = (
                    test_cases[0].keys()
                    if isinstance(test_cases[0], dict)
                    else ["testCase"]
                )
                writer = csv.DictWriter(output, fieldnames=fieldnames)
                writer.writeheader()
                for tc in test_cases:
                    if isinstance(tc, dict):
                        writer.writerow(tc)
            csv_content = output.getvalue()
            return {"content": [{"type": "text", "text": csv_content}]}
        elif export_format == "markdown":
            md_lines = ["# Test Cases\n"]
            for tc in test_cases:
                if isinstance(tc, dict):
                    md_lines.append(
                        f"## {tc.get('testCaseId', 'TC')}: {tc.get('title', 'Untitled')}\n"
                    )
                    md_lines.append(
                        f"**Description:** {tc.get('description', 'N/A')}\n"
                    )
                    md_lines.append(f"**Priority:** {tc.get('priority', 'Medium')}\n")
                    if tc.get("preconditions"):
                        md_lines.append("\n**Preconditions:**\n")
                        for pre in tc.get("preconditions", []):
                            md_lines.append(f"- {pre}\n")
                    if tc.get("steps"):
                        md_lines.append("\n**Steps:**\n")
                        for step in tc.get("steps", []):
                            if isinstance(step, dict):
                                md_lines.append(
                                    f"{step.get('stepNumber', '-')}. {step.get('action', '')}\n"
                                )
                                md_lines.append(
                                    f"   - Expected: {step.get('expectedResult', '')}\n"
                                )
                            else:
                                md_lines.append(f"- {step}\n")
                    md_lines.append("\n---\n")
            return {"content": [{"type": "text", "text": "".join(md_lines)}]}
        else:
            return {
                "content": [{"type": "json", "text": json.dumps(test_cases, indent=2)}]
            }

    async def _validate_test_cases(self, args: Dict) -> Optional[Dict]:
        test_cases = args.get("testCases", [])
        validation_results = []
        required_fields = ["testCaseId", "title", "description", "steps"]
        for tc in test_cases:
            if isinstance(tc, dict):
                issues = []
                for field in required_fields:
                    if not tc.get(field):
                        issues.append(f"Missing required field: {field}")
                if tc.get("steps") and (not len(tc.get("steps", []))):
                    issues.append("Test case has empty steps")
                validation_results.append(
                    {
                        "testCaseId": tc.get("testCaseId", "Unknown"),
                        "valid": len(issues) == 0,
                        "issues": issues,
                    }
                )
        return {
            "content": [
                {"type": "json", "text": json.dumps(validation_results, indent=2)}
            ]
        }

    async def _generate_test_data(self, args: Dict) -> Optional[Dict]:
        from api.app_utils import (
            call_ai_model_with_retry,
            get_model_config_for_current_module,
        )

        data_type = args.get("dataType", "user")
        count = args.get("count", 5)
        schema = args.get("schema", {})
        prompt = f"Generate {count} realistic test data records for {data_type} testing.\n\nSchema/Fields: {(json.dumps(schema) if schema else 'Standard fields for ' + data_type)}\n\nRequirements:\n- Generate realistic, non-production data\n- Include edge cases and boundary values\n- Vary the data appropriately\n- Include both valid and some invalid test data (clearly marked)\n\nReturn as JSON array."
        try:
            model_config = get_model_config_for_current_module("manual_test_case")
            response = await call_ai_model_with_retry(prompt, config=model_config)
            import re

            json_match = re.search("\\[[\\s\\S]*\\]", response)
            if json_match:
                test_data = json.loads(json_match.group())
                return {
                    "content": [
                        {"type": "json", "text": json.dumps(test_data, indent=2)}
                    ]
                }
            else:
                return {"content": [{"type": "text", "text": response}]}
        except Exception as e:
            log.error(f"Failed to generate test data: {e}")
            return None

    async def generate_test_cases(
        self, requirements: str, test_type: str = "functional", count: int = 5
    ) -> Optional[List[Dict]]:
        result = await self.call_tool(
            "test_case_generate",
            {"requirements": requirements, "testType": test_type, "count": count},
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "[]"))
                except json.JSONDecodeError:
                    return None
        return None

    async def get_template(self, template_type: str = "standard") -> Optional[Dict]:
        result = await self.call_tool("test_case_template", {"type": template_type})
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "{}"))
                except json.JSONDecodeError:
                    return None
        return None

    async def export_to_markdown(self, test_cases: List[Dict]) -> Optional[str]:
        result = await self.call_tool(
            "test_case_export", {"testCases": test_cases, "format": "markdown"}
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                return content[0].get("text", "")
        return None

    async def generate_test_data(
        self, data_type: str = "user", count: int = 5, schema: Dict = None
    ) -> Optional[List[Dict]]:
        result = await self.call_tool(
            "test_data_generate",
            {"dataType": data_type, "count": count, "schema": schema or {}},
        )
        if result and "content" in result:
            content = result["content"]
            if isinstance(content, list) and len(content) > 0:
                try:
                    return json.loads(content[0].get("text", "[]"))
                except json.JSONDecodeError:
                    return None
        return None

    async def list_tools(self) -> Optional[list]:
        return [
            {
                "name": "test_case_generate",
                "description": "Generate test cases from requirements",
            },
            {"name": "test_case_template", "description": "Get test case templates"},
            {
                "name": "test_case_optimize",
                "description": "Optimize test case coverage",
            },
            {
                "name": "test_case_export",
                "description": "Export test cases to various formats",
            },
            {
                "name": "test_case_validate",
                "description": "Validate test case completeness",
            },
            {
                "name": "test_data_generate",
                "description": "Generate test data for manual testing",
            },
        ]


_manual_test_case_mcp_client_instance: Optional[ManualTestCaseMCPClient] = None


def get_manual_test_case_mcp_client() -> ManualTestCaseMCPClient:
    global _manual_test_case_mcp_client_instance
    if _manual_test_case_mcp_client_instance is None:
        _manual_test_case_mcp_client_instance = ManualTestCaseMCPClient()
    return _manual_test_case_mcp_client_instance
