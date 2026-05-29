"""
LangGraph Orchestrator for JMeter Performance Testing Workflow.

WORKFLOW: Parser -> Planner -> Generator -> LLM Enhancer -> Executor -> Reporter

This orchestrator generates AND executes JMeter performance tests from Swagger/OpenAPI specs.
Triggered when framework='jmeter' is passed to the workflow API.

Workflow Agents:
1. Parser: Extracts API operations from Swagger spec
2. JMeter Planner: Creates test plan with execution order
3. JMeter Generator: Generates .jmx test file with sequential testing
4. LLM Enhancer: Adds AI-generated request bodies
5. Executor: Runs JMeter tests and generates .jtl results
6. Reporter: Analyzes results and provides performance insights

Output Files:
- Base .jmx file (without AI bodies)
- Enhanced .jmx file (with LLM-generated bodies)
- Results .jtl file
- HTML performance dashboard
- Performance analysis report
"""

import logging
import os
from typing import Any, Callable, Dict, Optional

from langgraph.graph import END, StateGraph

from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_state import (
    SwaggerAgenticState,
    SwaggerWorkflowState,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_parser_swagger import parse_swagger
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_planner_agentic import (
    process_planner as process_jmeter_planner,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_generator_agentic import (
    process_jmeter_generator,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_llm_enhancer_agentic import (
    process_jmeter_llm_enhancer,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_executor_agentic import (
    process_jmeter_executor,
)
from services.playwright_docx_flow.swagger_api_flow.agents.jmeter_reporter_agentic import (
    process_jmeter_reporter,
)

log = logging.getLogger("SwaggerAgenticOrchestratorJMeter")
# Respect LOG_LEVEL from environment
log_level_str = os.getenv("LOG_LEVEL", "WARNING").upper()
log.setLevel(getattr(logging, log_level_str, logging.WARNING))

# Status callback for UI updates
_status_callback: Optional[Callable[[str, str, Optional[Dict[str, Any]]], None]] = None

NODE_TO_UI_AGENT = {
    "parser": "test_planner",
    "planner": "test_planner",
    "jmeter_generator": "test_generator",
    "jmeter_llm_enhancer": "test_generator",
    "jmeter_executor": "test_executor",
    "jmeter_reporter": "test_reporter",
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
    log.info("#### PARSER AGENT STARTED (JMETER WORKFLOW) ####")
    log.info("=" * 80)
    _notify("parser", "start")
    log.info("Parser Node: Starting")
    
    try:
        swagger_uri = state["swagger_uri"]
        log.info(f"Parsing Swagger from: {swagger_uri}")
        
        swagger_operations, base_url_from_spec = parse_swagger(swagger_uri)
        log.info(f"Parsed {len(swagger_operations)} operations")
        log.info(f"  base_url_from_spec = '{base_url_from_spec}'")
        
        update = {
            "swagger_operations": swagger_operations,
            "base_url_from_spec": base_url_from_spec,
            "base_url": base_url_from_spec or state.get("base_url", ""),
            "status": "parsing_complete",
            "current_agent": "planner",
        }
        
        _notify("parser", "complete", {
            "operations_count": len(swagger_operations),
            "sample_operations": swagger_operations[:3],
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
    """Planner node: Create test plan from swagger and document (JMeter-specific planner)."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n" + "=" * 80)
    log.info("#### JMETER PLANNER AGENT STARTED ####")
    log.info("=" * 80)
    _notify("planner", "start")
    log.info("Planner Node: Starting JMeter-specific planner")
    
    import asyncio
    start_time = asyncio.get_event_loop().time()
    
    try:
        swagger_operations = state.get("swagger_operations", [])
        docx_path = state["docx_path"]
        
        log.info(f"Planner processing {len(swagger_operations)} Swagger operations from {docx_path}")
        log.info("  Using JMeter-specific planner")
        
        # Timeout: 300 seconds = 5 minutes max
        try:
            log.info("  Calling process_jmeter_planner")
            plan_result = await asyncio.wait_for(
                process_jmeter_planner(swagger_operations, docx_path),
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
        base_url_from_spec = state.get("base_url_from_spec", "")
        
        update = {
            "test_plan": test_plan,
            "test_execution_order": execution_order,
            "document_test_cases": plan_result.get("document_test_cases", []),
            "base_url_from_spec": base_url_from_spec,
            "status": "planning_complete",
            "current_agent": "jmeter_generator",
        }
        
        # Save planner update to JSON for debugging
        import json as json_lib
        from pathlib import Path
        output_dir = state.get("output_dir", "generated_artifacts")
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        update_path = Path(output_dir) / "planner_update.json"
        with open(update_path, 'w', encoding='utf-8') as f:
            json_lib.dump(update, f, indent=2, default=str)
        log.info(f"Planner update saved to: {update_path}")
        
        _notify("planner", "complete", {
            "total_tests": test_plan.get("total_tests", 0),
            "execution_order_sample": execution_order[:5],
        })
        log.info("\n" + "=" * 80)
        log.info("#### JMETER PLANNER AGENT COMPLETED SUCCESSFULLY ####")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"Planner error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### JMETER PLANNER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "planner",
        }
        _notify("planner", "failed", {"error": str(e)})
        return error_update


async def _call_jmeter_generator(state: SwaggerAgenticState) -> Dict[str, Any]:
    """JMeter Generator node: Generate JMeter .jmx test script."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n" + "=" * 80)
    log.info("#### JMETER GENERATOR AGENT STARTED ####")
    log.info("=" * 80)
    _notify("jmeter_generator", "start")
    log.info("JMeter Generator Node: Starting")
    
    try:
        test_plan = state.get("test_plan", {})
        output_dir = state["output_dir"]
        base_url = state.get("base_url", "")
        base_url_from_spec = state.get("base_url_from_spec", "")
        
        # DEBUG: Log generator state
        log.info("\n*** GENERATOR STATE DEBUG ***")
        log.info(f"State keys: {list(state.keys())}")
        log.info(f"test_plan type: {type(test_plan)}")
        log.info(f"test_plan value: {test_plan}")
        log.info(f"test_plan.get('tests'): {test_plan.get('tests', [])}")
        log.info(f"test_plan.get('total_tests'): {test_plan.get('total_tests', 0)}")
        log.info(f"output_dir: {output_dir}")
        log.info(f"status in state: {state.get('status', 'N/A')}")
        log.info("*** END GENERATOR STATE DEBUG ***\n")
        
        # Prefer base_url from Swagger spec (includes basePath)
        if base_url_from_spec:
            base_url = base_url_from_spec
            log.info(f"  Using base_url from Swagger spec: {base_url}")
        elif not base_url:
            log.warning("  Both base_url sources are EMPTY! Using default")
            base_url = "https://petstore.swagger.io/v2"
        
        log.info(f"  Final base_url for JMeter: {base_url}")
        
        log.info(f"About to call process_jmeter_generator with:")
        log.info(f"  test_plan: {test_plan}")
        log.info(f"  output_dir: {output_dir}")
        log.info(f"  base_url: {base_url}")
        
        gen_result = await process_jmeter_generator(
            test_plan,
            output_dir,
            base_url,
        )
        
        log.info(f"process_jmeter_generator returned: {gen_result}")
        
        if gen_result.get("status") == "failed":
            log.error(f"Generator failed with error: {gen_result.get('error', 'JMeter generation failed')}")
            raise Exception(gen_result.get("error", "JMeter generation failed"))
        
        jmx_file_path = gen_result.get("jmx_file", "")
        
        print(f"\n{'='*80}")
        print(f"✅ Generator Complete - Returning State Update:")
        print(f"{'='*80}")
        print(f"jmx_file: {jmx_file_path}")
        print(f"jmx_filename: {gen_result.get('jmx_filename', '')}")
        print(f"test_count: {gen_result.get('test_count', 0)}")
        print(f"status: jmeter_generation_complete")
        print(f"{'='*80}\n")
        
        update = {
            "jmx_file": jmx_file_path,
            "jmx_filename": gen_result.get("jmx_filename", ""),
            "test_count": gen_result.get("test_count", 0),
            "status": "jmeter_generation_complete",
            "current_agent": "jmeter_llm_enhancer",  # Proceed to LLM enhancer
        }
        
        _notify("jmeter_generator", "complete", {
            "jmx_file": gen_result.get("jmx_file", ""),
            "test_count": gen_result.get("test_count", 0),
        })
        log.info("\n" + "=" * 80)
        log.info("#### JMETER GENERATOR AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  JMeter file: {gen_result.get('jmx_file', '')}")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"JMeter Generator error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### JMETER GENERATOR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "jmeter_generator",
        }
        _notify("jmeter_generator", "failed", {"error": str(e)})
        return error_update


async def _call_jmeter_llm_enhancer(state: SwaggerAgenticState) -> Dict[str, Any]:
    """JMeter LLM Enhancer node: Enhance JMX with LLM-generated request bodies."""
    if state.get("status") == "failed":
        return dict(state)
    
    print(f"\n{'='*80}")
    print(f"🔧 JMeter LLM Enhancer - Checking State")
    print(f"{'='*80}")
    print(f"State keys: {list(state.keys())}")
    print(f"jmx_file in state: {state.get('jmx_file', 'MISSING')}")
    print(f"test_count in state: {state.get('test_count', 'MISSING')}")
    print(f"status in state: {state.get('status', 'MISSING')}")
    print(f"{'='*80}\n")
    
    log.info("\n" + "=" * 80)
    log.info("#### JMETER LLM ENHANCER AGENT STARTED ####")
    log.info("=" * 80)
    _notify("jmeter_llm_enhancer", "start")
    log.info("JMeter LLM Enhancer Node: Starting")
    
    try:
        jmx_file = state.get("jmx_file", "")
        test_plan = state.get("test_plan", {})
        swagger_operations = state.get("swagger_operations", [])
        output_dir = state["output_dir"]
        
        if not jmx_file:
            print(f"❌ ERROR: jmx_file is empty!")
            print(f"   State during error: {dict(state)}")
            raise Exception("No JMX file to enhance")
        
        log.info(f"  Enhancing JMX file: {jmx_file}")
        log.info(f"  Using {len(swagger_operations)} Swagger operations for schemas")
        
        enhance_result = await process_jmeter_llm_enhancer(
            jmx_file,
            test_plan,
            swagger_operations,
            output_dir,
        )
        
        if enhance_result.get("status") == "failed":
            log.warning(f"Enhancement failed: {enhance_result.get('error')}")
            # Don't fail workflow - just use original file
            enhanced_file = jmx_file
        else:
            enhanced_file = enhance_result.get("enhanced_jmx_file", jmx_file)
        
        update = {
            "enhanced_jmx_file": enhanced_file,
            "enhanced_jmx_filename": enhance_result.get("enhanced_jmx_filename", ""),
            "bodies_generated": enhance_result.get("bodies_generated", 0),
            "status": "jmeter_enhancement_complete",
            "current_agent": "jmeter_executor",  # Proceed to executor
        }
        
        _notify("jmeter_llm_enhancer", "complete", {
            "enhanced_jmx_file": enhanced_file,
            "bodies_generated": enhance_result.get("bodies_generated", 0),
        })
        log.info("\n" + "=" * 80)
        log.info("#### JMETER LLM ENHANCER AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  Original file: {jmx_file}")
        log.info(f"  Modified file: {enhanced_file}")
        log.info(f"  Bodies generated: {enhance_result.get('bodies_generated', 0)}")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"JMeter LLM Enhancer error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### JMETER LLM ENHANCER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        # Don't fail the workflow - use original file and continue to executor
        error_update = {
            "enhanced_jmx_file": state.get("jmx_file", ""),
            "status": "jmeter_enhancement_complete",
            "error_message": str(e),
            "current_agent": "jmeter_executor",  # Continue to executor even if enhancement fails
        }
        _notify("jmeter_llm_enhancer", "failed", {"error": str(e)})
        return error_update


async def _call_jmeter_executor(state: SwaggerAgenticState) -> Dict[str, Any]:
    """JMeter Executor node: Execute JMX tests and generate results."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n" + "=" * 80)
    log.info("#### JMETER EXECUTOR AGENT STARTED ####")
    log.info("=" * 80)
    _notify("jmeter_executor", "start")
    log.info("JMeter Executor Node: Starting")
    
    try:
        # Use enhanced file if available, otherwise use base file
        jmx_file = state.get("enhanced_jmx_file") or state.get("jmx_file", "")
        
        if not jmx_file:
            raise Exception("No JMX file to execute")
        
        output_dir = state["output_dir"]
        
        log.info(f"  Executing JMX file: {jmx_file}")
        log.info(f"  Output directory: {output_dir}")
        
        # Notify UI that execution is in progress - show progress message
        print(f"\n{'='*80}")
        print(f"⏳ JMeter Executor Running - Do NOT interrupt")
        print(f"{'='*80}")
        print(f"This can take 5-15 minutes depending on test load...")
        print(f"{'='*80}\n")
        
        _notify("jmeter_executor", "in_progress", {"message": "Running JMeter tests (5-15 minutes)..."})
        
        exec_result = await process_jmeter_executor(
            jmx_file,
            output_dir,
        )
        
        if exec_result.get("status") == "failed":
            raise Exception(exec_result.get("error", "JMeter execution failed"))
        
        jtl_file = exec_result.get("jtl_file", "")
        html_report_dir = exec_result.get("html_report_dir", "")
        
        log.info(f"DEBUG EXECUTOR: exec_result keys: {list(exec_result.keys())}")
        log.info(f"DEBUG EXECUTOR: jtl_file from exec_result: '{jtl_file}'")
        log.info(f"DEBUG EXECUTOR: html_report_dir from exec_result: '{html_report_dir}'")
        
        update = {
            "jtl_file": jtl_file,
            "jtl_filename": exec_result.get("jtl_filename", ""),
            "html_report_dir": html_report_dir,
            "execution_log": exec_result.get("execution_log", ""),
            "output_dir": output_dir,  # CRITICAL: Pass to reporter for ZIP
            "status": "jmeter_execution_complete",
            "current_agent": "jmeter_reporter",  # Proceed to reporter
        }
        
        log.info(f"DEBUG EXECUTOR: Returning update with keys: {list(update.keys())}")
        log.info(f"DEBUG EXECUTOR: update['jtl_file'] = '{update.get('jtl_file', 'MISSING')}'")
        
        _notify("jmeter_executor", "complete", {
            "jtl_file": jtl_file,
            "html_report_dir": html_report_dir,
        })
        
        print(f"\n{'='*80}")
        print(f"✅ JMeter Execution COMPLETE")
        print(f"{'='*80}")
        print(f"Results: {jtl_file}")
        print(f"Report: {html_report_dir}")
        print(f"{'='*80}\n")
        
        log.info("\n" + "=" * 80)
        log.info("#### JMETER EXECUTOR AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  JTL results: {jtl_file}")
        log.info(f"  HTML dashboard: {html_report_dir}")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"JMeter Executor error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### JMETER EXECUTOR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "jmeter_executor",
        }
        _notify("jmeter_executor", "failed", {"error": str(e)})
        return error_update


async def _call_jmeter_reporter(state: SwaggerAgenticState) -> Dict[str, Any]:
    """JMeter Reporter node: Analyze results and generate performance report."""
    if state.get("status") == "failed":
        return dict(state)
    
    log.info("\n" + "=" * 80)
    log.info("#### JMETER REPORTER AGENT STARTED ####")
    log.info("=" * 80)
    _notify("jmeter_reporter", "start")
    log.info("JMeter Reporter Node: Starting")
    
    # Debug: log full state
    log.info(f"DEBUG: State keys: {list(state.keys())}")
    log.info(f"DEBUG: jtl_file in state: {state.get('jtl_file', 'MISSING')}")
    log.info(f"DEBUG: jtl_filename in state: {state.get('jtl_filename', 'MISSING')}")
    log.info(f"DEBUG: html_report_dir in state: {state.get('html_report_dir', 'MISSING')}")
    log.info(f"DEBUG: status in state: {state.get('status', 'MISSING')}")
    
    try:
        jtl_file = state.get("jtl_file", "")
        
        if not jtl_file:
            log.error("ERROR: jtl_file is empty in state!")
            log.error(f"Full state dump: {dict(state)}")
            raise Exception("No JTL file to analyze")
        
        output_dir = state["output_dir"]
        
        log.info(f"  Analyzing JTL file: {jtl_file}")
        log.info(f"  Output directory: {output_dir}")
        
        jmx_for_load = state.get("enhanced_jmx_file") or state.get("jmx_file") or ""
        report_result = await process_jmeter_reporter(
            jtl_file,
            output_dir,
            jmx_file=jmx_for_load if jmx_for_load else None,
        )
        
        if report_result.get("status") == "failed":
            raise Exception(report_result.get("error", "Report generation failed"))
        
        analysis_report = report_result.get("analysis_report", "")
        
        update = {
            "analysis_report": analysis_report,
            "analysis_summary": report_result.get("summary", {}),
            "performance_metrics": report_result.get("metrics", {}),
            "bottlenecks": report_result.get("bottlenecks", []),
            "insights": report_result.get("insights", []),
            "status": "jmeter_workflow_complete",  # Final status
            "current_agent": "END",
        }
        
        _notify("jmeter_reporter", "complete", {
            "analysis_report": analysis_report,
            "summary": report_result.get("summary", {}),
        })
        log.info("\n" + "=" * 80)
        log.info("#### JMETER REPORTER AGENT COMPLETED SUCCESSFULLY ####")
        log.info(f"  Analysis report: {analysis_report}")
        log.info(f"  Total requests: {report_result.get('summary', {}).get('total_requests', 0)}")
        log.info(f"  Error rate: {report_result.get('summary', {}).get('error_rate_pct', 0):.2f}%")
        log.info("=" * 80 + "\n")
        
        return update
    
    except Exception as e:
        log.error(f"JMeter Reporter error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### JMETER REPORTER AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        error_update = {
            "status": "failed",
            "error_message": str(e),
            "current_agent": "jmeter_reporter",
        }
        _notify("jmeter_reporter", "failed", {"error": str(e)})
        return error_update


# ─── BUILD GRAPH ────────────────────────────────────────────────────────────

def create_jmeter_workflow_graph() -> Any:
    """Create LangGraph workflow for JMeter performance test with execution and reporting."""
    
    builder = StateGraph(SwaggerAgenticState)
    
    # Add nodes: Parser -> Planner -> Generator -> LLM Enhancer -> Executor -> Reporter
    builder.add_node("parser", _call_parser)
    builder.add_node("planner", _call_planner)
    builder.add_node("jmeter_generator", _call_jmeter_generator)
    builder.add_node("jmeter_llm_enhancer", _call_jmeter_llm_enhancer)
    builder.add_node("jmeter_executor", _call_jmeter_executor)
    builder.add_node("jmeter_reporter", _call_jmeter_reporter)
    
    # Add edges (linear workflow with execution and reporting)
    builder.add_edge("parser", "planner")
    builder.add_edge("planner", "jmeter_generator")
    builder.add_edge("jmeter_generator", "jmeter_llm_enhancer")
    builder.add_edge("jmeter_llm_enhancer", "jmeter_executor")
    builder.add_edge("jmeter_executor", "jmeter_reporter")
    builder.add_edge("jmeter_reporter", END)
    
    # Set entry point
    builder.set_entry_point("parser")
    
    return builder.compile()


async def run_jmeter_workflow(
    swagger_uri: str,
    docx_path: str,
    output_dir: str,
    base_url: str = "",
    email: str = "user@example.com",
    session_id: Optional[str] = None,
    use_jmeter_planner: bool = True,  # JMeter workflow always uses JMeter-specific planner
) -> Dict[str, Any]:
    """
    Run JMeter performance test workflow with execution and reporting.
    
    Workflow: Parser -> Planner -> Generator -> Enhancer -> Executor -> Reporter
    
    Args:
        swagger_uri: URL to Swagger/OpenAPI specification
        docx_path: Path to document with test cases
        output_dir: Directory to save generated files (.jmx, .jtl, reports)
        base_url: Base URL for API endpoints
        email: Email of workflow initiator
        session_id: Optional session ID for tracking
        use_jmeter_planner: Always True - uses JMeter-specific planner
    
    Returns:
        Workflow execution results with jmx_file, jtl_file, and analysis_report paths
    """
    log.info("\n" + "=" * 80)
    log.info("STARTING JMETER WORKFLOW")
    log.info("=" * 80)
    log.info(f"  Swagger URI: {swagger_uri}")
    log.info(f"  Document: {docx_path}")
    log.info(f"  Output Dir: {output_dir}")
    log.info(f"  Base URL: {base_url}")
    log.info(f"  Using JMeter-specific planner: {use_jmeter_planner}")
    log.info("=" * 80 + "\n")
    
    # Ensure output_dir is an absolute path
    from pathlib import Path
    output_dir = str(Path(output_dir).resolve())
    log.info(f"Resolved output_dir to absolute path: {output_dir}")
    
    # Extract base_url from swagger_uri if not provided
    if not base_url or not base_url.strip():
        log.warning("  base_url is empty! Will attempt extraction from swagger_uri")
        if swagger_uri:
            import re
            match = re.match(r'^(https?://[^/]+(?:/[^/]+)*)(?:/swagger\.|/openapi\.|\.json|\.yaml)?$', swagger_uri)
            if match:
                base_url = match.group(1)
                log.info(f"  Extracted base_url from swagger_uri: {base_url}")
            else:
                log.error(f"  Could not extract base_url from swagger_uri: {swagger_uri}")
    
    log.info(f"  Final base_url = '{base_url}'")
    
    # Create initial state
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
    
    # Add artifacts path
    initial_state["artifacts_path"] = artifacts_path
    initial_state["session_id"] = workflow_state.session_id
    
    log.info(f"  Using artifacts folder: {artifacts_path}")
    log.info(f"  Using JMeter-specific planner")
    
    # Create workflow graph
    graph = create_jmeter_workflow_graph()
    
    # Execute workflow
    log.info("Executing JMeter workflow graph...")
    try:
        final_state = await graph.ainvoke(initial_state)
    finally:
        # Cleanup artifacts folder
        cleanup_artifacts = True
        if cleanup_artifacts:
            workflow_state.cleanup()
            log.info("  Workflow completed and artifacts cleaned up")
        else:
            log.info(f"  Artifacts preserved at: {artifacts_path}")
    
    # Log results
    log.info(f"Workflow status: {final_state.get('status')}")
    log.info(f"Base JMX file: {final_state.get('jmx_file', 'N/A')}")
    log.info(f"Modified JMX file: {final_state.get('enhanced_jmx_file', 'N/A')}")
    log.info(f"Test count: {final_state.get('test_count', 0)}")
    log.info(f"Request bodies generated: {final_state.get('bodies_generated', 0)}")
    
    # Ensure output_dir is in final state for workflow routes
    final_state["output_dir"] = output_dir
    
    return final_state
