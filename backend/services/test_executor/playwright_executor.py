import json
from pathlib import Path
from typing import Dict

from logger import putlog
from services.test_executor.base_executor import BaseExecutor
from utils.dependency_checker import get_dependency_checker

log = putlog("PlaywrightExecutor")


class PlaywrightExecutor(BaseExecutor):

    def __init__(self, test_folder: str, framework: str):
        super().__init__(test_folder, framework)
        self.playwright_config = self.test_folder / "playwright.config.ts"
        self.test_results_json = self.test_folder / "playwright-results.json"

    async def execute_tests(self) -> Dict[str, any]:
        dependency_checker = get_dependency_checker()
        dep_check = dependency_checker.check_all()
        if not dep_check["all_ok"]:
            detailed_error = dependency_checker.get_detailed_error_message()
            concise_error = dependency_checker.get_concise_error_message()
            log.error("Dependency check failed:\n" + detailed_error)
            return {
                "success": False,
                "error": detailed_error,
                "error_short": concise_error,
                "summary": {},
                "dependency_check": dep_check,
                "setup_command": dep_check.get("instructions", {}).get(
                    "setup_script", ""
                ),
            }
        log.info(
            f" Dependencies OK - Node.js {dep_check['nodejs']['version']}, npm {dep_check['npm']['version']}"
        )
        node_modules_path = self.test_folder / "node_modules"
        if not node_modules_path.exists():
            log.info("Installing dependencies...")
            package_json = self.test_folder / "package.json"
            if not package_json.exists():
                error_msg = f"package.json not found in {self.test_folder}"
                log.error(error_msg)
                return {"success": False, "error": error_msg, "summary": {}}
            install_command = ["npm", "install"]
            install_result = self.run_command(install_command, timeout=600)
            if not install_result["success"]:
                error_detail = (
                    install_result.get("error")
                    or install_result.get("stderr")
                    or install_result.get("stdout", "")
                )
                returncode = install_result.get("returncode", -1)
                error_msg = f"Failed to install dependencies (return code: {returncode}). Error: {(error_detail if error_detail else 'Unknown error')}. Command: {' '.join(install_command)}. Working directory: {self.test_folder}"
                log.error(error_msg)
                log.error(f"Full install result: {install_result}")
                return {"success": False, "error": error_msg, "summary": {}}
        else:
            log.info(
                "node_modules already exists, skipping npm install (saves ~2-3 minutes)"
            )
        playwright_browsers = (
            self.test_folder / "node_modules" / ".cache" / "ms-playwright"
        )
        home_cache = Path.home() / ".cache" / "ms-playwright"
        browsers_installed = playwright_browsers.exists() or home_cache.exists()
        if not browsers_installed:
            log.info("Installing Playwright browsers...")
            browser_command = ["npx", "playwright", "install", "chromium"]
            browser_result = self.run_command(browser_command, timeout=600)
            if not browser_result["success"]:
                log.warning(
                    f"Failed to install browsers (might already be installed): {browser_result.get('stderr')}"
                )
        else:
            log.info(
                "Playwright browsers already installed, skipping (saves ~30 seconds)"
            )
        log.info("Running Playwright tests...")
        import os as _os
        workers = "1" if _os.environ.get("WEBSITE_SITE_NAME") else "4"
        command = ["npx", "playwright", "test", "--reporter=json", f"--workers={workers}"]
        log.info(f"Test command: {' '.join(command)}")
        log.info(f"Test folder: {self.test_folder}")
        result = self.run_command(command, timeout=600)
        json_output_file = self.test_folder / "playwright-results.json"
        if result.get("stdout"):
            try:
                with open(json_output_file, "w", encoding="utf-8") as f:
                    f.write(result["stdout"])
                log.info(f"Saved test results to: {json_output_file}")
            except Exception as e:
                log.error(f"Failed to save JSON output: {e}")
        log.info(
            f"Test execution completed with returncode: {result.get('returncode')}"
        )
        if result.get("stdout"):
            log.info(f"STDOUT: {result['stdout'][:500]}")
        if result.get("stderr"):
            log.info(f"STDERR: {result['stderr'][:500]}")
        test_results = self._find_test_results()
        log.info(f"Found test results file: {test_results}")
        parsed_results = self.parse_results(test_results) if test_results else {}
        log.info(
            f"Parsed results summary: passed={parsed_results.get('passed', 0)}, failed={parsed_results.get('failed', 0)}, total={parsed_results.get('total', 0)}"
        )
        has_results = parsed_results and parsed_results.get("total", 0) > 0
        if result["success"] or has_results:
            return {
                "success": has_results,
                "summary": parsed_results,
                "stdout": result.get("stdout", ""),
                "stderr": result.get("stderr", ""),
            }
        else:
            error_msg = result.get("error") or result.get(
                "stderr", "Tests failed or execution error"
            )
            log.error(f"Test execution failed: {error_msg}")
            return {
                "success": False,
                "error": error_msg,
                "summary": parsed_results,
                "stdout": result.get("stdout", ""),
                "stderr": result.get("stderr", ""),
            }

    def _find_test_results(self) -> str:
        possible_locations = [
            self.test_folder / "test-results.json",
            self.test_folder / "playwright-report" / "results.json",
            self.test_folder / "test-results" / "results.json",
            self.test_folder / "playwright-results.json",
        ]
        for location in possible_locations:
            if Path(location).exists():
                log.info(f"Found test results at: {location}")
                return str(location)
        log.warning("No test results file found in any expected location")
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
            if isinstance(data, dict):
                stats = data.get("stats", {})
                total = (
                    stats.get("expected", 0)
                    + stats.get("unexpected", 0)
                    + stats.get("skipped", 0)
                    + stats.get("flaky", 0)
                )
                passed = stats.get("expected", 0)
                failed = stats.get("unexpected", 0)
                skipped = stats.get("skipped", 0)

                def extract_tests(suites):
                    extracted = []
                    for suite in suites:
                        if "specs" in suite:
                            for spec in suite["specs"]:
                                if "tests" in spec:
                                    for test in spec["tests"]:
                                        status = "unknown"
                                        error_info = None
                                        duration = 0
                                        if "results" in test:
                                            for result in test["results"]:
                                                status = result.get("status", "unknown")
                                                duration = result.get("duration", 0)
                                                if (
                                                    status == "failed"
                                                    and "error" in result
                                                ):
                                                    error_info = result["error"]
                                                elif (
                                                    status == "failed"
                                                    and "errors" in result
                                                    and result["errors"]
                                                ):
                                                    error_info = (
                                                        result["errors"][0]
                                                        if result["errors"]
                                                        else None
                                                    )
                                                if status == "passed":
                                                    break
                                        test_info = {
                                            "name": spec.get("title", ""),
                                            "file": spec.get("file", ""),
                                            "status": status,
                                            "duration": duration,
                                        }
                                        if status == "failed" and error_info:
                                            test_info["error"] = error_info
                                        extracted.append(test_info)
                        if "suites" in suite:
                            extracted.extend(extract_tests(suite["suites"]))
                    return extracted

                tests = extract_tests(data.get("suites", []))
                failed_statuses = [
                    "failed",
                    "error",
                    "unexpected",
                    "timedOut",
                    "interrupted",
                ]
                failed_tests = [t for t in tests if t.get("status") in failed_statuses]
                log.info(
                    f"Extracted {len(failed_tests)} failed tests out of {len(tests)} total tests"
                )
                return {
                    "total": total,
                    "passed": passed,
                    "failed": failed,
                    "skipped": skipped,
                    "tests": tests,
                    "failed_tests": failed_tests,
                    "stats": stats,
                    "result_file": result_path,
                }
            elif isinstance(data, list):
                for suite in data:
                    if "specs" in suite:
                        for spec in suite["specs"]:
                            if "tests" in spec:
                                for test in spec["tests"]:
                                    total += 1
                                    test_name = test.get("title", "")
                                    status = test.get("status", "unknown")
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
            log.error(f"Error parsing Playwright results: {e}")
            return {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "tests": [],
                "error": str(e),
            }
