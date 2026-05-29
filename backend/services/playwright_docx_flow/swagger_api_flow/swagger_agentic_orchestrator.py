"""
LangGraph Orchestrator for Swagger API Agentic Workflow.

Coordinates the workflow: Parser -> Planner -> Generator -> Executor -> Healer -> Reporter
"""

print("[ORCHEST-IMPORT] Starting to import orchestrator module...")

import logging
from typing import Any, Callable, Dict, Optional

print("[ORCHEST-IMPORT] Imported logging, typing...")

from langgraph.graph import END, StateGraph

print("[ORCHEST-IMPORT] Imported langgraph...")

from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_state import (
    SwaggerAgenticState,
    SwaggerWorkflowState,
)

print("[ORCHEST-IMPORT] Imported state classes...")

from services.playwright_docx_flow.swagger_api_flow.agents.parser_swagger import parse_swagger

print("[ORCHEST-IMPORT] Imported parser...")

from services.playwright_docx_flow.swagger_api_flow.agents.planner_agentic import (
    process_planner,
)

print("[ORCHEST-IMPORT] Imported planner...")

from services.playwright_docx_flow.swagger_api_flow.agents.generator_agentic import (
    process_generator,
)

print("[ORCHEST-IMPORT] Imported generator...")

from services.playwright_docx_flow.swagger_api_flow.agents.executor_agentic import (
    process_executor,
)

print("[ORCHEST-IMPORT] Imported executor...")

from services.playwright_docx_flow.swagger_api_flow.agents.healer_agentic import (
    process_healer,
)

print("[ORCHEST-IMPORT] Imported healer...")

from services.playwright_docx_flow.swagger_api_flow.agents.reporter_agentic import (
    process_reporter,
)

print("[ORCHEST-IMPORT] Imported reporter - all imports complete!")

log = logging.getLogger("SwaggerAgenticOrchestrator")

# Status callback for UI updates
_status_callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None

NODE_TO_UI_AGENT = {
    "parser": "test_planner",      # Parser is part of planner (parsing + planning)
    "planner": "test_planner",
    "generator": "test_generator",
    "executor": "test_executor",
    "healer": "test_healer",
    "reporter": "test_reporter",
}


def set_status_callback(callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]]):
    """Set callback for status updates."""
    global _status_callback
    _status_callback = callback


def _notify(node_name: str, event: str, output: Optional[Dict[str, Any]] = None):
    """Notify UI of agent status."""
    if _status_callback:
        ui_agent = NODE_TO_UI_AGENT.get(node_name, node_name)
        try:
            log.info(f"Notifying UI: agent={ui_agent}, event={event}")
            _status_callback(ui_agent, event, output)
            log.info(f" UI notification sent for {ui_agent} event={event}")
        except Exception as e:
            log.error(f" Status callback error for {ui_agent}/{event}: {e}", exc_info=True)
    else:
        log.warning(f"  No status callback set, cannot notify for {node_name}/{event}")


# ─── AGENT NODES ────────────────────────────────────────────────────────────

async def _call_parser(state: SwaggerAgenticState) -> Dict[str, Any]:
    """Parser node: Extract Swagger operations."""
    log.info("\n" + "=" * 80)
    log.info("#### PARSER AGENT STARTED ####")
    log.info("=" * 80)
    _notify("parser", "start")
    log.info("Parser Node: Starting")
    
    try:
        swagger_uri = state["swagger_uri"]
        
        # CHECK: if swagger_uri is empty, use DOCX-only mode
        if not swagger_uri or swagger_uri.strip() == "":
            log.info("⏭️ No Swagger URI provided - DOCX-ONLY MODE")
            base_url = state.get("base_url", "")
            log.info(f"Using base URL from CLI: {base_url}")
            
            update = {
                "swagger_operations": [],  # Empty - will extract from DOCX only
                "base_url": base_url,
                "status": "parsing_complete",
                "current_agent": "planner",
            }
            
            _notify("parser", "complete", {
                "operations_count": 0,
                "mode": "docx_only",
            })
            log.info("\n" + "=" * 80)
            log.info("#### PARSER SKIPPED - DOCX-ONLY MODE ####")
            log.info("=" * 80 + "\n")
            
            return update
        
        log.info(f"Parsing Swagger from: {swagger_uri}")
        print(f"\n[PARSER] About to call parse_swagger('{swagger_uri}')...")
        
        # NEW: Parser now returns security info too
        try:
            parse_result = parse_swagger(swagger_uri)
            print(f"[PARSER] parse_swagger returned {len(parse_result)} values")
        except Exception as parser_exc:
            print(f"[PARSER] ERROR: parse_swagger raised exception: {parser_exc}")
            log.error(f"Parser exception during parse_swagger(): {parser_exc}", exc_info=True)
            raise
        
        if len(parse_result) == 5:
            swagger_operations, base_url_from_spec, security_schemes, auth_endpoint, global_security = parse_result
            print(f"[PARSER] Unpacked 5 values: {len(swagger_operations)} operations, base_url='{base_url_from_spec}'")
            log.info(f"✓ Parsed with security extraction: {len(security_schemes)} schemes, auth_endpoint={auth_endpoint is not None}")
        else:
            # Fallback for old return format
            swagger_operations, base_url_from_spec = parse_result
            security_schemes = {}
            auth_endpoint = None
            global_security = []
            print(f"[PARSER] WARNING: Old 2-value return format detected")
            log.info(f"Parsed {len(swagger_operations)} operations (old format)")
        
        log.info(f"Parsed {len(swagger_operations)} operations")
        log.info(f"\n PARSER NODE RECEIVED FROM parse_swagger():")
        log.info(f"   base_url_from_spec = '{base_url_from_spec}'")
        log.info(f"   Security schemes: {list(security_schemes.keys())}")
        log.info(f"   Auth endpoint: {auth_endpoint['path'] if auth_endpoint else 'None'}")
        
        # ─── SANITIZE BASE URL (fix doubled URLs) ────────────────────────────
        from services.playwright_docx_flow.swagger_api_flow.utils.url_sanitizer import sanitize_base_url
        base_url_from_spec = sanitize_base_url(base_url_from_spec)
        
        update = {
            "swagger_operations": swagger_operations,
            "base_url_from_spec": base_url_from_spec,
            "base_url": base_url_from_spec,
            "security_schemes": security_schemes,
            "auth_endpoint": auth_endpoint,
            "global_security": global_security,
            "status": "parsing_complete",
            "current_agent": "planner",
        }
        
        print(f"[PARSER] Returning update dict:")
        print(f"[PARSER]   swagger_operations: {len(update.get('swagger_operations', []))} items")
        print(f"[PARSER]   Keys in update: {list(update.keys())}")
        
        _notify("parser", "complete", {
            "operations_count": len(swagger_operations),
            "security_schemes": list(security_schemes.keys()),
            "auth_endpoint": auth_endpoint['path'] if auth_endpoint else None,
        })
        log.info("\n" + "=" * 80)
        log.info("#### PARSER AGENT COMPLETED SUCCESSFULLY ####")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Parser error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### PARSER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "parser",
        }
        _notify("parser", "failed", {"error": str(e)})
        return error_update


async def _call_planner(state: SwaggerAgenticState) -> Dict[str, Any]:
    """Planner node: Create test plan from swagger and document."""
    import asyncio
    
    if state.get("status") == "failed":
        return dict(state)
    
    # DEBUG: Log what we received from parser
    print(f"\n[PLANNER] Received state from parser")
    print(f"[PLANNER] state keys: {list(state.keys())}")
    print(f"[PLANNER] swagger_operations: {len(state.get('swagger_operations', []))} items")
    if state.get('swagger_operations'):
        print(f"[PLANNER] First operation: {state['swagger_operations'][0]}")
    
    log.info("\n\n")
    log.info("#" * 80)
    log.info("#" + " " * 78 + "#")
    log.info("#" + "*" * 24 + "  *** PLANNER ***  " + "*" * 24 + "#")
    log.info("#" + " " * 78 + "#")
    log.info("#" * 80)
    log.info("\n")
    print("\n\n" + "#" * 80)
    print("#" + " " * 78 + "#")
    print("#" + "*" * 24 + "  *** PLANNER ***  " + "*" * 24 + "#")
    print("#" + " " * 78 + "#")
    print("#" * 80 + "\n")
    
    start_time = asyncio.get_event_loop().time()
    
    try:
        swagger_operations = state.get("swagger_operations", [])
        docx_path = state["docx_path"]
        
        log.info(f"Planner processing {len(swagger_operations)} Swagger operations from {docx_path}")
        
        # Set timeout for planner (300 seconds = 5 minutes max)
        try:
            plan_result = await asyncio.wait_for(
                process_planner(swagger_operations, docx_path),
                timeout=300
            )
        except asyncio.TimeoutError:
            log.error("Planner execution timed out after 300 seconds")
            raise Exception("Planner timeout: Taking too long to parse Swagger and extract test cases")
        
        elapsed = asyncio.get_event_loop().time() - start_time
        log.info(f"Planner completed in {elapsed:.2f} seconds")
        
        if plan_result.get("status") == "failed":
            raise Exception(plan_result.get("error", "Planning failed"))
        
        test_plan = plan_result.get("test_plan", {})
        execution_order = plan_result.get("test_execution_order", [])
        
        # ─── DETECT TEST EXECUTION MODE (BASIC_CRUD vs CHAINING_CRUD) ────────
        from services.playwright_docx_flow.swagger_api_flow.utils.detect_test_mode import detect_test_execution_mode
        docx_path = state.get("docx_path", "")
        detected_mode = detect_test_execution_mode(docx_path) if docx_path else "unknown"
        
        # MAP detection names to generator names
        # Detection returns: "basic_crud", "chaining_crud", "unknown"
        # Generator expects: "independent", "chaining", "unknown"
        mode_mapping = {
            "basic_crud": "independent",
            "chaining_crud": "chaining",
            "unknown": "unknown"
        }
        test_execution_mode = mode_mapping.get(detected_mode, "independent")
        
        log.info(f"\n{'='*80}")
        log.info(f"TEST EXECUTION MODE DETECTED: {detected_mode.upper()}")
        log.info(f"TEST EXECUTION MODE MAPPED: {test_execution_mode.upper()}")
        log.info(f"{'='*80}\n")
        
        # Preserve base_url_from_spec for generator
        base_url_from_spec = state.get("base_url_from_spec", "")
        
        update = {
            "test_plan": test_plan,
            "test_execution_order": execution_order,
            "document_test_cases": plan_result.get("document_test_cases", []),
            "base_url_from_spec": base_url_from_spec,  # CRITICAL: Pass to generator
            "test_execution_mode": test_execution_mode,  # NEW: Mode for generator
            "status": "planning_complete",
            "current_agent": "generator",
        }
        
        _notify("planner", "complete", {
            "total_tests": test_plan.get("total_tests", 0),
            "execution_order": execution_order,  # All tests, not just sample
        })
        log.info("\n" + "=" * 80)
        log.info("#### PLANNER AGENT COMPLETED SUCCESSFULLY ####")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Planner error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### PLANNER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "planner",
        }
        _notify("planner", "failed", {"error": str(e)})
        return error_update


async def _call_generator(state: SwaggerAgenticState) -> Dict[str, Any]:
    """Generator node: Generate Playwright test code."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n\n")
    log.info("#" * 80)
    log.info("#" + " " * 78 + "#")
    log.info("#" + "*" * 22 + "  *** GENERATOR ***  " + "*" * 22 + "#")
    log.info("#" + " " * 78 + "#")
    log.info("#" * 80)
    log.info("\n")
    print("\n\n" + "#" * 80)
    print("#" + " " * 78 + "#")
    print("#" + "*" * 22 + "  *** GENERATOR ***  " + "*" * 22 + "#")
    print("#" + " " * 78 + "#")
    print("#" * 80 + "\n")
    _notify("generator", "start")
    log.info("Generator Node: Starting")
    
    try:
        test_plan = state.get("test_plan", {})
        output_dir = state["output_dir"]
        base_url = state.get("base_url", "")
        base_url_from_spec = state.get("base_url_from_spec", "")
        
        # CRITICAL FIX: PREFER base_url_from_spec (authoritative from Swagger spec with basePath)
        # The spec's base_url includes basePath (e.g., /v2), which is essential for correct API calls
        log.info(f"\n GENERATOR NODE - Checking base_url sources:")
        log.info(f"   state['base_url'] = '{base_url}' (empty: {not base_url})")
        log.info(f"   state['base_url_from_spec'] = '{base_url_from_spec}' (empty: {not base_url_from_spec})")
        
        if base_url_from_spec:
            # ALWAYS prefer spec-derived URL because it includes basePath (e.g., /v2)
            original_base_url = base_url
            base_url = base_url_from_spec
            log.info(f" PREFERRED: Using base_url from Swagger spec (includes basePath): '{base_url}'")
            log.info(f"  (Spec provides complete URL with version path, overriding user-provided: '{original_base_url}')")
        elif not base_url:
            log.warning(f"️ Both base_url sources are EMPTY!")
        else:
            log.info(f" Using base_url from state (spec not available): '{base_url}'")
        
        test_execution_order = state.get("test_execution_order", [])
        test_execution_mode = state.get("test_execution_mode", "unknown")
        
        # CRITICAL: Log base_url to ensure it was passed correctly
        log.info(f"\n FINAL base_url for generator:")
        log.info(f"   base_url = '{base_url}'")
        log.info(f"   Type: {type(base_url).__name__}")
        log.info(f"   Length: {len(base_url)} chars")
        log.info(f"   Empty: {not base_url}")
        log.info(f"   repr: {repr(base_url)}")
        
        if not base_url:
            log.error(f" CRITICAL: Generator will call process_generator() with EMPTY base_url! Tests will use hardcoded localhost!")
        
        log.info(f"\n GENERATOR EXECUTION MODE: {test_execution_mode}")
        log.info(f"   INDEPENDENT: Generate test data via LLM (no test-data.json)")
        log.info(f"   CHAINING: Load from test-data.json (for data dependencies)")
        
        log.info(f"\n CALLING process_generator() with base_url = '{base_url}', mode = '{test_execution_mode}'")
        gen_result = await process_generator(
            test_plan,
            test_execution_order,
            output_dir,
            base_url,
            test_execution_mode,
        )
        
        if gen_result.get("status") == "failed":
            raise Exception(gen_result.get("error", "Generation failed"))
        
        # CRITICAL: Preserve base_url_from_spec for executor and healer
        update = {
            "generated_test_file": gen_result.get("generated_test_file", ""),
            "generated_tests_code": gen_result.get("generated_tests_code", ""),  # Store in state for healer
            "generated_test_data": gen_result.get("generated_test_data", {}),  # Store test-data.json for executor
            "playwright_config_path": gen_result.get("playwright_config_path", ""),
            "package_json_path": gen_result.get("package_json_path", ""),
            "base_url_from_spec": base_url_from_spec,  # CRITICAL: Pass to executor & healer
            "status": "generation_complete",
            "current_agent": "executor",
        }
        
        _notify("generator", "complete", {
            "test_file": gen_result.get("generated_test_file", ""),
            "test_count": gen_result.get("test_count", 0),
        })
        log.info("\n" + "=" * 80)
        log.info("#### GENERATOR AGENT COMPLETED SUCCESSFULLY ####")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Generator error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### GENERATOR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "generator",
        }
        _notify("generator", "failed", {"error": str(e)})
        return error_update


async def _call_executor(state: SwaggerAgenticState) -> Dict[str, Any]:
    """Executor node: Run the generated tests."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n\n")
    log.info("#" * 80)
    log.info("#" + " " * 78 + "#")
    log.info("#" + "*" * 22 + "  *** EXECUTOR ***  " + "*" * 22 + "#")
    log.info("#" + " " * 78 + "#")
    log.info("#" * 80)
    log.info("\n")
    print("\n\n" + "#" * 80)
    print("#" + " " * 78 + "#")
    print("#" + "*" * 22 + "  *** EXECUTOR ***  " + "*" * 22 + "#")
    print("#" + " " * 78 + "#")
    print("#" * 80 + "\n")
    _notify("executor", "start")
    log.info("Executor Node: Starting")
    
    # CRITICAL LOGGING: Trace base_url_from_spec at entry
    log.info(f" EXECUTOR ENTRY - State sources:")
    log.info(f"   state['base_url'] = '{state.get('base_url', '')}' (present: {bool(state.get('base_url'))})")
    log.info(f"   state['base_url_from_spec'] = '{state.get('base_url_from_spec', '')}' (present: {bool(state.get('base_url_from_spec'))})")
    
    try:
        output_dir = state["output_dir"]
        artifacts_path = state.get("artifacts_path", "")  # NEW: Use artifacts folder
        test_plan = state.get("test_plan", {})
        base_url = state.get("base_url", "")
        base_url_from_spec = state.get("base_url_from_spec", "")  # CRITICAL: Get from state
        swagger_uri = state.get("swagger_uri", "")
        
        # CRITICAL FIX: PREFER base_url_from_spec (authoritative from Swagger) over generated base_url
        if base_url_from_spec:
            base_url = base_url_from_spec
            log.info(f" Executor: Using base_url from Swagger spec: {base_url}")
        elif not base_url:
            log.error(f" CRITICAL: Executor has NO base_url! Tests will fail!")
        
        generated_tests_code = state.get("generated_tests_code", "")  # In-memory test code
        generated_test_data = state.get("generated_test_data", {})  # Test-data.json for executor
        
        # CRITICAL: Log base_url to ensure it was passed correctly
        log.info(f" EXECUTOR: Using base_url = '{base_url}' (empty: {not base_url})")
        
        exec_result = await process_executor(output_dir, test_plan, base_url, swagger_uri, generated_tests_code, generated_test_data, artifacts_path)
        
        if exec_result.get("status") == "failed":
            raise Exception(exec_result.get("error", "Execution failed"))
        
        execution_results = exec_result.get("execution_results", [])
        
        # SANITIZE test names to remove mojibake UTF-8 artifacts before sending to UI
        def _sanitize_name(name: str) -> str:
            """Clean up mojibake characters and smart quotes in test names."""
            if not name:
                return name
            # Handle UTF-8 double-encoding artifacts
            replacements = {
                # Mojibake patterns
                u'\u00e2\u0080\u0093': '–',
                u'\u00e2\u0080\u0094': '–',
                u'\u00e2\u0080\x9c': '"',
                u'\u00e2\u0080\x9d': '"',
                u'\u00e2\u0080\x98': "'",
                u'\u00e2\u0080\x99': "'",
                'â€"': '–',
                'â€–': '–',
                'â€™': "'",
                'â€œ': '"',
                # Smart quotes and dashes (valid UTF-8)
                u'\u201c': '"',  # Left double quote
                u'\u201d': '"',  # Right double quote
                u'\u2018': "'",  # Left single quote
                u'\u2019': "'",  # Right single quote
                u'\u2013': '–',  # En dash
                u'\u2014': '–',  # Em dash
                '"': '',         # Remove curly double quotes
                '"': '',         # Remove curly double quotes
            }
            for mojibake, replacement in replacements.items():
                name = name.replace(mojibake, replacement)
            return name.strip()
        
        # Clean up test names in execution results
        for result in execution_results:
            if 'test_name' in result:
                result['test_name'] = _sanitize_name(result['test_name'])
            if 'name' in result:
                result['name'] = _sanitize_name(result['name'])
        
        failed_tests = exec_result.get("failed_tests", [])
        
        # Preserve base_url_from_spec for healer
        base_url_from_spec = state.get("base_url_from_spec", "")
        
        update = {
            "execution_results": execution_results,
            "failed_tests": failed_tests,
            "execution_report_path": exec_result.get("execution_report_path", ""),
            "output_dir": exec_result.get("output_dir", output_dir),  # CRITICAL: Pass to reporter for ZIP
            "base_url_from_spec": base_url_from_spec,  # CRITICAL: Pass to healer
            "status": "execution_complete",
            "current_agent": "healer" if failed_tests else "reporter",
        }
        
        _notify("executor", "complete", {
            "total_tests": exec_result.get("total_tests", 0),
            "passed": exec_result.get("passed_count", 0),
            "failed": exec_result.get("failed_count", 0),
            "success_rate": exec_result.get("success_rate", 0),
            "execution_results": execution_results,  # Send individual test results
        })
        
        # Log pass/fail counts
        total = exec_result.get("total_tests", 0)
        passed = exec_result.get("passed_count", 0)
        failed = exec_result.get("failed_count", 0)
        log.info("\n" + "#" * 80)
        log.info(f"# EXECUTOR RESULTS: PASSED: {passed}/{total} | FAILED: {failed}/{total} | Success Rate: {exec_result.get('success_rate', 0):.1f}%")
        log.info("#" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Executor error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### EXECUTOR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "executor",
        }
        _notify("executor", "failed", {"error": str(e)})
        return error_update


async def _call_healer(state: SwaggerAgenticState) -> Dict[str, Any]:
    """Healer node: Fix failing tests with LLM."""
    # Skip healer if no failed tests
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n\n")
    log.info("#" * 80)
    log.info("#" + " " * 78 + "#")
    log.info("#" + "*" * 24 + "  *** HEALER ***  " + "*" * 24 + "#")
    log.info("#" + " " * 78 + "#")
    log.info("#" * 80)
    log.info("\n")
    print("\n\n" + "#" * 80)
    print("#" + " " * 78 + "#")
    print("#" + "*" * 24 + "  *** HEALER ***  " + "*" * 24 + "#")
    print("#" + " " * 78 + "#")
    print("#" * 80 + "\n")
    
    # Skip if no execution results (tests haven't run properly yet)
    execution_results = state.get("execution_results", [])
    if not execution_results:
        log.info("\n" + "=" * 80)
        log.info("#### HEALER AGENT SKIPPED (no execution results from Executor) ####")
        log.info("=" * 80 + "\n")
        return {
            "healed_tests": [],
            "permanent_failures": [],
            "healer_iterations": 0,
            "status": "healing_complete",
            "current_agent": "reporter",
        }
    
    if not state.get("failed_tests"):
        log.info("\n" + "=" * 80)
        log.info("#### HEALER AGENT SKIPPED (no failed tests) ####")
        log.info("=" * 80 + "\n")
        log.info("Healer Node: Skipped (no failed tests)")
        return {
            "healed_tests": [],
            "permanent_failures": [],
            "healer_iterations": 0,
            "status": "healing_complete",
            "current_agent": "reporter",
        }
    
    log.info("\n" + "=" * 80)
    log.info("#### HEALER AGENT STARTED ####")
    log.info("=" * 80)
    _notify("healer", "start")
    log.info("Healer Node: Starting")
    
    # CRITICAL LOGGING: Trace base_url_from_spec at entry
    log.info(f" HEALER ENTRY - State sources:")
    log.info(f"   state['base_url'] = '{state.get('base_url', '')}' (present: {bool(state.get('base_url'))})")
    log.info(f"   state['base_url_from_spec'] = '{state.get('base_url_from_spec', '')}' (present: {bool(state.get('base_url_from_spec'))})")
    
    try:
        output_dir = state["output_dir"]
        test_plan = state.get("test_plan", {})
        execution_results = state.get("execution_results", [])
        failed_tests = state.get("failed_tests", [])
        max_healer_iterations = state.get("max_healer_iterations", 3)
        base_url = state.get("base_url", "")
        base_url_from_spec = state.get("base_url_from_spec", "")  # CRITICAL: Get from state
        
        # CRITICAL FIX: PREFER base_url_from_spec (authoritative from Swagger) over generated base_url
        if base_url_from_spec:
            base_url = base_url_from_spec
            log.info(f" Healer: Using base_url from Swagger spec: {base_url}")
        elif not base_url:
            log.warning(f"️ Healer: NO base_url provided! Tests may fail!")
        
        artifacts_path = state.get("artifacts_path", "")  # NEW: Use artifacts folder
        generated_tests_code = state.get("generated_tests_code", "")  # From generator
        
        heal_result = await process_healer(
            output_dir,
            test_plan,
            execution_results,
            failed_tests,
            max_healer_iterations,
            base_url=base_url,
            generated_tests_code=generated_tests_code,  # Pass in-memory test code
            artifacts_path=artifacts_path,  # NEW: Pass artifacts folder path
        )
        
        if heal_result.get("status") == "failed":
            # Healer failure is not critical, continue to reporter
            log.warning(f"Healer error: {heal_result.get('error', '')}")
        
        healed_tests = heal_result.get("healed_tests", [])
        permanent_failures = heal_result.get("permanent_failures", [])
        
        # CRITICAL: Preserve base_url_from_spec for reporter
        update = {
            "healed_tests": healed_tests,
            "permanent_failures": permanent_failures,
            "healer_iterations": heal_result.get("healer_iterations", 0),
            "generated_tests_code": heal_result.get("healed_tests_code", ""),  # Use healed code if available
            "base_url_from_spec": base_url_from_spec,  # CRITICAL: Preserve for reporter
            "status": "healing_complete",
            "current_agent": "reporter",
        }
        
        _notify("healer", "complete", {
            "healed_count": len(healed_tests),
            "permanent_failures": len(permanent_failures),
        })
        log.info("\n" + "=" * 80)
        log.info("#### HEALER AGENT COMPLETED SUCCESSFULLY ####")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Healer error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### HEALER AGENT FAILED (continuing to reporter) ####")
        log.error("=" * 80 + "\n")
        # Healer failures don't stop workflow
        return {
            "healed_tests": [],
            "permanent_failures": state.get("failed_tests", []),
            "healer_iterations": 0,
            "status": "healing_complete",
            "current_agent": "reporter",
        }


async def _call_reporter(state: SwaggerAgenticState) -> Dict[str, Any]:
    """Reporter node: Generate test reports."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n\n")
    log.info("#" * 80)
    log.info("#" + " " * 78 + "#")
    log.info("#" + "*" * 22 + "  *** REPORTER ***  " + "*" * 22 + "#")
    log.info("#" + " " * 78 + "#")
    log.info("#" * 80)
    log.info("\n")
    print("\n\n" + "#" * 80)
    print("#" + " " * 78 + "#")
    print("#" + "*" * 22 + "  *** REPORTER ***  " + "*" * 22 + "#")
    print("#" + " " * 78 + "#")
    print("#" * 80 + "\n")
    _notify("reporter", "start")
    log.info("Reporter Node: Starting")
    
    try:
        output_dir = state["output_dir"]
        test_plan = state.get("test_plan", {})
        execution_results = state.get("execution_results", [])
        healed_tests = state.get("healed_tests", [])
        permanent_failures = state.get("permanent_failures", [])
        
        log.info(f" REPORTER INPUTS:")
        log.info(f"  - execution_results: {len(execution_results)} tests")
        for i, result in enumerate(execution_results, 1):
            log.info(f"    {i}. '{result.get('test_name', result.get('name', '?'))}' → status: {result.get('status', '?')}")
        log.info(f"  - healed_tests: {len(healed_tests)} tests")
        for i, healed in enumerate(healed_tests, 1):
            log.info(f"    {i}. '{healed.get('name', healed.get('test_name', '?'))}'")
        log.info(f"  - permanent_failures: {len(permanent_failures)} tests")
        
        # Helper to normalize test names for matching
        def normalize_test_name(name: str) -> str:
            return ' '.join(name.split()).lower().strip()
        
        # Build set of normalized healed test names
        healed_test_names_normalized = set()
        for healed_test in healed_tests:
            test_name = healed_test.get('name') or healed_test.get('test_name', '')
            healed_test_names_normalized.add(normalize_test_name(test_name))
        
        # Calculate metrics: count execution results as passed if they were healed
        total_tests = len(execution_results)
        passed_count = 0
        failed_count = 0
        
        for result in execution_results:
            test_name = result.get('test_name', result.get('name', ''))
            if normalize_test_name(test_name) in healed_test_names_normalized:
                # This test was healed, count it as passed
                passed_count += 1
            elif result.get("status") == "passed":
                passed_count += 1
            else:
                failed_count += 1
        
        # Build metrics including healed test count
        metrics = {
            "total_tests": total_tests,
            "passed_count": passed_count,
            "failed_count": failed_count,
            "success_rate": (
                passed_count / total_tests * 100 if total_tests > 0 else 0
            ),
            "start_time": state.get("created_at", "N/A"),
            "end_time": "Now",
            "execution_time": "See report",
        }
        
        log.info(f" METRICS CALCULATED FOR HTML REPORT: total={total_tests}, passed={passed_count}, failed={failed_count}, healed={len(healed_tests)}")
        
        # LOG: Verify execution_results is populated BEFORE calling reporter
        log.info(f" [REPORTER NODE] execution_results has {len(execution_results)} tests")
        if execution_results:
            log.info(f"   First test: {execution_results[0].get('test_name', 'N/A')}")
            log.info(f"   Test statuses: {[r.get('status', 'N/A') for r in execution_results[:3]]}")
        else:
            log.warning(f"   ⚠️  CRITICAL: execution_results is EMPTY!")
        
        report_result = await process_reporter(
            output_dir,
            test_plan,
            execution_results,
            healed_tests,
            permanent_failures,
            metrics,
        )
        
        if report_result.get("status") == "failed":
            log.warning(f"Reporter warning: {report_result.get('error', '')}")
        
        # LOG: Verify report content was generated
        html_content = report_result.get("html_report_content", "")
        json_content = report_result.get("json_summary_content", "")
        csv_content = report_result.get("csv_content", "")
        
        log.info(f" [REPORTER NODE] Generated content sizes:")
        log.info(f"   HTML: {len(html_content)} bytes {f'✅ ({len(html_content)} chars)' if html_content else '❌ EMPTY - WILL USE PLACEHOLDER!'}")
        log.info(f"   JSON: {len(json_content)} bytes {f'✅' if json_content else '❌ EMPTY'}")
        log.info(f"   CSV: {len(csv_content)} bytes {f'✅' if csv_content else '❌ EMPTY'}")
        
        if html_content:
            # Show a snippet of HTML to verify it's real content
            preview = html_content[:200] if len(html_content) > 200 else html_content
            log.info(f"   HTML preview: {preview[:100]}...")
            if len(html_content) < 500:
                log.warning(f"   ⚠️  HTML is very small ({len(html_content)} bytes) - check if data was properly passed")
        else:
            log.critical(f"   ❌ CRITICAL: HTML content is EMPTY! Placeholder will be used. Check reporter agent logs!")
        
        update = {
            "final_report_path": report_result.get("final_report_path", ""),
            "final_metrics": report_result.get("final_metrics", {}),
            "html_report_content": html_content,
            "json_summary_content": json_content,
            "csv_content": csv_content,
            "status": "completed",
            "current_agent": "reporter",
        }
        
        _notify("reporter", "complete", {
            "report_path": report_result.get("final_report_path", ""),
            "metrics": report_result.get("final_metrics", {}),
            "final_metrics": report_result.get("final_metrics", {}),
            "execution_results": execution_results,
            "healed_tests": healed_tests,
        })
        
        log.info("\n" + "#" * 80)
        log.info(f"# FINAL RESULTS: PASSED: {passed_count}/{total_tests} | FAILED: {failed_count}/{total_tests} | HEALED: {len(healed_tests)} | Success Rate: {metrics['success_rate']:.1f}%")
        log.info("#" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Reporter error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### REPORTER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "reporter",
        }
        _notify("reporter", "failed", {"error": str(e)})
        return error_update


def _should_heal(state: SwaggerAgenticState) -> str:
    """Determine if healer should run."""
    if state.get("failed_tests"):
        return "heal"
    return "report"


# ─── BUILD GRAPH ────────────────────────────────────────────────────────────

def create_swagger_agentic_graph() -> Any:
    """Create LangGraph workflow."""
    
    builder = StateGraph(SwaggerAgenticState)
    
    # Add nodes
    builder.add_node("parser", _call_parser)
    builder.add_node("planner", _call_planner)
    builder.add_node("generator", _call_generator)
    builder.add_node("executor", _call_executor)
    builder.add_node("healer", _call_healer)
    builder.add_node("reporter", _call_reporter)
    
    # Add edges
    builder.add_edge("parser", "planner")
    builder.add_edge("planner", "generator")
    builder.add_edge("generator", "executor")
    
    # Conditional: executor -> healer or reporter
    builder.add_conditional_edges(
        "executor",
        _should_heal,
        {
            "heal": "healer",
            "report": "reporter",
        }
    )
    
    builder.add_edge("healer", "reporter")
    builder.add_edge("reporter", END)
    
    # Set entry point
    builder.set_entry_point("parser")
    
    return builder.compile()


async def run_swagger_agentic_workflow(
    swagger_uri: str,
    docx_path: str,
    output_dir: str,
    base_url: str = "",
    email: str = "user@example.com",
    session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Run the complete Swagger API agentic workflow.
    
    Args:
        swagger_uri: URL to Swagger/OpenAPI specification
        docx_path: Path to document with test cases
        output_dir: Directory to save generated tests and reports
        base_url: Base URL for API endpoints
        email: Email of workflow initiator
        session_id: Optional session ID for tracking
    
    Returns:
        Workflow execution results
    """
    log.info(">>> ENTERED run_swagger_agentic_workflow() !!!")
    print("\n[WORKFLOW] ENTERED run_swagger_agentic_workflow()!")
    log.info(f"[WORKFLOW] swagger_uri='{swagger_uri}', docx_path='{docx_path}'")
    log.info(f"[WORKFLOW] base_url='{base_url}'")
    log.info("Starting Swagger API Agentic Workflow")
    log.info(f" CRITICAL: Received base_url = '{base_url}' (type: {type(base_url).__name__}, empty: {not base_url})")
    
    # Ensure output_dir is an absolute path
    from pathlib import Path
    output_dir = str(Path(output_dir).resolve())
    log.info(f"Resolved output_dir to absolute path: {output_dir}")
    
    # CRITICAL FIX: Ensure base_url is never empty - use swagger_uri extraction as fallback
    if not base_url or not base_url.strip():
        log.warning(f"️  CRITICAL: base_url is empty! Will attempt extraction from swagger_uri")
        # Try to extract base_url from swagger_uri if not provided
        if swagger_uri:
            # For https://api.example.com/v2/swagger.json, extract https://api.example.com/v2
            import re
            # Greedy pattern: capture everything before /swagger., /openapi., .json, or .yaml
            match = re.match(r'^(https?://[^/]+(?:/[^/]+)*)(?:/swagger\.|/openapi\.|\.json|\.yaml)?$', swagger_uri)
            if match:
                extracted_base = match.group(1)
                # Preserve the version path (e.g., /v2, /api/v1) - it's part of the API base URL
                base_url = extracted_base
                log.info(f" Extracted base_url from swagger_uri: {base_url}")
            else:
                log.error(f" Could not extract base_url from swagger_uri: {swagger_uri}")
    
    log.info(f" Final base_url = '{base_url}'")
    
    # Create initial state with artifacts path
    from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_state import (
        create_initial_state,
        SwaggerWorkflowState,
    )
    
    # Create workflow state for artifacts management
    workflow_state = SwaggerWorkflowState(email=email, session_id=session_id)
    artifacts_path = str(workflow_state.base_path)
    
    initial_state = create_initial_state(
        swagger_uri=swagger_uri,
        docx_path=docx_path,
        output_dir=output_dir,
        base_url=base_url,
        email=email,
        session_id=session_id,
    )
    
    # Add artifacts path to state
    initial_state["artifacts_path"] = artifacts_path
    initial_state["session_id"] = workflow_state.session_id
    
    log.info(f" Using artifacts folder: {artifacts_path}")
    
    # Create workflow graph
    print("\n[DEBUG] Creating workflow graph...")
    print(f"[DEBUG] Initial state keys: {list(initial_state.keys())}")
    print(f"[DEBUG] Initial state docx_path: {initial_state.get('docx_path')}")
    print(f"[DEBUG] Initial state base_url: {initial_state.get('base_url')}")
    graph = create_swagger_agentic_graph()
    print("[DEBUG] Graph created successfully")
    
    # Execute workflow
    log.info("Executing workflow graph...")
    print("\n[DEBUG] About to call graph.ainvoke()...")
    print("[DEBUG] ===== STARTING GRAPH EXECUTION =====")
    try:
        final_state = await graph.ainvoke(initial_state)
        print("[DEBUG] ===== GRAPH EXECUTION COMPLETED =====")
    except Exception as e:
        print(f"[DEBUG] ===== GRAPH EXECUTION FAILED: {str(e)} =====")
        raise
    finally:
        # CLEANUP: Delete generated artifacts folder after workflow completes
        # This keeps the workspace clean while allowing inspection during debugging
        cleanup_artifacts = False  # Set to False to keep artifacts for debugging ✅ DEBUGGING MODE ENABLED
        if cleanup_artifacts:
            workflow_state.cleanup()
            log.info(" Workflow completed and artifacts cleaned up")
        else:
            log.info(f" Artifacts preserved at: {artifacts_path}")
    
    # Log results
    print(f"[DEBUG] Final state status: {final_state.get('status')}")
    print(f"[DEBUG] Final state keys: {list(final_state.keys())}")
    log.info(f"Workflow status: {final_state.get('status')}")
    log.info(f"Final metrics: {final_state.get('final_metrics', {})}")
    
    # Ensure output_dir is in final state for workflow routes
    final_state["output_dir"] = output_dir
    
    return final_state
