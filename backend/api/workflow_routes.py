import base64
import json
import shutil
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
# from services.langgraph_agents.langgraph_workflow import get_workflow_app
from services.langgraph_agents_updated.langgraph_workflow_updated import get_workflow_app
from services.langgraph_agents_updated.workflow_state import WorkflowState

log = putlog("WorkflowRoutes")
router = APIRouter(prefix="/api/workflow", tags=["Workflow"])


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


@router.post("/start")
async def start_workflow(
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
            "current_agent": "agent1",
            "status": "initialized",
            "error": None,
        }
        # ["ui_reader", "generator", "script_evaluator", "executor", "reporter"]
        app = get_workflow_app(agents = ["ui_reader", "generator", "script_evaluator"])
        final_state = await app.ainvoke(initial_state)
        if final_state.get("status") == "failed":
            error_msg = final_state.get("error", "Workflow execution failed")
            log.error(f"LangGraph workflow failed: {error_msg}")
            raise HTTPException(status_code=500, detail=error_msg)
        workflow_state.update_status("completed")
        zip_data = final_state.get("zip_data")
        if not zip_data:
            raise HTTPException(status_code=500, detail="Failed to generate ZIP file")
        base_name = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
        zip_file_name = f"{base_name}.zip"
        workflow_folder_path = workflow_state.get_base_path()
        agent4_output = final_state.get("agent4_output", {})
        generated_test_folder = agent4_output.get("test_folder")

        async def cleanup_workflow_folder():
            try:
                import asyncio
                import json

                await asyncio.sleep(10)
                if not workflow_folder_path:
                    return
                abs_path = (
                    workflow_folder_path.resolve() if workflow_folder_path else None
                )
                if abs_path and abs_path.exists():
                    state_file = abs_path / "workflow_state.json"
                    if state_file.exists():
                        try:
                            with open(state_file, "r", encoding="utf-8") as f:
                                state = json.load(f)
                            if state.get("status") == "failed":
                                log.warning(
                                    f"Workflow failed, retaining artifacts for debugging at {abs_path}"
                                )
                                return
                        except Exception as e:
                            log.warning(
                                f"Could not read state file during cleanup check: {e}"
                            )
                            return
                    if generated_test_folder:
                        log.info(
                            f"[DEBUG] Would cleanup test folder: {generated_test_folder}"
                        )
                    log.info(f"[DEBUG] Would cleanup workflow folder: {abs_path}")
                elif workflow_folder_path.exists():
                    log.info(
                        f"[DEBUG] Would cleanup workflow folder (fallback): {workflow_folder_path}"
                    )
            except Exception as e:
                log.error(
                    f"Error cleaning up workflow folder {workflow_folder_path}: {e}"
                )

        import re

        safe_zip_name = re.sub("[^\\w\\-_.]", "_", zip_file_name)
        if not safe_zip_name.endswith(".zip"):
            safe_zip_name += ".zip"
        return Response(
            content=zip_data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_zip_name}"',
                "Content-Length": str(len(zip_data)),
                "X-Session-Id": session_id,
            },
            background=BackgroundTasks([cleanup_workflow_folder]),
        )
    except HTTPException:
        raise
    except ValueError as e:
        log.error(f"Validation error in workflow: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in workflow: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/agent1-process")
async def agent1_process(
    document: UploadFile = File(...),
    application_url: str = Form(...),
    framework: str = Form(...),
    email: str = Form(...),
):
    try:
        log.info("Agent 1 process API called")
        from services.langgraph_agents import agent1_ui_reader

        file_name = document.filename or "test_document"
        file_buffer = await document.read()
        if framework not in ["playwright", "selenium", "qaf"]:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid framework: {framework}. Supported: playwright, selenium, qaf",
            )
        result = await agent1_ui_reader.process_agent1(
            file_buffer, file_name, application_url, email
        )
        result["framework"] = framework
        result["success"] = True
        return result
    except HTTPException:
        raise
    except ValueError as e:
        log.error(f"Validation error in Agent 1: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Agent 1: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/agent2-process")
async def agent2_process(document: UploadFile = File(...), email: str = Form(...)):
    try:
        log.info("Agent 2 process API called")
        from services.langgraph_agents import agent1_ui_reader, agent2_test_case_reader

        file_name = document.filename or "test_document"
        file_buffer = await document.read()
        agent1_output = await agent1_ui_reader.process_agent1(
            file_buffer, file_name, None, email
        )
        agent2_output = await agent2_test_case_reader.process_agent2(agent1_output)
        result = {
            "success": True,
            "agent1_output": agent1_output,
            "agent2_output": agent2_output,
        }
        return result
    except ValueError as e:
        log.error(f"Validation error in Agent 2: {e}")
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        log.error(f"Error in Agent 2: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/status/{session_id}")
async def get_workflow_status(session_id: str, email: str = Query(...)):
    try:
        workflow_state = WorkflowState(email, session_id, create_if_missing=False)
        if not workflow_state.state_file.exists():
            raise HTTPException(status_code=404, detail="Workflow session not found")
        status = workflow_state.get_status()
        agent_outputs = {}
        agent_details = {}
        for agent_name in [
            "agent1",
            "agent2",
            "agent3",
            "agent4",
            "agent4_sub",
            "agent5",
        ]:
            agent_data = workflow_state.state.get("agents", {}).get(agent_name, {})
            output = agent_data.get("output")
            agent_status = agent_data.get("status")
            if output or agent_status in ["completed", "failed"]:
                agent_info = {
                    "completed": agent_status == "completed"
                    or (output is not None and agent_status != "failed"),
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
        current_agent = None
        if status.endswith("_running"):
            current_agent = status.replace("_running", "")
        elif status == "initialized":
            current_agent = "agent1"
        elif status == "completed":
            current_agent = None
        elif status == "failed":
            current_agent = None
        else:
            for agent_name in ["agent1", "agent2", "agent3", "agent4", "agent5"]:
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
                agent5_output = (
                    state.get("agents", {}).get("agent5", {}).get("output", {})
                )
                if email:
                    state_email = state.get("email", "")
                    if state_email != email:
                        continue
                if status in ["completed", "agent5_completed"] or agent5_output.get(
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
