import json
import os
from pathlib import Path
from typing import Any, Dict, List

from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.executor import install_dependencies, run_all_tests
from services.playwright_docx_flow.utils.pw_logger import get_logger

# Import Langfuse configuration (gracefully handles if not installed)
try:
    from utils.langfuse_config import log_llm_call, observe_agent
    LANGFUSE_AVAILABLE = True
except ImportError:
    LANGFUSE_AVAILABLE = False
    # Define no-op functions if Langfuse not available
    def observe_agent(name):
        def decorator(func):
            return func
        return decorator
    def log_llm_call(*args, **kwargs):
        pass

log = get_logger("EvaluatorNode")


def _parse_results_json(results_path: str) -> Dict[str, Any]:
    if not os.path.exists(results_path):
        return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}

    try:
        with open(results_path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (json.JSONDecodeError, Exception) as e:
        log.error(f"Failed to parse results JSON: {e}")
        return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}

    if not isinstance(data, dict):
        return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}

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

    tests: List[Dict[str, Any]] = []
    _extract_tests_from_suites(data.get("suites", []), tests)

    return {
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "tests": tests,
    }


def _extract_tests_from_suites(
    suites: List[Dict], tests: List[Dict[str, Any]]
) -> None:
    for suite in suites:
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                status = "unknown"
                error_info = ""
                duration = 0
                file_path = spec.get("file", "")

                for result in test.get("results", []):
                    status = result.get("status", "unknown")
                    duration = result.get("duration", 0)
                    if status == "failed":
                        err = result.get("error", {})
                        if isinstance(err, dict):
                            error_info = err.get("message", str(err))
                        else:
                            error_info = str(err)
                    if status == "passed":
                        break
                spec_title = spec.get("title", "") or ""
                test_title = test.get("title", "") or test.get("name", "") or ""
                if spec_title and test_title and test_title != spec_title:
                    display_name = f"{spec_title} - {test_title}"
                else:
                    display_name = test_title or spec_title

                tests.append(
                    {
                        "name": display_name,
                        "file": file_path,
                        "status": status,
                        "duration": duration,
                        "error": error_info,
                    }
                )

        if "suites" in suite:
            _extract_tests_from_suites(suite["suites"], tests)


@observe_agent("evaluator")
async def process_evaluator(state: PlaywrightDocxState) -> Dict[str, Any]:
    log.info("Evaluator Node: Starting")

    if state.get("status") == "failed":
        return dict(state)

    try:
        output_dir = state["output_dir"]

        dep_result = await install_dependencies(output_dir)
        if not dep_result["success"]:
            raise RuntimeError(
                f"Dependency installation failed: {dep_result.get('stderr', '')}"
            )

        log.info("Running all Playwright tests (headless)...")
        test_result = await run_all_tests(output_dir, headed=False)

        stdout = test_result.get("stdout", "")
        results_path = os.path.join(output_dir, "playwright-results.json")
        if stdout:
            try:
                json.loads(stdout)
                with open(results_path, "w", encoding="utf-8") as f:
                    f.write(stdout)
            except json.JSONDecodeError:
                log.warning("Test stdout is not valid JSON, checking file output")

        parsed = _parse_results_json(results_path)
        log.info(
            f"Results: total={parsed['total']}, passed={parsed['passed']}, "
            f"failed={parsed['failed']}, skipped={parsed['skipped']}"
        )

        failed_statuses = {"failed", "timedOut", "interrupted", "unexpected"}
        failed_tests = [
            t for t in parsed["tests"] if t.get("status") in failed_statuses
        ]

        retry_tracker: Dict[str, int] = {}
        for ft in failed_tests:
            retry_tracker[ft.get("name", ft.get("file", "unknown"))] = 0

        log_path = os.path.join(output_dir, "logs", "evaluator_output.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(f"STDOUT:\n{test_result.get('stdout', '')}\n\n")
            f.write(f"STDERR:\n{test_result.get('stderr', '')}\n")

        status = "all_passed" if not failed_tests else "has_failures"
        log.info(f"Evaluator status: {status} ({len(failed_tests)} failures)")

        updated = dict(state)
        updated.update({
            "execution_results": parsed["tests"],
            "failed_tests": failed_tests,
            "healed_tests": [],
            "retry_tracker": retry_tracker,
            "initial_failure_count": len(failed_tests),
            "permanent_failures": [],
            "status": status,
            "current_node": "evaluator",
        })
        return updated

    except Exception as e:
        log.error(f"Evaluator Node failed: {e}", exc_info=True)
        updated = dict(state)
        updated.update({
            "status": "failed",
            "error": str(e),
            "current_node": "evaluator",
        })
        return updated
