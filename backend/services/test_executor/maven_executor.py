import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Dict

from logger import putlog
from services.test_executor.base_executor import BaseExecutor

log = putlog("MavenExecutor")


class MavenExecutor(BaseExecutor):

    def __init__(self, test_folder: str, framework: str):
        super().__init__(test_folder, framework)
        self.pom_file = self.test_folder / "pom.xml"
        self.test_results_xml = self.test_folder / "test-results.xml"

    async def execute_tests(self) -> Dict[str, any]:
        if not self.pom_file.exists():
            log.warning(f"pom.xml not found at {self.pom_file}")
            return {"success": False, "error": "pom.xml not found", "summary": {}}
        command = ["mvn", "test", "-DskipTests=false"]
        result = self.run_command(command, timeout=600)
        log_output = f"Command: {result.get('command', '')}\n"
        log_output += f"Return Code: {result.get('returncode', -1)}\n"
        log_output += f"Stdout:\n{result.get('stdout', '')}\n"
        log_output += f"Stderr:\n{result.get('stderr', '')}\n"
        self.save_log(log_output, "maven_execution.log")
        if result["success"]:
            test_results = self._find_test_results()
            parsed_results = self.parse_results(test_results) if test_results else {}
            return {
                "success": True,
                "summary": parsed_results,
                "log_file": str(self.test_folder / "maven_execution.log"),
            }
        else:
            return {
                "success": False,
                "error": result.get("error") or result.get("stderr", "Unknown error"),
                "summary": {},
            }

    def _find_test_results(self) -> str:
        possible_locations = [
            self.test_folder / "target" / "surefire-reports" / "TEST-*.xml",
            self.test_folder / "target" / "surefire-reports" / "test-results.xml",
            self.test_folder / "test-results.xml",
        ]
        for location in possible_locations:
            if "*" in str(location):
                import glob

                matches = glob.glob(str(location))
                if matches:
                    return matches[0]
            elif Path(location).exists():
                return str(location)
        return ""

    def parse_results(self, result_path: str) -> Dict[str, any]:
        if not result_path or not Path(result_path).exists():
            return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}
        try:
            tree = ET.parse(result_path)
            root = tree.getroot()
            total = int(root.get("tests", 0))
            failures = int(root.get("failures", 0))
            errors = int(root.get("errors", 0))
            skipped = int(root.get("skipped", 0))
            passed = total - failures - errors - skipped
            tests = []
            for testcase in root.findall(".//testcase"):
                test_name = testcase.get("name", "")
                class_name = testcase.get("classname", "")
                status = "passed"
                if testcase.find("failure") is not None:
                    status = "failed"
                elif testcase.find("error") is not None:
                    status = "error"
                elif testcase.find("skipped") is not None:
                    status = "skipped"
                tests.append({"name": test_name, "class": class_name, "status": status})
            return {
                "total": total,
                "passed": passed,
                "failed": failures + errors,
                "skipped": skipped,
                "tests": tests,
                "result_file": result_path,
            }
        except Exception as e:
            log.error(f"Error parsing test results: {e}")
            return {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "tests": [],
                "error": str(e),
            }
