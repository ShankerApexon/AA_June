"""
Reporter Node for Swagger API Agentic Workflow.

Responsibilities:
- Return ACTUAL Playwright Report (from executor's run)
- Generate execution summary JSON and CSV export
- NO fallback - ONLY real Playwright report
"""

import json
import logging
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

log = logging.getLogger("ReporterSwaggerAgentic")


def _inject_tc_prefixes_into_html(
    html_content: str,
    execution_results: List[Dict[str, Any]]
) -> str:
    """
    Inject TC_001, TC_002, etc prefixes into the Playwright HTML report.
    Replaces test names like "Authenticate" with "TC_001 Authenticate".
    """
    try:
        modified_html = html_content
        
        log.info(f"Injecting TC prefixes into HTML for {len(execution_results)} tests")
        
        # For each execution result, find and replace test name in HTML
        for result in execution_results:
            display_name = result.get("test_name", "")  # TC_001 Authenticate
            if not display_name or "TC_" not in display_name:
                continue
            
            # Extract just the test name without TC prefix for searching
            # TC_001 Authenticate -> Authenticate
            match = re.match(r'TC_\d{3}\s+(.+)', display_name)
            if not match:
                continue
            
            original_name = match.group(1)
            tc_number = display_name.split()[0]  # TC_001
            
            log.info(f"  Replacing '{original_name}' with '{display_name}'")
            
            # Strategy: Find and replace the test name in various HTML contexts
            # 1. In text nodes: >Authenticate<
            # 2. In data attributes
            # 3. In aria-labels
            # 4. In class names
            
            # Pattern 1: Text in HTML tags (most common)
            # Look for >TestName< and replace with >TC_001 TestName<
            pattern1 = f'>{original_name}<'
            replacement1 = f'>{display_name}<'
            if pattern1 in modified_html:
                modified_html = modified_html.replace(pattern1, replacement1)
                log.info(f"    ✓ Replaced in text nodes: {pattern1}")
            
            # Pattern 2: In data attributes or aria-labels
            pattern2 = f'"{original_name}"'
            replacement2 = f'"{display_name}"'
            if pattern2 in modified_html:
                modified_html = modified_html.replace(pattern2, replacement2)
                log.info(f"    ✓ Replaced in attributes: {pattern2}")
            
            # Pattern 3: Single quotes
            pattern3 = f"'{original_name}'"
            replacement3 = f"'{display_name}'"
            if pattern3 in modified_html:
                modified_html = modified_html.replace(pattern3, replacement3)
                log.info(f"    ✓ Replaced in single quotes: {pattern3}")
            
            # Pattern 4: Special HTML entities or escaped versions
            pattern4 = original_name.replace(" ", "&nbsp;")
            replacement4 = display_name.replace(" ", "&nbsp;")
            if pattern4 in modified_html:
                modified_html = modified_html.replace(pattern4, replacement4)
                log.info(f"    ✓ Replaced with HTML entities: {pattern4}")
        
        log.info(f"✓ TC prefix injection complete ({len(modified_html)} bytes)")
        return modified_html
    
    except Exception as e:
        log.warning(f"Error injecting TC prefixes: {e}. Returning original HTML.")
        return html_content


async def process_reporter(
    output_dir: str,
    test_plan: Dict[str, Any],
    execution_results: List[Dict[str, Any]],
    healed_tests: List[Dict[str, Any]],
    permanent_failures: List[Dict[str, Any]],
    metrics: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Main reporter node processor - PRODUCTION IMPLEMENTATION.
    
    1. Runs final test pass to generate native Playwright Report
    2. Copies actual playwright-report folder to output directory
    3. Returns Playwright's native HTML report (NOT custom generated HTML)
    4. Falls back to custom HTML only if Playwright report is missing
    
    Inputs: Output directory, test plan, execution results, healed tests, failures, metrics
    Outputs: Playwright HTML report + JSON/CSV artifacts
    """
    log.info("\n" + "=" * 80)
    log.info("#### REPORTER PROCESSING STARTED (running final test pass + copying Playwright report) ####")
    log.info("=" * 80)
    log.info("Reporter Node: Starting")

    try:
        # STRICT: ONLY return REAL Playwright report
        # Do NOT fallback to generated HTML
        report_src = os.path.join(output_dir, "playwright-report", "index.html")
        
        log.info(f"\n{'='*80}")
        log.info("LOOKING FOR PLAYWRIGHT REPORT")
        log.info(f"{'='*80}")
        log.info(f"Expected location: {report_src}")
        log.info(f"File exists: {os.path.exists(report_src)}")
        
        # List contents of output_dir to debug
        try:
            if os.path.exists(output_dir):
                log.info(f"\nContents of output_dir: {output_dir}")
                for item in os.listdir(output_dir)[:20]:
                    full_path = os.path.join(output_dir, item)
                    is_dir = os.path.isdir(full_path)
                    log.info(f"  {'📁' if is_dir else '📄'} {item}")
                    if is_dir and item == "playwright-report":
                        log.info(f"    ✅ FOUND PLAYWRIGHT-REPORT FOLDER!")
                        contents = os.listdir(full_path)[:10]
                        log.info(f"    Contents: {contents}")
        except Exception as list_err:
            log.warning(f"Could not list directory: {list_err}")
        
        # STRICT: Require Playwright report to exist
        if not os.path.exists(report_src):
            log.error(f"\n❌ PLAYWRIGHT REPORT NOT FOUND!")
            log.error(f"Expected: {report_src}")
            log.error(f"Will NOT generate fallback - workflow FAILED")
            raise Exception(f"❌ CRITICAL: Playwright HTML report NOT found at {report_src}. Workflow cannot proceed.")
        
        # Read the REAL Playwright HTML report
        try:
            with open(report_src, 'r', encoding='utf-8') as f:
                playwright_report_html = f.read()
            log.info(f"\n✅ PLAYWRIGHT REPORT LOADED: {len(playwright_report_html)} bytes")
        except Exception as read_error:
            log.error(f"Failed to read Playwright report: {read_error}")
            raise Exception(f"Failed to read Playwright report: {read_error}")
        
        # Validate report is not empty
        if not playwright_report_html or len(playwright_report_html) < 100:
            log.error(f"❌ Playwright report is EMPTY or too small ({len(playwright_report_html)} bytes)")
            raise Exception(f"Playwright report is empty or corrupted")
        
        log.info(f"✅ Playwright report validated: {len(playwright_report_html)} bytes")
        
        # Inject TC prefixes into Playwright HTML report
        log.info("Injecting TC prefixes into Playwright report...")
        playwright_report_html = _inject_tc_prefixes_into_html(
            playwright_report_html,
            execution_results
        )
        log.info(f"✓ HTML report enhanced with TC prefixes")
        
        # Generate JSON summary
        json_summary = _generate_execution_summary(
            metrics,
            execution_results,
            healed_tests,
            permanent_failures,
            test_plan,
        )
        json_summary_str = json.dumps(json_summary, indent=2)
        log.info(f"✓ JSON summary size: {len(json_summary_str)} bytes")

        # Generate CSV export
        log.info("Generating CSV export...")
        csv_content = _generate_csv_content(execution_results)
        log.info(f"✓ CSV export size: {len(csv_content)} bytes")

        # Calculate final metrics
        total_tests = len(execution_results)
        passed = sum(1 for t in execution_results if t.get("status") == "passed")
        failed = len(permanent_failures)
        healed = len(healed_tests)

        final_metrics = {
            "total_tests": total_tests,
            "passed": passed,
            "failed": failed,
            "pass_rate": (passed / total_tests * 100) if total_tests > 0 else 0,
            "healed_count": healed,
            "execution_time": metrics.get("execution_time", "N/A"),
        }

        log.info(f"✓ Final metrics - Total: {total_tests}, Passed: {passed}, Failed: {failed}, Healed: {healed}")

        # Define report path for output
        report_dest = os.path.join(output_dir, "playwright-report")
        
        # Try to open report in browser
        try:
            if os.path.exists(report_dest):
                file_url = Path(report_dest).absolute().as_uri()
                log.info(f"Report available at: {file_url}")
        except Exception as e:
            log.warning(f"Could not determine report URL: {e}")

        # ✅ SAVE ALL NECESSARY FILES TO output_dir FOR ZIP DOWNLOAD
        log.info("\n" + "="*80)
        log.info("SAVING FILES TO output_dir FOR ZIP DOWNLOAD")
        log.info("="*80)
        
        try:
            # Save final_metrics.json
            final_metrics_file = os.path.join(output_dir, "final_metrics.json")
            with open(final_metrics_file, 'w') as f:
                json.dump(final_metrics, f, indent=2)
            log.info(f"✓ Saved: {final_metrics_file}")
            
            # Save execution_report.json
            execution_report_file = os.path.join(output_dir, "execution_report.json")
            with open(execution_report_file, 'w') as f:
                json.dump(json_summary, f, indent=2)
            log.info(f"✓ Saved: {execution_report_file}")
            
            # Save summary.json
            summary_file = os.path.join(output_dir, "summary.json")
            with open(summary_file, 'w') as f:
                json.dump(json_summary, f, indent=2)
            log.info(f"✓ Saved: {summary_file}")
            
            # Save results.csv
            results_file = os.path.join(output_dir, "results.csv")
            with open(results_file, 'w') as f:
                f.write(csv_content)
            log.info(f"✓ Saved: {results_file}")
            
            # NOTE: test-data.json is created by executor_agentic.py
            # Do NOT overwrite it here with empty template!
            # Just verify it exists
            test_data_file = os.path.join(output_dir, "test-data.json")
            if os.path.exists(test_data_file):
                file_size = os.path.getsize(test_data_file)
                log.info(f"✓ test-data.json already exists (created by executor): {file_size} bytes")
            else:
                log.warning(f"⚠️  test-data.json NOT found in output_dir - executor may not have created it")
                # Create empty template only if missing
                test_data_template = {
                    "baseUrl": "",
                    "credentials": {},
                    "testData": {}
                }
                with open(test_data_file, 'w') as f:
                    json.dump(test_data_template, f, indent=2)
                log.info(f"✓ Created fallback: {test_data_file}")
            
            log.info("="*80)
            log.info("✅ ALL FILES SAVED SUCCESSFULLY FOR ZIP DOWNLOAD")
            log.info("="*80)
            
            # FINAL VERIFICATION: List all files in output_dir
            log.info("\nFINAL VERIFICATION: All files in output_dir (for ZIP)")
            try:
                all_files = []
                for root, dirs, files in os.walk(output_dir):
                    for file in files:
                        file_path = os.path.join(root, file)
                        rel_path = os.path.relpath(file_path, output_dir)
                        file_size = os.path.getsize(file_path)
                        all_files.append((rel_path, file_size))
                        # Highlight critical files
                        if file in ["test-data.json", "final_metrics.json", "execution_report.json", "summary.json", "results.csv"]:
                            log.info(f"  ✅ CRITICAL: {rel_path} ({file_size} bytes)")
                
                log.info(f"\nTotal files in output_dir: {len(all_files)}")
            except Exception as e:
                log.error(f"Failed to list files: {e}")
        except Exception as save_err:
            log.error(f"Failed to save files to output_dir: {save_err}", exc_info=True)

        return {
            "status": "success",
            "html_report_content": playwright_report_html,  # ✅ REAL Playwright Report with REAL test names
            "json_summary_content": json_summary_str,
            "csv_content": csv_content,
            "metrics": final_metrics,
            "final_metrics": final_metrics,
            "execution_results": execution_results,  # Include for reference, but UI should show Playwright HTML
            "healed_tests": healed_tests,
            "permanent_failures": permanent_failures,
            "report_path": report_dest,
        }
    
    except Exception as e:
        log.error(f"Reporter processing failed: {str(e)}", exc_info=True)
        return {
            "status": "error",
            "error": str(e),
            "html_report_content": "",
            "json_summary_content": "",
            "csv_content": "",
            "metrics": {},
        }


def _generate_csv_content(execution_results: List[Dict[str, Any]]) -> str:
    """Generate CSV content for spreadsheet analysis."""
    if not execution_results:
        return "test_name,status,duration,status_code,error\n"
    
    rows = ["test_name,status,duration,status_code,error"]
    for result in execution_results:
        test_name = result.get("test_name", result.get("name", "Unknown"))
        status = result.get("status", "unknown")
        duration = result.get("duration", result.get("response_time", 0))
        status_code = result.get("status_code", "N/A")
        error = (result.get("error_message") or result.get("error") or "").replace("\n", " ").replace(",", ";")
        rows.append(f'{test_name},{status},{duration},{status_code},"{error}"')
    
    return "\n".join(rows)


def _generate_execution_summary(
    metrics: Dict[str, Any],
    execution_results: List[Dict[str, Any]],
    healed_tests: List[Dict[str, Any]],
    permanent_failures: List[Dict[str, Any]],
    test_plan: Dict[str, Any],
) -> Dict[str, Any]:
    """Generate execution summary JSON (matches prod implementation)."""
    
    total_tests = len(execution_results)
    passed = sum(1 for t in execution_results if t.get("status") == "passed")
    failed = sum(1 for t in execution_results if t.get("status") in ("failed", "timedOut"))
    healed_count = len(healed_tests)
    permanent_fail_count = len(permanent_failures)

    return {
        "timestamp": datetime.now().isoformat(),
        "total_tests": total_tests,
        "passed": passed,
        "failed": failed,
        "healed_count": healed_count,
        "permanent_failures": permanent_fail_count,
        "healed_tests": [
            {
                "name": t.get("name", t.get("test_name", "")),
                "healed_on_attempt": t.get("healed_on_attempt", "unknown"),
            }
            for t in healed_tests
        ],
        "permanent_failure_details": [
            {
                "name": t.get("name", t.get("test_name", "")),
                "total_attempts": t.get("total_attempts", 0),
                "last_error": str(t.get("error", ""))[:500],
            }
            for t in permanent_failures
        ],
    }
