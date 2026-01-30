import os
import json
import asyncio
import subprocess
from typing import Dict, Any, List, Optional
from logger import putlog
from langchain_core.prompts import ChatPromptTemplate
from services.langgraph_agents_updated.agent_test_generator import get_llm

log = putlog("AgentScriptEvaluator")

async def run_command(command: str, cwd: str) -> Dict[str, Any]:
    """
    Executes a shell command asynchronously and captures output.
    """
    log.info(f"Executing: {command} in {cwd}")
    try:
        # Use asyncio.create_subprocess_shell for async execution
        process = await asyncio.create_subprocess_shell(
            command,
            cwd=cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            shell=True # Required for Windows commands like npm/npx usually
        )
        
        stdout, stderr = await process.communicate()
        
        return {
            "returncode": process.returncode,
            "stdout": stdout.decode("utf-8", errors="replace"),
            "stderr": stderr.decode("utf-8", errors="replace")
        }
    except Exception as e:
        log.error(f"Command failed: {e}")
        return {
            "returncode": -1,
            "stdout": "",
            "stderr": str(e)
        }

async def install_dependencies(destination_folder: str):
    log.info("Installing dependencies...")
    return await run_command("npm install", destination_folder)

async def run_playwright_tests(destination_folder: str):
    log.info("Running Playwright tests...")
    # Use json reporter to make parsing easier
    # We ignore return code because tests failing means return code 1
    return await run_command("npx playwright test --reporter=json", destination_folder)

async def process_script_evaluator(state: Dict[str, Any]) -> Dict[str, Any]:
    log.info("Agent Evaluator: Starting Execution-Based Evaluation")
    
    try:
        # Inputs
        # generator_output = state.get("agent_generator_output", {})
        destination_folder = state.get("destination_folder")
        
        if not destination_folder or not os.path.exists(destination_folder):
             return {
                "status": "evaluator_skipped",
                "reason": "No destination folder found",
                "errors": []
             }

        # 1. Install Dependencies
        install_res = await install_dependencies(destination_folder)
        if install_res["returncode"] != 0:
            log.error(f"npm install failed: {install_res['stderr']}")
            return {
                "status": "evaluator_failed",
                "errors": [f"npm install failed: {install_res['stderr']}"]
            }

        # 2. Execute Tests
        test_res = await run_playwright_tests(destination_folder)
        
        # 3. Parse Results
        stdout = test_res["stdout"]
        stderr = test_res["stderr"]
        
        # Try to find JSON in stdout (it might be mixed with other output)
        test_results = {}
        json_str = ""
        
        try:
            # simple attempt: find the first { and last } which hopefully frames the JSON report
            # The json reporter usually outputs the json as the main body.
            start_idx = stdout.find('{')
            end_idx = stdout.rfind('}')
            if start_idx != -1 and end_idx != -1:
                json_candidate = stdout[start_idx:end_idx+1]
                test_results = json.loads(json_candidate)
                json_str = json_candidate
            else:
                log.warning("No JSON structure found in Playwright output.")
        except json.JSONDecodeError:
            log.warning("Failed to decode Playwright JSON report.")

        # Determine Status
        failed_tests = []
        errors = []
        
        # If we parsed JSON successfully
        if test_results:
            stats = test_results.get("stats", {})
            unexpected = stats.get("unexpected", 0) # Failures
            
            if unexpected > 0:
                # Extract detailed errors
                for suite in test_results.get("suites", []):
                    for spec in suite.get("specs", []):
                        for test in spec.get("tests", []):
                            if test.get("status") == "unexpected": # Failed
                                # Get error message
                                for result in test.get("results", []):
                                    for err in result.get("errors", []):
                                        clean_err = err.get("message", "").replace("\u001b", "").strip() # Strip ANSI codes if needed
                                        failed_tests.append(f"Test: {spec.get('title')} - Error: {clean_err}")
            
        else:
            # Fallback if JSON parsing failed but return code was non-zero
            if test_res["returncode"] != 0:
                 errors.append(f"Execution failed (no JSON report). Stderr: {stderr[:500]}")
        
        errors.extend(failed_tests)
        
        if not errors:
            log.info("Evaluator: All tests passed!")
            return {
                "status": "evaluator_completed",
                "errors": [],
                "details": "Tests passed successfully."
            }
            
        # 4. Generate AI Feedback if there are errors
        log.info(f"Evaluator: Found {len(errors)} errors. Generating feedback...")
        
        # Get Code Context (Tests and Page Object) for better feedback
        # We read them to pass to the LLM so it can see WHAT failed
        tests_folder = os.path.join(destination_folder, "tests")
        pages_folder = os.path.join(destination_folder, "page-object")
        spec_path = os.path.join(tests_folder, "functional.spec.ts")
        page_path = os.path.join(pages_folder, "ApplicationPage.ts")
        
        spec_code = ""
        page_code = ""
        
        if os.path.exists(spec_path):
             with open(spec_path, "r", encoding="utf-8") as f: spec_code = f.read()
        if os.path.exists(page_path):
             with open(page_path, "r", encoding="utf-8") as f: page_code = f.read()
             
        # LLM Call
        llm = get_llm()
        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a Senior Playwright Automation Engineer.
            Tests have failed execution. Analyze the errors and the code.
            Provide a concise set of instructions or "Fix Requests" for the Test Generator agent to apply.
            Focus on what needs to change in the Page Object or the Test Spec.
            
            Do NOT provide entire file rewrites here, just specific actionable fix instructions.
            However, if you can identify exactly why it failed (e.g., "Selector '.login-btn' not found, change to 'button[name=login]'" or "Timeout waiting for..."), state it clearly.
            """),
            ("user", f"""
            **Error Logs**:
            {json.dumps(errors, indent=2)}
            
            **Spec Code (Excerpt)**:
            {spec_code[:3000]}
            
            **Page Object (Excerpt)**:
            {page_code[:3000]}
            
            **Task**:
            Summarize the specific fixes required. These will be passed to the code generator.
            Return a plain text list of instructions.
            """)
        ])
        
        ai_response = await llm.ainvoke(prompt)
        feedback = ai_response.content
        
        # We append the AI feedback to the errors list so the generator sees it
        errors.append(f"AI Feedback: {feedback}")
        
        return {
            "status": "evaluator_failed",
            "errors": errors,
            "evaluation_details": test_results
        }

    except Exception as e:
        log.error(f"Error in Evaluator Agent: {e}", exc_info=True)
        return {"error": str(e), "status": "failed"}
