import os
import json
import sys
import subprocess
import zipfile
import io
from typing import Dict, Any
from pathlib import Path
from logger import putlog
from services.langgraph_agents_updated.agent_config import run_command

log = putlog("AgentReporter")

async def process_reporter(state: Dict[str, Any]) -> Dict[str, Any]:
    log.info("Agent Reporter: Starting")
    try:
        # 1. Get Inputs
        # executor_output = state.get("agent_executor_output", {})
        destination_folder = state.get("destination_folder", "backend\\generated_artifacts\\generated_tests\\test-cases-gfg-small")
        results = state.get("results", [])
        stats = state.get("stats", {"total": 0, "passed": 0, "failed": 0, "skipped": 0})
        
        # 2. Create Summary Report
        report = {
            "summary": "Playwright Automation Execution Report",
            "statistics": stats,
            "details": results,
            "evaluation_status": state.get("status"),
            "errors": state.get("errors", []),
            "evaluation_details": state.get("evaluation_details", {})
        }
        
        # 3. Create ZIP
        zip_buffer = io.BytesIO()
        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
            # Add Report
            zip_file.writestr("execution_report.json", json.dumps(report, indent=2))
            
            # Add Generated Code & Logs
            if destination_folder and os.path.exists(destination_folder):
                exec_path = Path(destination_folder)
                for root, dirs, files in os.walk(exec_path):
                    # Skip node_modules and .git
                    if "node_modules" in dirs:
                        dirs.remove("node_modules")
                        
                    for file in files:
                        file_path = Path(root) / file
                        # Calculate relative path for zip structure
                        rel_path = file_path.relative_to(exec_path)
                        zip_file.write(file_path, arcname=f"{rel_path}")
            
            # Add detailed logs for each test
            for res in state.get("evaluation_details", {}):
                name = res.get("file", "unknown")
                log_content = f"STDOUT:\n{res.get('stdout')}\n\nSTDERR:\n{res.get('stderr')}"
                zip_file.writestr(f"logs/{name}.log", log_content)

        zip_data = zip_buffer.getvalue()

        # run_command("npx playwright show-report", destination_folder)
        # Open Playwright report directly from file system
        report_dir = os.path.join(destination_folder, "playwright-report")
        index_file = os.path.join(report_dir, "index.html")
        
        if os.path.exists(index_file):
            try:
                import webbrowser
                # Convert to absolute path with file:// protocol
                file_url = Path(index_file).absolute().as_uri()
                webbrowser.open(file_url)
                log.info(f"Opened report in browser: {file_url}")
            except Exception as e:
                log.warning(f"Failed to open report file: {e}")
        else:
            log.warning(f"Playwright report index.html not found at {index_file}")
        
        updated_state = state.copy()
        updated_state.update({
            "zip_data": zip_data,
            "report": report,
            "current_agent": "reporter",
            "status": "completed"
        })
        return updated_state

    except Exception as e:
        log.error(f"Error in Reporter Agent: {e}", exc_info=True)
        updated_state = state.copy()
        updated_state.update({"error": str(e), "status": "failed", "current_agent": "reporter"})
        return updated_state
