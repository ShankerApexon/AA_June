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
        # Use subprocess.run for simplicity
        result = await asyncio.get_event_loop().run_in_executor(None, lambda: subprocess.run(
            command, cwd=cwd, shell=True, capture_output=True, text=True
        ))
        return {
            "returncode": result.returncode,
            "stdout": result.stdout,
            "stderr": result.stderr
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
    return await run_command("npx playwright test --reporter=line", destination_folder)

async def process_script_evaluator(state: Dict[str, Any]) -> Dict[str, Any]:
    log.info("Agent Evaluator: Starting Execution-Based Evaluation")
    
    try:
        # Inputs
        # generator_output = state.get("agent_generator_output", {})
        retry_count = state.get("retry_count", 0)
        destination_folder = state.get("destination_folder", "generated_artifacts\\generated_tests\\test-cases-gfg-small")
        print("Destination folder:", destination_folder)
        if not destination_folder or not os.path.exists(destination_folder):
            return {
                "status": "evaluator_skipped",
                "reason": "No destination folder found",
                "errors": []
            }

        # 1. Install Dependencies
        if "node_modules" not in os.listdir(destination_folder):
            install_res = await install_dependencies(destination_folder)
            print("Install Result:", install_res)
            # install_res = await subprocess.run("npm install", cwd=destination_folder, shell=True, capture_output=True, text=True, check=True)
            if install_res["returncode"] != 0:
                log.error(f"npm install failed: stderr={install_res['stderr']}, stdout={install_res['stdout']}")
                return {
                    "status": "evaluator_failed",
                    "errors": [f"npm install failed: stderr={install_res['stderr']}, stdout={install_res['stdout']}"]
                }

        # 2. Execute Tests
        test_res = await run_playwright_tests(destination_folder)
        
        # 3. Parse Results
        stdout = test_res["stdout"]
        stderr = test_res["stderr"]
        
        errors = []
        
        if test_res["returncode"] != 0:
            # Tests failed or had errors
            if stderr:
                errors.append(f"Stderr: {stderr}")
            if stdout:
                errors.append(f"Stdout: {stdout}")
        else:
            log.info("Tests passed successfully.")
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
        error_json = json.dumps(errors, indent=2)

        prompt = ChatPromptTemplate.from_messages([
            ("system", """You are a Senior Playwright Automation Engineer.
            Tests have failed execution. Analyze the errors and the code.
            Provide a concise set of instructions or "Fix Requests" for the Test Generator agent to apply.
            Focus on what needs to change in the Page Object or the Test Spec.
            
            Do NOT provide entire file rewrites here, just specific actionable fix instructions.
            However, if you can identify exactly why it failed (e.g., "Selector '.login-btn' not found, change to 'button[name=login]'" or "Timeout waiting for..."), state it clearly.
            """),
            ("user", """
            **Error Logs**:
            {error_json}
            
            **Spec Code (Excerpt)**:
            {spec_code}
            
            **Page Object (Excerpt)**:
            {page_code}
            
            **Task**:
            Summarize the specific fixes required. These will be passed to the code generator.
            Return a plain text list of instructions.
            """)
        ])
        
        # print("invoking llm: ...")
        ai_response = await llm.ainvoke(prompt.format_messages(
                                        error_json=error_json,
                                        spec_code=spec_code[:1000],
                                        page_code=page_code[:1000]
                                    ))
        
        feedback = ai_response.content
        print("AI Feedback:", feedback)
        
        # We append the AI feedback to the errors list so the generator sees it
        errors.append(f"AI Feedback: {feedback}")
        
        return {
            "status": "evaluator_failed",
            "errors": errors,
            "evaluation_details": {"stdout": stdout, "stderr": stderr}
        }

    except Exception as e:
        log.error(f"Error in Evaluator Agent: {e}", exc_info=True)
        return {"error": str(e), "status": "failed"}
