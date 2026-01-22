import json
from pathlib import Path
from typing import Dict

from logger import putlog
from services.test_executor.base_executor import BaseExecutor

log = putlog("CypressExecutor")


class CypressExecutor(BaseExecutor):

    def __init__(self, test_folder: str, framework: str):
        super().__init__(test_folder, framework)
        self.cypress_config = self.test_folder / "cypress.config.js"
        self.test_results_json = self.test_folder / "cypress-results.json"

    async def execute_tests(self) -> Dict[str, any]:
        command = ["npx", "cypress", "run", "--headless"]
        result = self.run_command(command, timeout=600)
        log_output = f"Command: {result.get('command', '')}\n"
        log_output += f"Return Code: {result.get('returncode', -1)}\n"
        log_output += f"Stdout:\n{result.get('stdout', '')}\n"
        log_output += f"Stderr:\n{result.get('stderr', '')}\n"
        self.save_log(log_output, "cypress_execution.log")
        if result["success"]:
            test_results = self._find_test_results()
            parsed_results = self.parse_results(test_results) if test_results else {}
            return {
                "success": True,
                "summary": parsed_results,
                "log_file": str(self.test_folder / "cypress_execution.log"),
            }
        else:
            return {
                "success": False,
                "error": result.get("error") or result.get("stderr", "Unknown error"),
                "summary": {},
            }

    def _find_test_results(self) -> str:
        possible_locations = [
            self.test_folder / "cypress" / "results" / "results.json",
            self.test_folder / "cypress-results.json",
        ]
        for location in possible_locations:
            if Path(location).exists():
                return str(location)
        return ""

    def parse_results(self, result_path: str) -> Dict[str, any]:
        if not result_path or not Path(result_path).exists():
            return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}
        try:
            with open(result_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            total = 0
            passed = 0
            failed = 0
            skipped = 0
            tests = []
            if "stats" in data:
                stats = data["stats"]
                total = stats.get("tests", 0)
                passed = stats.get("passes", 0)
                failed = stats.get("failures", 0)
            if "tests" in data:
                for test in data["tests"]:
                    test_name = test.get("title", "")
                    status = test.get("state", "unknown")
                    if status == "passed":
                        passed += 1
                    elif status == "failed":
                        failed += 1
                    else:
                        skipped += 1
                    tests.append({"name": test_name, "status": status})
            return {
                "total": total,
                "passed": passed,
                "failed": failed,
                "skipped": skipped,
                "tests": tests,
                "result_file": result_path,
            }
        except Exception as e:
            log.error(f"Error parsing Cypress results: {e}")
            return {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "tests": [],
                "error": str(e),
            }
