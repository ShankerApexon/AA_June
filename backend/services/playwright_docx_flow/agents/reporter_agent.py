import json
import os
import platform
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.executor import run_all_tests
from services.playwright_docx_flow.agents.evaluator_node import _parse_results_json
from services.playwright_docx_flow.utils.pw_logger import get_logger

# Import Langfuse configuration (gracefully handles if not installed)
try:
    from utils.langfuse_config import observe_agent
    LANGFUSE_AVAILABLE = True
except ImportError:
    LANGFUSE_AVAILABLE = False
    # Define no-op function if Langfuse not available
    def observe_agent(name):
        def decorator(func):
            return func
        return decorator

log = get_logger("ReporterAgent")

_PW_PASS = frozenset({"passed", "expected"})
_PW_FAIL = frozenset({"failed", "timedout", "interrupted", "unexpected", "error"})
_PW_SKIP = frozenset({"skipped"})


def _normalize_status(status: Any) -> str:
    return str(status or "").strip().lower().replace("_", "").replace("-", "").replace(" ", "")


def _html_report_bundle_ok(index_path: str) -> bool:
    try:
        st = os.stat(index_path)
    except OSError:
        return False
    if st.st_size < 120:
        return False
    with open(index_path, "r", encoding="utf-8", errors="ignore") as f:
        sample = f.read(12288).lower()
    if "playwright" in sample or "bundle" in sample or "specs" in sample:
        return True
    report_root = os.path.dirname(os.path.abspath(index_path))
    data_dir = os.path.join(report_root, "data")
    if os.path.isdir(data_dir):
        try:
            return any(os.scandir(data_dir))
        except OSError:
            return False
    return st.st_size > 2000


def _counts_from_execution_results(rows: list) -> tuple:
    if not rows:
        return 0, 0, 0
    statuses = [_normalize_status(t.get("status")) for t in rows]
    passed = sum(1 for status in statuses if status in _PW_PASS)
    failed = sum(1 for status in statuses if status in _PW_FAIL)
    skipped = sum(1 for status in statuses if status in _PW_SKIP)
    other = len(rows) - passed - failed - skipped
    if other > 0:
        failed += other
    return passed, failed, skipped


def _needs_final_verification_run(state: Dict[str, Any]) -> bool:
    if not state.get("execution_results"):
        return True
    initial = int(state.get("initial_failure_count") or 0)
    if initial > 0:
        return True
    if state.get("healed_tests"):
        return True
    if state.get("permanent_failures"):
        return True
    if state.get("retry_tracker"):
        return True
    return False


def _map_final_status(raw_status: Any) -> str:
    norm = _normalize_status(raw_status)
    if norm in _PW_PASS:
        return "passed"
    if norm in _PW_FAIL:
        return "failed"
    if norm in _PW_SKIP:
        return "skipped"
    return "failed"


def _build_execution_results_from_final(
    final_results: Dict[str, Any],
    prior_results: list,
    healed_tests: list,
) -> list:
    healed_map = {
        t.get("name", ""): t.get("healed_on_attempt")
        for t in healed_tests
        if t.get("name")
    }
    prior_by_name = {t.get("name"): t for t in prior_results if t.get("name")}
    rows = []
    for final_t in final_results.get("tests", []):
        name = final_t.get("name", "")
        if not name:
            continue
        status = _map_final_status(final_t.get("status"))
        prior = prior_by_name.get(name, {})
        row = {
            "name": name,
            "file": final_t.get("file") or prior.get("file", ""),
            "status": status,
            "duration": final_t.get("duration", prior.get("duration", 0)),
            "error": ""
            if status == "passed"
            else str(final_t.get("error", prior.get("error", "")))[:500],
        }
        if name in healed_map:
            row["healed_on_attempt"] = healed_map[name]
        rows.append(row)
    return rows


@observe_agent("reporter")
async def process_reporter(state: PlaywrightDocxState) -> Dict[str, Any]:
    log.info("Reporter Agent: Starting")

    if state.get("status") == "failed":
        return dict(state)

    try:
        output_dir = state["output_dir"]
        input_filename = state["input_filename"]
        healed_tests = [dict(t) for t in state.get("healed_tests", [])]
        permanent_failures = [dict(t) for t in state.get("permanent_failures", [])]
        execution_results = [dict(t) for t in state.get("execution_results", [])]
        retry_tracker = dict(state.get("retry_tracker", {}))
        initial_failure_count = int(
            state.get("initial_failure_count")
            or len(retry_tracker)
            or 0
        )

        results_json_path = os.path.join(output_dir, "playwright-results.json")
        if _needs_final_verification_run(state):
            log.info("Running final test pass for HTML & JSON report generation...")
            await run_all_tests(output_dir, headed=False)
        else:
            log.info("All tests passed on first run — skipping final re-run")

        final_results = _parse_results_json(results_json_path)

        if final_results.get("tests"):
            execution_results = _build_execution_results_from_final(
                final_results,
                execution_results,
                healed_tests,
            )
            permanent_failures = []
            for t in execution_results:
                if _normalize_status(t.get("status")) not in _PW_FAIL:
                    continue
                nm = (t.get("name") or "").strip()
                if not nm:
                    continue
                permanent_failures.append(
                    {
                        "name": nm,
                        "error": str(t.get("error", ""))[:500],
                        "total_attempts": retry_tracker.get(nm, t.get("total_attempts", 0)),
                    }
                )
        else:
            log.warning(
                "Final playwright-results.json missing or empty — using last known execution_results"
            )

        report_dest = os.path.join(output_dir, "playwright-report", "index.html")
        report_dir = os.path.dirname(report_dest)

        if os.path.isfile(report_dest) and _html_report_bundle_ok(report_dest):
            log.info("Playwright HTML report present at %s", report_dest)
        else:
            if os.path.isfile(report_dest) and not _html_report_bundle_ok(report_dest):
                log.warning(
                    "Playwright HTML report at %s looks incomplete — writing summary report",
                    report_dest,
                )
            else:
                log.warning("Playwright HTML report not found — writing summary report")
            os.makedirs(report_dir, exist_ok=True)
            _generate_fallback_report(report_dest, state)

        legacy_root_index = os.path.join(output_dir, "index.html")
        if os.path.isfile(legacy_root_index):
            try:
                os.remove(legacy_root_index)
            except OSError:
                pass

        total_tests = len(execution_results)
        passed_count, failed_count, skipped_count = _counts_from_execution_results(
            execution_results
        )
        healed_count = len(healed_tests)
        permanent_fail_count = len(permanent_failures)

        # Debug logging: show individual test statuses
        log.info(f"[REPORTER] Final execution_results statuses:")
        for i, t in enumerate(execution_results, 1):
            log.info(f"  {i}. '{t.get('name', '?')}' → status: {t.get('status', '?')}")

        execution_summary = {
            "timestamp": datetime.now().isoformat(),
            "total_tests": total_tests,
            "passed": passed_count,
            "failed": failed_count,
            "skipped": skipped_count,
            "healed_count": healed_count,
            "initial_failures": initial_failure_count,
            "permanent_failures": permanent_fail_count,
            "retry_attempts_per_test": retry_tracker,
            "healed_tests": [
                {
                    "name": t.get("name", ""),
                    "healed_on_attempt": t.get("healed_on_attempt", 0),
                }
                for t in healed_tests
            ],
            "permanent_failure_details": [
                {
                    "name": t.get("name", ""),
                    "total_attempts": t.get("total_attempts", 0),
                    "last_error": str(t.get("error", ""))[:500],
                }
                for t in permanent_failures
            ],
        }

        summary_path = os.path.join(output_dir, "execution_summary.json")
        with open(summary_path, "w", encoding="utf-8") as f:
            json.dump(execution_summary, f, indent=2)
        log.info(f"Execution summary written to {summary_path}")

        log.info(f" Output folder ready: {output_dir}")

        try:
            report_to_open = report_dest
            if os.path.exists(report_to_open) and platform.system() != "Linux" and not os.environ.get("WEBSITE_INSTANCE_ID"):
                file_url = Path(report_to_open).absolute().as_uri()
                webbrowser.open(file_url)
                log.info(f"Opened report in browser: {file_url}")
        except Exception as e:
            log.warning(f"Failed to open report in browser: {e}")

        log.info(
            f"Reporter complete: {execution_summary['total_tests']} total, "
            f"{execution_summary['passed']} passed, "
            f"{execution_summary['failed']} failed, "
            f"{execution_summary['healed_count']} healed"
        )

        updated = dict(state)
        updated.update({
            "report_path": report_dest,
            "output_dir": output_dir,
            "execution_summary": execution_summary,
            "execution_results": execution_results,  # Updated with final test statuses
            "healed_tests": healed_tests,  # Updated (may include headless_pass heals)
            "permanent_failures": permanent_failures,  # Updated (may have removed healed tests)
            "status": "completed",
            "current_node": "reporter",
        })
        return updated

    except Exception as e:
        log.error(f"Reporter Agent failed: {e}", exc_info=True)
        updated = dict(state)
        updated.update({
            "status": "failed",
            "error": str(e),
            "current_node": "reporter",
        })
        return updated


def _generate_fallback_report(report_path: str, state: Dict[str, Any]) -> None:
    execution_results = state.get("execution_results", [])
    healed_tests = state.get("healed_tests", [])
    permanent_failures = state.get("permanent_failures", [])
    _pc, _fc, _sc = _counts_from_execution_results(execution_results)

    rows = ""
    for t in execution_results:
        status = t.get("status", "unknown")
        healed_names = {h.get("name", "") for h in healed_tests}
        if t.get("name", "") in healed_names:
            status = "healed"
        css_class = {
            "passed": "pass",
            "healed": "healed",
            "failed": "fail",
        }.get(status, "skip")
        rows += f"""<tr class="{css_class}">
            <td>{t.get('name', 'N/A')}</td>
            <td>{status}</td>
            <td>{t.get('duration', 0)}ms</td>
            <td>{t.get('error', '')[:200]}</td>
        </tr>\n"""

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Playwright Test Report</title>
    <style>
        * {{ margin: 0; padding: 0; box-sizing: border-box; }}
        body {{ font-family: 'Segoe UI', system-ui, sans-serif; background: #0f172a; color: #e2e8f0; padding: 2rem; }}
        h1 {{ color: #38bdf8; margin-bottom: 1.5rem; font-size: 1.8rem; }}
        .stats {{ display: flex; gap: 1rem; margin-bottom: 2rem; flex-wrap: wrap; }}
        .stat {{ background: #1e293b; padding: 1rem 1.5rem; border-radius: 8px; min-width: 120px; }}
        .stat .label {{ font-size: 0.8rem; color: #94a3b8; text-transform: uppercase; }}
        .stat .value {{ font-size: 1.5rem; font-weight: 700; margin-top: 0.3rem; }}
        .stat.total .value {{ color: #38bdf8; }}
        .stat.passed .value {{ color: #4ade80; }}
        .stat.failed .value {{ color: #f87171; }}
        .stat.healed .value {{ color: #fbbf24; }}
        table {{ width: 100%; border-collapse: collapse; background: #1e293b; border-radius: 8px; overflow: hidden; }}
        th {{ background: #334155; padding: 0.8rem 1rem; text-align: left; font-size: 0.85rem; text-transform: uppercase; color: #94a3b8; }}
        td {{ padding: 0.8rem 1rem; border-top: 1px solid #334155; font-size: 0.9rem; }}
        tr.pass td:nth-child(2) {{ color: #4ade80; }}
        tr.fail td:nth-child(2) {{ color: #f87171; }}
        tr.healed td:nth-child(2) {{ color: #fbbf24; }}
        tr.skip td:nth-child(2) {{ color: #94a3b8; }}
    </style>
</head>
<body>
    <h1>Playwright Test Execution Report</h1>
    <div class="stats">
        <div class="stat total"><div class="label">Total</div><div class="value">{len(execution_results)}</div></div>
        <div class="stat passed"><div class="label">Passed</div><div class="value">{_pc}</div></div>
        <div class="stat failed"><div class="label">Failed</div><div class="value">{_fc}</div></div>
        <div class="stat healed"><div class="label">Healed</div><div class="value">{len(healed_tests)}</div></div>
    </div>
    <table>
        <thead><tr><th>Test Name</th><th>Status</th><th>Duration</th><th>Error</th></tr></thead>
        <tbody>{rows}</tbody>
    </table>
</body>
</html>"""

    with open(report_path, "w", encoding="utf-8") as f:
        f.write(html)
    log.info(f"Fallback HTML report generated: {report_path}")
