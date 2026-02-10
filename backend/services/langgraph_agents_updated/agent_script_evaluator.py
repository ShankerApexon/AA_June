import os
import re
from typing import Dict, Any, List, Optional
from logger import putlog
from langchain_core.prompts import ChatPromptTemplate
from services.langgraph_agents_updated.agent_test_generator import get_llm
from services.langgraph_agents_updated.agent_config import run_command

log = putlog("AgentScriptEvaluator")

def parse_playwright_output(stdout: str, stderr: str) -> Dict[str, Any]:
    result = {
        "passed": 0,
        "failed": 0,
        "skipped": 0,
        "tests": [],
        "error_messages": []
    }
    
    combined_output = f"{stdout}\n{stderr}"
    
    summary_pattern = r"(\d+)\s+passed"
    match = re.search(summary_pattern, combined_output)
    if match:
        result["passed"] = int(match.group(1))
    
    failed_pattern = r"(\d+)\s+failed"
    match = re.search(failed_pattern, combined_output)
    if match:
        result["failed"] = int(match.group(1))
    
    skipped_pattern = r"(\d+)\s+skipped"
    match = re.search(skipped_pattern, combined_output)
    if match:
        result["skipped"] = int(match.group(1))
    
    test_pattern = r"\[chromium\]\s*[›»]\s*([^\n]+?)\s*(✓|✘|○)\s*(?:\(([^)]+)\))?"
    for match in re.finditer(test_pattern, combined_output):
        test_name = match.group(1).strip()
        status_char = match.group(2)
        duration = match.group(3) if match.group(3) else ""
        
        status = "passed" if status_char == "✓" else "failed" if status_char == "✘" else "skipped"
        result["tests"].append({
            "name": test_name,
            "status": status,
            "duration": duration
        })
    
    error_pattern = r"Error:.*?(?=\n\n|\Z)"
    for match in re.finditer(error_pattern, combined_output, re.DOTALL):
        result["error_messages"].append(match.group(0)[:500])
    
    if result["passed"] == 0 and result["failed"] == 0:
        lines = combined_output.split('\n')
        for line in lines:
            if '✓' in line or 'passed' in line.lower():
                result["passed"] += line.count('✓')
            if '✘' in line or 'failed' in line.lower():
                result["failed"] += line.count('✘')
    
    return result

async def install_dependencies(destination_folder: str):
    log.info("Installing dependencies...")
    return await run_command("npm install", destination_folder)

async def run_playwright_tests(destination_folder: str):
    log.info("Running Playwright tests...")
    return await run_command("npx playwright test", destination_folder)

async def process_script_evaluator(state: Dict[str, Any]) -> Dict[str, Any]:
    log.info("Agent Evaluator: Starting Execution-Based Evaluation")
    
    try:
        # import pdb; pdb.set_trace()
        # Inputs
        destination_folder = state.get("destination_folder", "generated_artifacts\\generated_tests\\test-cases-gfg-small")

        print("Destination folder:", destination_folder)
        if not destination_folder or not os.path.exists(destination_folder):
            updated_state = state.copy()
            updated_state.update({
                "status": "evaluator_skipped",
                "reason": "No destination folder found",
                "errors": [],
                "current_agent": "script_evaluator"
            })
            return updated_state

        # 1. Install Dependencies
        # playwright_install_res = run_command("npx playwright install", destination_folder)
        if "node_modules" not in os.listdir(destination_folder):
            install_res = await install_dependencies(destination_folder)
<<<<<<< HEAD
=======
            # playwright_install_res = run_command("npx playwright install", destination_folder)
>>>>>>> 1cb0bf022dceb37956bca5eb03a138b907c24c6d

            # install_res = await subprocess.run("npm install", cwd=destination_folder, shell=True, capture_output=True, text=True, check=True)
            if install_res["returncode"] != 0:
                log.error(f"npm install failed: stderr={install_res['stderr']}, stdout={install_res['stdout']}")
                updated_state = state.copy()
                updated_state.update({
                    "status": "evaluator_failed",
                    "errors": [f"npm install failed: stderr={install_res['stderr']}, stdout={install_res['stdout']}"],
                    "current_agent": "script_evaluator"
                })
                return updated_state

        # 2. Execute Tests
        test_res = await run_playwright_tests(destination_folder)
        
        # 3. Parse Results
        stdout = test_res["stdout"]
        stderr = test_res["stderr"]
        
        parsed_results = parse_playwright_output(stdout, stderr)
        
        errors = []
        
        if test_res["returncode"] != 0:
            if stderr:
                errors.append(f"Stderr: {stderr}")
            if stdout:
                errors.append(f"Stdout: {stdout}")
        else:
            log.info("Tests passed successfully.")
            updated_state = state.copy()
            updated_state.update({
                "status": "evaluator_completed",
                "errors": [],
                "details": "Tests passed successfully.",
                "current_agent": "script_evaluator",
                "passed": parsed_results["passed"],
                "failed": parsed_results["failed"],
                "skipped": parsed_results["skipped"],
                "tests": parsed_results["tests"],
                "evaluation_details": {"stdout": stdout, "stderr": stderr}
            })
            return updated_state
            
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
        error_relevant = re.sub(
                    r'attachment #1:.*?(?=Error Context)',
                    '',
                    errors[0],
                    flags=re.DOTALL
                )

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
            {error_relevant}
            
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
                                        error_relevant=error_relevant,
                                        spec_code=spec_code[:1000],
                                        page_code=page_code[:1000]
                                    ))
        
        feedback = ai_response.content
        print("AI Feedback:", feedback)
        
        # We append the AI feedback to the errors list so the generator sees it
        errors.append(f"AI Feedback: {feedback}")
        
        updated_state = state.copy()
        updated_state.update({
            "status": "evaluator_failed",
            "errors": errors,
            "evaluation_details": {"stdout": stdout, "stderr": stderr},
            "current_agent": "script_evaluator",
            "destination_folder": str(destination_folder),
            "passed": parsed_results["passed"],
            "failed": parsed_results["failed"],
            "skipped": parsed_results["skipped"],
            "tests": parsed_results["tests"],
            "error_messages": parsed_results["error_messages"]
        })
        return updated_state

    except Exception as e:
        log.error(f"Error in Evaluator Agent: {e}", exc_info=True)
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed", "current_agent": "script_evaluator"})
        return updated_state
