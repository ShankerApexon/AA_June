from services.test_executor.executor_factory import create_executor
from pathlib import Path
from typing import Dict, Any, List
from logger import putlog
import shutil

log = putlog("AgentTestExecutor")

async def process_test_executor(state: Dict[str, Any]) -> Dict[str, Any]:
    log.info("Agent Executor: Starting")
    try:
        # 1. Get Inputs
        # generator_output = state.get("agent_generator_output", {})
        # Modified to expect destination_folder from MCP generator
        test_folder = state.get("destination_folder")
        session_id = state.get("session_id")
        
        if not test_folder:
            return {"execution_results": [], "summary": "No test folder provided"}
            
        # 2. Setup Workspace
        # MCP Generator already created the folder structure at destination_folder
        # We can optionally copy it to a session-specific folder if needed, 
        # but for now let's use the generated folder directly or ensure it's correct.
        
        log.info(f"Using test folder: {test_folder}")
        
        # 3. Execute using PlaywrightExecutor
        log.info("Creating Playwright executor...")
        executor = create_executor("playwright", Path(test_folder))
        
        if not executor:
             raise ValueError("Failed to create Playwright executor")

        log.info("Executing tests...")
        execution_result = await executor.execute_tests()
        
        # 4. Summarize & Return
        # Map BaseExecutor result structure to what Agent Reporter expects
        # BaseExecutor returns: { success, summary, stdout, stderr, error }
        # AgentReporter expects: { execution_dir, results, stats }
        
        summary = execution_result.get("summary", {})
        stats = {
            "total": summary.get("total", 0),
            "passed": summary.get("passed", 0),
            "failed": summary.get("failed", 0),
            "skipped": summary.get("skipped", 0)
        }
        
        # summary.get("tests") contains the list of test details
        results = summary.get("tests", [])
        
        log.info(f"Execution complete. Stats: {stats}")
        
        status = "executor_completed"
        test_execution_errors = []
        
        if stats["failed"] > 0 or stats["total"] == 0:
            status = "executor_failed_needs_fix"
            # Collect errors
            # Assuming results list has error details
            for res in results:
                if res.get("status") == "failed":
                    error_msg = res.get("error", "")
                    test_name = res.get("title", "Unknown Test")
                    test_execution_errors.append(f"Test '{test_name}' Failed: {error_msg}")
            
            # If no detailed errors found (e.g. startup error), use stderr
            if not test_execution_errors:
                 stderr = execution_result.get("stderr", "")
                 if stderr:
                     test_execution_errors.append(f"Execution Error: {stderr}")
                 else:
                     test_execution_errors.append("Unknown execution failure.")

        updated_state = state.copy()
        updated_state.update({
            "execution_dir": str(test_folder),
            "results": results,
            "stats": stats,
            "stdout": execution_result.get("stdout"),
            "stderr": execution_result.get("stderr"),
            "status": status,
            "test_execution_errors": test_execution_errors,
            "current_agent": "executor"
        })
        return updated_state


    except Exception as e:
        log.error(f"Error in Executor Agent: {e}", exc_info=True)
        # Return error state so the graph can handle it gracefully if needed
        updated_state = state.copy()
        updated_state.update({
            "status": "failed",
            "error": str(e),
            "current_agent": "executor"
        })
        return updated_state
