import os
import sys
from typing import Dict, Optional

from logger import putlog
from services.test_executor.executor_factory import create_executor

log = putlog("Agent4TestExecutor")
SCRIPT_CONFIG = {
    "qafFolderPath": "GenAI_QAF_MavenProject",
    "appiumJavaFolderPath": "GenAI_AppiumJava",
    "javaSeleniumFolderPath": "GenAI_JavaSelenium_Project",
    "cypressPath": "Cypress",
    "playwrightPath": "Playwright",
}


def validate_enriched_test_cases(enriched_test_cases: list) -> Dict:
    if not isinstance(enriched_test_cases, list):
        return {
            "valid": False,
            "error": "enriched_test_cases must be a list",
            "warnings": [],
        }
    if len(enriched_test_cases) == 0:
        return {"valid": False, "error": "enriched_test_cases is empty", "warnings": []}
    warnings = []
    valid_count = 0
    for idx, test_case in enumerate(enriched_test_cases):
        if not isinstance(test_case, dict):
            warnings.append(f"Test case {idx} is not a dictionary, skipping")
            continue
        name = test_case.get("name", "").strip()
        steps = test_case.get("steps", [])
        enriched_steps = test_case.get("enriched_steps", [])
        if not name:
            warnings.append(f"Test case {idx} missing name field")
        if not steps or not isinstance(steps, list) or len(steps) == 0:
            warnings.append(f"Test case {idx} ({name}) missing or empty steps array")
            continue
        invalid_steps = [
            i for (i, s) in enumerate(steps) if not isinstance(s, str) or not s.strip()
        ]
        if invalid_steps:
            warnings.append(
                f"Test case {idx} ({name}) has {len(invalid_steps)} invalid steps (non-string or empty)"
            )
        if enriched_steps:
            if not isinstance(enriched_steps, list):
                warnings.append(
                    f"Test case {idx} ({name}) has enriched_steps that is not a list"
                )
            else:
                for step_idx, enriched_step in enumerate(enriched_steps):
                    if not isinstance(enriched_step, dict):
                        warnings.append(
                            f"Test case {idx} ({name}), enriched_step {step_idx} is not a dictionary"
                        )
                    else:
                        if "step" not in enriched_step:
                            warnings.append(
                                f"Test case {idx} ({name}), enriched_step {step_idx} missing 'step' field"
                            )
                        if "locators" not in enriched_step:
                            warnings.append(
                                f"Test case {idx} ({name}), enriched_step {step_idx} missing 'locators' field"
                            )
        valid_count += 1
    if valid_count == 0:
        return {
            "valid": False,
            "error": "No valid test cases found after validation",
            "warnings": warnings,
        }
    return {
        "valid": True,
        "error": None,
        "warnings": warnings,
        "valid_count": valid_count,
    }


async def process_agent4(
    agent3_output: Dict,
    framework: str,
    email: str,
    file_name: str,
    document_buffer: bytes,
    framework_structure_zip: Optional[bytes] = None,
    auth_username: Optional[str] = None,
    auth_password: Optional[str] = None,
    skip_generation: bool = False,
    existing_test_folder: Optional[str] = None,
) -> Dict:
    print(f"   Framework: {framework}")
    if skip_generation and existing_test_folder:
        print("   Re-running tests on healed files (skipping regeneration)...")
    else:
        print("   Generating test scripts...")
    sys.stdout.flush()
    log.info(f"Agent 4: Test Executor started for framework: {framework}")
    try:
        enriched_test_cases = agent3_output.get("enriched_test_cases", [])
        application_url = agent3_output.get("application_url", "")
        print(f"   Enriched test cases: {len(enriched_test_cases)}")
        sys.stdout.flush()
        validation_result = validate_enriched_test_cases(enriched_test_cases)
        if not validation_result["valid"]:
            error_msg = (
                f"Invalid enriched test cases structure: {validation_result['error']}"
            )
            print(f"   ERROR: {error_msg}")
            sys.stdout.flush()
            log.error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "test_folder": "",
                "failed_tests": [
                    {
                        "name": "Test Case Validation",
                        "status": "error",
                        "error": {"message": error_msg, "stack": ""},
                        "file": "",
                    }
                ],
                "needs_healing": True,
                "summary": {
                    "total": 0,
                    "passed": 0,
                    "failed": 0,
                    "skipped": 0,
                    "tests": [],
                },
                "stats": {},
                "tests": [],
            }
        if not enriched_test_cases:
            error_msg = "No enriched test cases available for execution"
            print(f"   ERROR: {error_msg}")
            sys.stdout.flush()
            log.error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "test_folder": "",
                "failed_tests": [
                    {
                        "name": "Test Case Preparation",
                        "status": "error",
                        "error": {"message": error_msg, "stack": ""},
                        "file": "",
                    }
                ],
                "needs_healing": True,
                "summary": {
                    "total": 0,
                    "passed": 0,
                    "failed": 0,
                    "skipped": 0,
                    "tests": [],
                },
                "stats": {},
                "tests": [],
            }
        if validation_result.get("warnings"):
            for warning in validation_result["warnings"]:
                log.warning(warning)
                print(f"   WARNING: {warning}", flush=True)
        framework_lower = framework.lower()
        if (
            skip_generation
            and existing_test_folder
            and os.path.exists(existing_test_folder)
        ):
            log.info(
                f"Skipping file generation - using healed files from: {existing_test_folder}"
            )
            print(f"   Using healed test folder: {existing_test_folder}", flush=True)
            destination_folder = existing_test_folder
        else:
            from services.mcp.mcp_framework_server import get_mcp_framework_server

            print(f"   Calling MCP Framework Server for {framework_lower}...")
            sys.stdout.flush()
            mcp_server = get_mcp_framework_server()
            application_url = agent3_output.get("application_url", "")
            locator_map = agent3_output.get("locator_map", {})
            bdd_mode = agent3_output.get("bdd_mode", False)
            result = await mcp_server.generate_files(
                framework=framework_lower,
                document_buffer=document_buffer,
                file_name=file_name,
                email=email,
                application_url=application_url,
                enriched_test_cases=enriched_test_cases,
                locator_map=locator_map,
                framework_structure_zip=framework_structure_zip,
                bdd_mode=bdd_mode,
                auth_username=auth_username,
                auth_password=auth_password,
            )
            log.info("MCP server generation call returned")
            if not result or not result.get("success"):
                error_msg = (
                    result.get("error", "Failed to generate test files via MCP server")
                    if result
                    else "Failed to generate test files via MCP server"
                )
                print(f"   ERROR: {error_msg}")
                sys.stdout.flush()
                log.error(error_msg)
                return {
                    "success": False,
                    "error": error_msg,
                    "test_folder": "",
                    "failed_tests": [
                        {
                            "name": "File Generation",
                            "status": "error",
                            "error": {"message": error_msg, "stack": ""},
                            "file": "",
                        }
                    ],
                    "needs_healing": True,
                    "summary": {
                        "total": 0,
                        "passed": 0,
                        "failed": 0,
                        "skipped": 0,
                        "tests": [],
                    },
                    "stats": {},
                    "tests": [],
                }
            log.info("MCP generation successful, checking destination folder")
            destination_folder = result.get("destination_folder")
            if not destination_folder:
                error_msg = "MCP server did not return destination folder"
                print(f"   ERROR: {error_msg}")
                sys.stdout.flush()
                log.error(error_msg)
                return {
                    "success": False,
                    "error": error_msg,
                    "test_folder": "",
                    "failed_tests": [
                        {
                            "name": "File Generation",
                            "status": "error",
                            "error": {"message": error_msg, "stack": ""},
                            "file": "",
                        }
                    ],
                    "needs_healing": True,
                    "summary": {
                        "total": 0,
                        "passed": 0,
                        "failed": 0,
                        "skipped": 0,
                        "tests": [],
                    },
                    "stats": {},
                    "tests": [],
                }
        print(f"   Generated folder: {destination_folder}")
        sys.stdout.flush()
        print("   Test files generated successfully")
        sys.stdout.flush()
        print("   Creating test executor...")
        sys.stdout.flush()
        log.info(f"Creating test executor for framework: {framework}")
        executor = create_executor(framework, destination_folder)
        log.info(f"Executor created: {executor}")
        if not executor:
            error_msg = f"Test executor not available for framework: {framework}"
            print(f"   WARNING: {error_msg}. Skipping execution.")
            sys.stdout.flush()
            log.warning(f"Executor not available for {framework}. Skipping execution.")
            return {
                "success": False,
                "error": error_msg,
                "test_files_generated": True,
                "test_folder": destination_folder,
                "failed_tests": [
                    {
                        "name": "Executor Creation",
                        "status": "error",
                        "error": {"message": error_msg, "stack": ""},
                        "file": destination_folder,
                    }
                ],
                "needs_healing": True,
                "summary": {
                    "total": 0,
                    "passed": 0,
                    "failed": 0,
                    "skipped": 0,
                    "tests": [],
                },
                "stats": {},
                "tests": [],
            }
        print("   Executing tests...")
        sys.stdout.flush()
        log.info("Starting test execution...")
        execution_result = await executor.execute_tests()
        log.info("Test execution completed")
        failed_tests = []
        execution_failed_without_results = False
        summary = execution_result.get("summary", {})
        stats = summary.get("stats", {})
        failed_count = (
            stats.get("unexpected", 0)
            or stats.get("failed", 0)
            or summary.get("failed", 0)
        )
        passed_count = stats.get("expected", 0) or summary.get("passed", 0)
        total_tests = summary.get("total", 0) or stats.get("expected", 0) + stats.get(
            "unexpected", 0
        ) + stats.get("skipped", 0)
        log.info(
            f"Test execution summary: passed={passed_count}, failed={failed_count}, total={total_tests}"
        )
        failed_tests = summary.get("failed_tests", [])
        if not failed_tests:
            tests = summary.get("tests", [])
            log.info(f"Summary has {len(tests)} tests, extracting failed ones")
            failed_statuses = [
                "failed",
                "error",
                "unexpected",
                "timedOut",
                "interrupted",
            ]
            failed_tests = [t for t in tests if t.get("status") in failed_statuses]
            log.info(f"Extracted {len(failed_tests)} failed tests from tests array")
        else:
            log.info(
                f"Using {len(failed_tests)} failed tests from summary.failed_tests"
            )
        if failed_count > 0 and len(failed_tests) == 0:
            log.error(
                f"ERROR: Mismatch detected! Stats show {failed_count} failures but failed_tests is empty"
            )
            log.error(
                f"Test structure: {(summary.get('tests', [])[:2] if summary.get('tests') else 'No tests array')}"
            )
            tests_array = summary.get("tests", [])
            if tests_array:
                for test in tests_array[:failed_count]:
                    test["status"] = "failed"
                    failed_tests.append(test)
                log.warning(
                    f"Created {len(failed_tests)} synthetic failed test entries from tests array"
                )
        if not execution_result.get("success", False):
            if total_tests == 0 and len(failed_tests) == 0:
                execution_failed_without_results = True
                print(
                    "   WARNING: Test execution failed without running any tests. This indicates structural or compilation errors."
                )
                error_msg = execution_result.get(
                    "error", "Test execution failed - tests did not run"
                )
                failed_tests = [
                    {
                        "name": "Test Execution",
                        "status": "error",
                        "error": {
                            "message": error_msg,
                            "stack": execution_result.get("stderr", ""),
                        },
                        "file": destination_folder,
                    }
                ]
            else:
                print(
                    f"   WARNING: Test execution completed with {len(failed_tests)} failed tests"
                )
            sys.stdout.flush()
        elif len(failed_tests) > 0 or failed_count > 0:
            print(
                f"   WARNING: Test execution completed with {len(failed_tests) or failed_count} failed tests"
            )
            sys.stdout.flush()
        else:
            print("   All tests passed!")
            sys.stdout.flush()
        overall_success = (
            execution_result.get("success", False)
            and len(failed_tests) == 0
            and (failed_count == 0)
        )
        output = {
            "success": overall_success,
            "execution_result": execution_result,
            "test_folder": destination_folder,
            "failed_tests": failed_tests,
            "summary": execution_result.get("summary", {}),
            "stats": execution_result.get("summary", {}).get("stats", {}),
            "tests": execution_result.get("summary", {}).get("tests", []),
            "needs_healing": len(failed_tests) > 0
            or failed_count > 0
            or execution_failed_without_results,
            "execution_failed_without_results": execution_failed_without_results,
        }
        print(
            f"   Agent 4 completed: Success={output['success']}, Failed={len(failed_tests)}"
        )
        sys.stdout.flush()
        log.info(
            f"Agent 4 completed. Execution success: {output['success']}, Failed tests: {len(failed_tests)}"
        )
        return output
    except Exception as e:
        error_msg = str(e)
        print(f"   ERROR: Agent 4 error: {error_msg}")
        sys.stdout.flush()
        log.error(f"Error in Agent 4: {e}", exc_info=True)
        test_folder = ""
        try:
            if "result" in locals() and result:
                test_folder = result.get("destination_folder", "")
        except:
            pass
        return {
            "success": False,
            "error": error_msg,
            "test_folder": test_folder,
            "failed_tests": [
                {
                    "name": "Agent 4 Execution",
                    "status": "error",
                    "error": {"message": error_msg, "stack": ""},
                    "file": test_folder,
                }
            ],
            "needs_healing": True,
            "summary": {
                "total": 0,
                "passed": 0,
                "failed": 0,
                "skipped": 0,
                "tests": [],
            },
            "stats": {},
            "tests": [],
        }
