import json
import os
import shutil
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.executor import run_all_tests
from services.playwright_docx_flow.agents.evaluator_node import _parse_results_json
from services.playwright_docx_flow.utils.pw_logger import get_logger
from services.playwright_docx_flow.utils.zip_utils import create_zip

log = get_logger("ReporterAgent")


async def process_reporter(state: PlaywrightDocxState) -> Dict[str, Any]:
    log.info("Reporter Agent: Starting")

    if state.get("status") == "failed":
        return dict(state)

    try:
        output_dir = state["output_dir"]
        input_filename = state["input_filename"]
        healed_tests = state.get("healed_tests", [])
        permanent_failures = state.get("permanent_failures", [])
        execution_results = state.get("execution_results", [])
        retry_tracker = state.get("retry_tracker", {})

        log.info("Running final test pass for HTML & JSON report generation...")
        await run_all_tests(output_dir, headed=False)

        results_json_path = os.path.join(output_dir, "playwright-results.json")
        final_results = _parse_results_json(results_json_path)

        if final_results.get("tests"):
            for final_t in final_results.get("tests", []):
                mapped_status = "passed" if final_t.get("status") in ["passed", "expected"] else "failed"
                for t in execution_results:
                    if t.get("name") == final_t.get("name"):
                        t["status"] = mapped_status
                        if mapped_status == "passed":
                            t["error"] = ""
                            pf_idx = next((i for i, pf in enumerate(permanent_failures) if pf.get("name") == t.get("name")), None)
                            if pf_idx is not None:
                                permanent_failures.pop(pf_idx)
                                healed_tests.append({"name": t.get("name"), "healed_on_attempt": "headless_pass"})
                        else:
                            t["error"] = final_t.get("error", "Failed in final headless run")
                        break

        report_src = os.path.join(output_dir, "playwright-report", "index.html")
        report_dest = os.path.join(output_dir, "index.html")

        if os.path.exists(report_src):
            pw_report_dir = os.path.join(output_dir, "playwright-report")
            
            if os.path.exists(pw_report_dir):
                for item in os.listdir(pw_report_dir):
                    s = os.path.join(pw_report_dir, item)
                    d = os.path.join(output_dir, item)
                    if os.path.isdir(s):
                        if os.path.exists(d):
                            shutil.rmtree(d)
                        shutil.copytree(s, d)
                    else:
                        shutil.copy2(s, d)
            log.info(f"HTML report and Playwright assets fully copied to {output_dir}")
        else:
            log.warning("Playwright HTML report not found, generating basic report")
            _generate_fallback_report(report_dest, state)

        total_tests = len(execution_results)
        passed_count = sum(
            1 for t in execution_results if t.get("status") == "passed"
        )
        failed_initial = sum(
            1 for t in execution_results if t.get("status") in ("failed", "timedOut")
        )
        healed_count = len(healed_tests)
        permanent_fail_count = len(permanent_failures)

        execution_summary = {
            "timestamp": datetime.now().isoformat(),
            "total_tests": total_tests,
            "passed": passed_count,
            "failed": permanent_fail_count,
            "healed_count": healed_count,
            "initial_failures": failed_initial,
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

        zip_path = create_zip(
            source_dir=output_dir,
            zip_name=f"{input_filename}.zip",
            output_dir=output_dir,
        )
        log.info(f"Final ZIP created: {zip_path}")

        try:
            report_to_open = report_dest
            if os.path.exists(report_to_open):
                file_url = Path(report_to_open).absolute().as_uri()
                webbrowser.open(file_url)
                log.info(f"Opened report in browser: {file_url}")
        except Exception as e:
            log.warning(f"Failed to open report in browser: {e}")
        try:
            if zip_path and os.path.exists(zip_path):
                zip_url = Path(zip_path).absolute().as_uri()
                webbrowser.open(zip_url)
                log.info(f"Opened ZIP in browser (download prompt expected): {zip_url}")
        except Exception as e:
            log.warning(f"Failed to open ZIP in browser: {e}")

        log.info(
            f"Reporter complete: {execution_summary['total_tests']} total, "
            f"{execution_summary['passed']} passed, "
            f"{execution_summary['failed']} failed, "
            f"{execution_summary['healed_count']} healed"
        )

        updated = dict(state)
        updated.update({
            "report_path": report_dest,
            "zip_path": zip_path,
            "execution_summary": execution_summary,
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
        <div class="stat passed"><div class="label">Passed</div><div class="value">{sum(1 for t in execution_results if t.get('status') == 'passed')}</div></div>
        <div class="stat failed"><div class="label">Failed</div><div class="value">{len(permanent_failures)}</div></div>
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
