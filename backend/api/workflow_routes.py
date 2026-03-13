import asyncio
import base64
import json
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.responses import Response
from logger import putlog
from services.playwright_docx_flow.workflow_state import WorkflowState

log = putlog("WorkflowRoutes")
router = APIRouter(prefix="/api/workflow", tags=["Workflow"])

workflow_results = {}


@router.post("/init")
async def init_workflow(email: str = Form(...)):
    try:
        workflow_state = WorkflowState(email)
        session_id = workflow_state.session_id
        workflow_state.update_status("initialized")
        return {"success": True, "session_id": session_id, "status": "initialized"}
    except Exception as e:
        log.error(f"Error initializing workflow: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


async def run_workflow_background(
    initial_state: dict,
    session_id: str,
    file_name: str,
    workflow_state: WorkflowState
):
    framework = initial_state.get("framework", "")

    if framework == "playwright":
        await _run_playwright_docx_background(
            initial_state, session_id, file_name, workflow_state
        )
        return

    try:
        log.error(f"Framework '{framework}' is not supported because legacy langgraph workflows were deprecated.")
        workflow_results[session_id] = {"status": "failed", "error": f"Framework '{framework}' is not supported."}
        workflow_state.update_status("failed")
        return
        
    except Exception as e:
        log.error(f"Error in background workflow: {e}", exc_info=True)
        workflow_state.update_status("failed")
        workflow_results[session_id] = {"status": "failed", "error": str(e)}


async def _run_playwright_docx_background(
    initial_state: dict,
    session_id: str,
    file_name: str,
    workflow_state: WorkflowState,
):
    from services.playwright_docx_flow.main import run_playwright_docx_flow

    tmp_path: Optional[str] = None
    try:
        file_buffer: bytes = initial_state["document_file"]
        application_url: str = initial_state.get("application_url") or ""

        if not application_url:
            raise ValueError("application_url is required for the Playwright docx flow")

        suffix = Path(file_name).suffix or ".docx"
        stem = Path(file_name).stem

        tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix=f"{stem}_")
        with os.fdopen(tmp_fd, "wb") as f:
            f.write(file_buffer)
        log.info(f"Saved uploaded docx to temp path: {tmp_path}")

        result = await run_playwright_docx_flow(tmp_path, application_url, workflow_state)

        if result.get("status") != "completed":
            error_msg = result.get("error") or "Playwright docx flow did not complete"
            log.error(f"Playwright docx flow failed: {error_msg}")
            workflow_state.update_status("failed")
            workflow_results[session_id] = {"status": "failed", "error": error_msg}
            return

        zip_path = result.get("zip_path", "")
        if not zip_path or not os.path.exists(zip_path):
            raise FileNotFoundError(f"ZIP not found at: {zip_path}")

        with open(zip_path, "rb") as f:
            zip_data = f.read()

        base_name = stem
        safe_zip_name = re.sub("[^\\w\\-_.]", "_", f"{base_name}.zip")
        if not safe_zip_name.endswith(".zip"):
            safe_zip_name += ".zip"

        workflow_state.update_status("completed")
        workflow_state.state["zip_path"] = zip_path
        workflow_state.state["output_dir"] = result.get("output_dir", "")
        workflow_state._save_state()
        workflow_results[session_id] = {
            "status": "completed",
            "zip_data": zip_data,
            "zip_file_name": safe_zip_name,
        }
        log.info(f"Playwright docx workflow {session_id} completed — ZIP: {safe_zip_name}")

    except Exception as e:
        log.error(f"Error in Playwright docx background workflow: {e}", exc_info=True)
        workflow_state.update_status("failed")
        workflow_results[session_id] = {"status": "failed", "error": str(e)}
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


@router.post("/start")
async def start_workflow(
    background_tasks: BackgroundTasks,
    document: UploadFile = File(...),
    framework_structure_zip: Optional[UploadFile] = File(None),
    application_url: Optional[str] = Form(None),
    auth_username: Optional[str] = Form(None),
    auth_password: Optional[str] = Form(None),
    framework: str = Form(...),
    email: str = Form(...),
    session_id: Optional[str] = Form(None),
    bdd_mode: Optional[bool] = Form(False),
):
    try:
        log.info("Workflow start API called")
        log.info(f"Received application_url: {application_url}")
        file_name = document.filename or "test_document"
        file_buffer = await document.read()
        framework_zip_buffer = None
        if framework_structure_zip:
            framework_zip_buffer = await framework_structure_zip.read()
            log.info(
                f"Received framework structure zip: {framework_structure_zip.filename}"
            )
        file_extension = file_name.split(".")[-1].lower() if "." in file_name else ""
        supported_formats = ["doc", "docx", "xls", "xlsx", "json"]
        if file_extension not in supported_formats:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported file format: {file_extension}. Supported formats: {', '.join(supported_formats)}",
            )
        application_url_value = (
            application_url.strip()
            if application_url and application_url.strip()
            else None
        )
        if session_id:
            workflow_state = WorkflowState(email, session_id)
        else:
            workflow_state = WorkflowState(email)
        session_id = workflow_state.session_id
        document_file_base64 = base64.b64encode(file_buffer).decode("utf-8")
        initial_state = {
            "document_file": file_buffer,
            "document_file_base64": document_file_base64,
            "file_name": file_name,
            "framework_structure_zip": framework_zip_buffer,
            "application_url": application_url_value,
            "auth_username": auth_username,
            "auth_password": auth_password,
            "framework": framework,
            "email": email,
            "bdd_mode": bdd_mode,
            "workflow_state": workflow_state,
            "session_id": session_id,
            "agent1_output": None,
            "agent2_output": None,
            "agent3_output": None,
            "agent4_output": None,
            "agent4_sub_output": None,
            "agent5_output": None,
            "zip_data": None,
            "zip_file_path": None,
            "current_agent": "ui_reader",
            "status": "initialized",
            "error": None,
        }
        
        workflow_results[session_id] = {"status": "running"}
        
        asyncio.create_task(run_workflow_background(
            initial_state,
            session_id,
            file_name,
            workflow_state
        ))
        
        return {
            "success": True,
            "session_id": session_id,
            "status": "started",
            "message": "Workflow started in background. Poll /api/workflow/status/{session_id} for updates."
        }
    except HTTPException:
        raise
    except ValueError as e:
        log.error(f"Validation error in workflow: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in workflow: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/download/{session_id}")
async def download_workflow_result(session_id: str, email: str = Query(...)):
    try:
        result = workflow_results.get(session_id)

        if result and result.get("status") == "running":
            raise HTTPException(status_code=202, detail="Workflow still in progress")

        if result and result.get("status") == "failed":
            raise HTTPException(
                status_code=503,
                detail=result.get("error", "Workflow failed"),
            )

        zip_data = result.get("zip_data") if result else None
        zip_file_name = result.get("zip_file_name", "test_scripts.zip") if result else "test_scripts.zip"

        if not zip_data:
            try:
                ws = WorkflowState(email, session_id, create_if_missing=False)
                if ws.state_file.exists():
                    ws.reload_state()
                    ws_status = ws.get_status()

                    if ws_status in ("completed", "reporter_completed"):
                        found_zip = None

                        stored_zip_path = ws.state.get("zip_path", "")
                        if stored_zip_path and os.path.exists(stored_zip_path):
                            found_zip = Path(stored_zip_path)

                        if not found_zip:
                            output_dir = ws.state.get("output_dir", "")
                            if output_dir and os.path.isdir(output_dir):
                                for zf in Path(output_dir).glob("*.zip"):
                                    found_zip = zf
                                    break

                        if not found_zip:
                            generated_tests_base = Path("services") / "generated_artifacts" / "generated_tests"
                            if not generated_tests_base.exists():
                                generated_tests_base = Path("backend") / "services" / "generated_artifacts" / "generated_tests"

                            if generated_tests_base.exists():
                                for folder in generated_tests_base.iterdir():
                                    if not folder.is_dir():
                                        continue
                                    for zf in folder.glob("*.zip"):
                                        found_zip = zf
                                        break
                                    if found_zip:
                                        break

                        if found_zip and found_zip.exists():
                            zip_data = found_zip.read_bytes()
                            zip_file_name = found_zip.name
                            log.info(f"Loaded ZIP from disk fallback: {found_zip}")

                    elif ws_status in ("initialized",) or ws_status.endswith("_running"):
                        raise HTTPException(status_code=202, detail="Workflow still in progress")

            except HTTPException:
                raise
            except Exception as disk_err:
                log.warning(f"Disk fallback lookup failed: {disk_err}")

        if not zip_data:
            raise HTTPException(status_code=404, detail="Workflow result not found")

        workflow_results.pop(session_id, None)

        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{zip_file_name}"',
                "Content-Length": str(len(zip_data)),
                "X-Session-Id": session_id,
            },
        )
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error downloading workflow result: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/status/{session_id}")
async def get_workflow_status(session_id: str, email: str = Query(...)):
    try:
        workflow_state = WorkflowState(email, session_id, create_if_missing=False)
        if not workflow_state.state_file.exists():
            raise HTTPException(status_code=404, detail="Workflow session not found")
        workflow_state.reload_state()
        status = workflow_state.get_status()
        agent_outputs = {}
        agent_details = {}
        
        agent_names = ["ui_reader", "generator", "script_evaluator", "healer", "reporter"]
        
        for agent_name in agent_names:
            agent_data = workflow_state.state.get("agents", {}).get(agent_name, {})
            output = agent_data.get("output")
            agent_status = agent_data.get("status")
            if output or agent_status in ["completed", "failed", "running"]:
                agent_info = {
                    "completed": agent_status == "completed"
                    or (output is not None and agent_status != "failed" and agent_status != "running"),
                    "failed": agent_status == "failed",
                    "running": agent_status == "running",
                    "status": agent_status,
                    "error": agent_data.get("error"),
                    "timestamp": agent_data.get("timestamp")
                    or agent_data.get("failed_at")
                    or agent_data.get("started_at"),
                }
                agent_outputs[agent_name] = agent_info
                if output:
                    agent_details[agent_name] = output
                elif agent_status == "failed":
                    agent_details[agent_name] = {"error": agent_data.get("error")}
        
        for agent_name in agent_names:
            if agent_name not in agent_outputs:
                agent_data = workflow_state.state.get("agents", {}).get(agent_name, {})
                if agent_data.get("status") == "running":
                    agent_outputs[agent_name] = {
                        "completed": False,
                        "failed": False,
                        "running": True,
                        "status": "running",
                    }
        
        current_agent = None
        if status.endswith("_running"):
            current_agent = status.replace("_running", "")
        elif status.endswith("_completed"):
            current_agent = status.replace("_completed", "")
        elif status == "initialized":
            current_agent = "ui_reader"
        elif status == "completed":
            current_agent = None
        elif status == "failed":
            current_agent = None
        else:
            for agent_name in agent_names:
                if agent_name not in agent_outputs:
                    current_agent = agent_name
                    break
        return {
            "session_id": session_id,
            "status": status,
            "agents": agent_outputs,
            "agent_details": agent_details,
            "current_agent": current_agent,
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error getting workflow status: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/cleanup-completed")
async def cleanup_completed_workflows(email: Optional[str] = Query(None)):
    try:
        from pathlib import Path

        workflows_base = Path("generated_artifacts") / "workflows"
        if not workflows_base.exists():
            workflows_base = Path("backend") / "generated_artifacts" / "workflows"
        if not workflows_base.exists():
            return {
                "success": True,
                "message": "No workflows directory found",
                "deleted_count": 0,
            }
        deleted_count = 0
        deleted_folders = []
        errors = []
        for workflow_folder in workflows_base.iterdir():
            if not workflow_folder.is_dir():
                continue
            workflow_state_file = workflow_folder / "workflow_state.json"
            if not workflow_state_file.exists():
                continue
            try:
                with open(workflow_state_file, "r", encoding="utf-8") as f:
                    state = json.load(f)
                status = state.get("status", "")
                reporter_output = (
                    state.get("agents", {}).get("reporter", {}).get("output", {})
                )
                if email:
                    state_email = state.get("email", "")
                    if state_email != email:
                        continue
                if status in ["completed", "reporter_completed"] or reporter_output.get(
                    "zip_file"
                ):
                    try:
                        shutil.rmtree(workflow_folder)
                        deleted_count += 1
                        deleted_folders.append(str(workflow_folder.name))
                        log.info(
                            f"Deleted completed workflow folder: {workflow_folder}"
                        )
                    except Exception as e:
                        error_msg = f"Error deleting {workflow_folder.name}: {str(e)}"
                        errors.append(error_msg)
                        log.error(error_msg)
            except Exception as e:
                error_msg = f"Error reading state for {workflow_folder.name}: {str(e)}"
                errors.append(error_msg)
                log.error(error_msg)
        return {
            "success": True,
            "message": f"Cleanup completed. Deleted {deleted_count} workflow folder(s).",
            "deleted_count": deleted_count,
            "deleted_folders": deleted_folders,
            "errors": errors if errors else None,
        }
    except Exception as e:
        log.error(f"Error in cleanup: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
