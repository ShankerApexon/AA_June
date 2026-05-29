import asyncio
import base64
import json
import os
import re
import shutil
import tempfile
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

from fastapi import (
    APIRouter,
    BackgroundTasks,
    File,
    Form,
    HTTPException,
    Query,
    UploadFile,
    WebSocket,
)
from fastapi.responses import Response, FileResponse
from starlette.requests import Request
from starlette.websockets import WebSocketDisconnect
from api.websocket_manager import ws_mgr
from logger import putlog
from services.playwright_docx_flow.workflow_state import WorkflowState

log = putlog("WorkflowRoutes")
router = APIRouter(prefix="/api/workflow", tags=["Workflow"])

workflow_results = {}
# In-memory cache for active orchestrator states (for status polling)
orchestrator_states = {}

JMETER_FRAMEWORKS = frozenset({"jmeter", "jmeter_har", "jmeter_manual"})

_PLAY_PW_PASS = frozenset({"passed", "expected"})
_PLAY_PW_FAIL = frozenset({"failed", "timedout", "interrupted", "unexpected", "error"})
_PLAY_PW_SKIP = frozenset({"skipped"})

_download_locks: Dict[str, asyncio.Lock] = {}
_downloaded_sessions = set()

def _artifacts_base_dir() -> Path:
    backend_dir = Path(__file__).resolve().parent.parent
    return (backend_dir / "generated_artifacts").resolve()


def _require_owner(request: Request, claimed_email: str | None, state_email: str | None) -> str:
    username = getattr(request.state, "username", None)
    if not username:
        raise HTTPException(status_code=401, detail="Authentication required")
    if claimed_email and claimed_email != username:
        raise HTTPException(status_code=403, detail="Access denied")
    if state_email and state_email != username:
        raise HTTPException(status_code=403, detail="Access denied")
    return username


def _get_download_lock(session_id: str) -> asyncio.Lock:
    lock = _download_locks.get(session_id)
    if lock is None:
        lock = asyncio.Lock()
        _download_locks[session_id] = lock
    return lock


def _extract_base_url_from_docx(docx_path: str) -> str:
    """Extract the first absolute URL from a DOCX and return scheme://host as base URL."""
    if not docx_path or not os.path.exists(docx_path):
        return ""
    try:
        with zipfile.ZipFile(docx_path, "r") as zf:
            xml_text = zf.read("word/document.xml").decode("utf-8", errors="ignore")
        # Look for plain URLs present in text runs.
        matches = re.findall(r"https?://[^\s<>'\"]+", xml_text, flags=re.IGNORECASE)
        for raw in matches:
            cleaned = raw.strip().rstrip(".,;)]}")
            parsed = urlparse(cleaned)
            if parsed.scheme in {"http", "https"} and parsed.netloc:
                return f"{parsed.scheme}://{parsed.netloc}"
    except Exception as exc:
        log.warning(f"DOCX base URL extraction failed: {exc}")
    return ""


def _normalize_playwright_status(status: Any) -> str:
    return re.sub(r"[\s_-]+", "", str(status or "").strip().lower())


def _resolve_workflow_zip_filename(ws: WorkflowState) -> str:
    framework = (ws.state.get("framework") or "").strip().lower()
    folder_name = ws.state.get("folder_name")
    file_name = ws.state.get("file_name") or ""
    session_id = ws.state.get("session_id") or getattr(ws, "session_id", "")

    # Debug print for ZIP naming
    print(f"DEBUG: ZIP filename resolver called with framework={framework}, session_id={session_id}, file_name={file_name}, folder_name={folder_name}")

    if framework == "qaf":
        if folder_name:
            base = str(folder_name)
        elif file_name:
            base = Path(file_name).stem
        else:
            base = "test_output"
    elif framework == "playwright":
        if file_name:
            base = Path(file_name).stem
        elif folder_name:
            base = Path(folder_name).stem if "." in str(folder_name) else str(folder_name)
        else:
            base = "test_output"
    elif framework in ("jmeter", "jmeter_har", "jmeter_manual"):
        # Restore old JMeter ZIP naming
        base = f"jmeter_performance_test_{session_id[:8]}"
    else:
        if folder_name:
            base = str(folder_name)
        elif file_name:
            base = Path(file_name).stem
        else:
            base = "test_output"

    safe = re.sub(r"[^\w\s\-()]", "_", base).strip()
    safe = (safe[:200] if safe else "test_output")
    return f"{safe}.zip"


async def _qaf_status_keepalive(session_id: str, workflow_state: WorkflowState, interval_sec: float = 6.0):
    try:
        while True:
            await asyncio.sleep(interval_sec)
            workflow_state.reload_state()
            await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
    except asyncio.CancelledError:
        raise


async def _run_with_qaf_keepalive(session_id: str, workflow_state: WorkflowState, coro):
    task = asyncio.create_task(_qaf_status_keepalive(session_id, workflow_state))
    try:
        return await coro
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


def _playwright_execution_counts(execution_results: list) -> tuple:
    if not execution_results:
        return 0, 0, 0
    statuses = [_normalize_playwright_status(t.get("status")) for t in execution_results]
    passed = sum(1 for status in statuses if status in _PLAY_PW_PASS)
    failed = sum(1 for status in statuses if status in _PLAY_PW_FAIL)
    skipped = sum(1 for status in statuses if status in _PLAY_PW_SKIP)
    other = len(execution_results) - passed - failed - skipped
    if other > 0:
        failed += other
    return passed, failed, skipped


def _parse_surefire_reports(project_root: str) -> Dict[str, Any]:
    root = Path(project_root)
    rep_dirs = [
        root / "target" / "surefire-reports",
        root / "target" / "failsafe-reports",
    ]
    files: list[Path] = []
    for d in rep_dirs:
        if d.exists():
            files.extend(sorted(d.glob("TEST-*.xml")))
    if not files:
        return {"total": 0, "passed": 0, "failed": 0, "skipped": 0, "tests": []}
    total = 0
    failed = 0
    skipped = 0
    tests: list[dict] = []
    for fp in files[:200]:
        try:
            tree = ET.parse(fp)
            suite = tree.getroot()
            t = int(suite.get("tests", 0))
            f = int(suite.get("failures", 0))
            e = int(suite.get("errors", 0))
            s = int(suite.get("skipped", 0))
            total += t
            failed += (f + e)
            skipped += s
            for tc in suite.findall(".//testcase"):
                test_name = tc.get("name", "")
                class_name = tc.get("classname", "")
                status = "passed"
                if tc.find("failure") is not None or tc.find("error") is not None:
                    status = "failed"
                elif tc.find("skipped") is not None:
                    status = "skipped"
                tests.append({"name": test_name, "class": class_name, "status": status})
        except Exception:
            continue
    passed = max(total - failed - skipped, 0)
    return {"total": total, "passed": passed, "failed": failed, "skipped": skipped, "tests": tests}


def _agent_output_payload(agent_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Payload for agent_details: normal {output: {...}} or rare flat agent rows on disk."""
    if not isinstance(agent_data, dict):
        return None
    out = agent_data.get("output")
    if isinstance(out, dict) and out:
        return out
    meta = {"status", "timestamp", "completed_at", "failed_at", "started_at", "error", "output"}
    if any(
        k in agent_data
        for k in (
            "jtl_file",
            "jmx_file",
            "har_file_path",
            "performance_metrics",
            "execution_log",
            "analysis_report",
            "execution_results",
            "healed_tests",
            "permanent_failures",
            "final_metrics",
        )
    ):
        return {k: v for k, v in agent_data.items() if k not in meta}
    return None


def _cleanup_old_sessions(base_artifacts_path: str, current_session_or_folder: str):
    """Delete old artifacts, keep only the current one.
    Works for both session-based (Swagger) and filename-based (Playwright) paths."""
    try:
        if not os.path.exists(base_artifacts_path):
            return
        
        # Get all top-level folders
        all_folders = [
            d for d in os.listdir(base_artifacts_path)
            if os.path.isdir(os.path.join(base_artifacts_path, d))
        ]
        
        log.info(f"Cleanup check: base_path={base_artifacts_path}, keep={current_session_or_folder}, found={len(all_folders)} folders")
        
        # Delete folders except the current one
        for old_folder in all_folders:
            if old_folder != current_session_or_folder:
                old_path = os.path.join(base_artifacts_path, old_folder)
                try:
                    shutil.rmtree(old_path)
                    log.info(f"Deleted old artifact folder: {old_folder}")
                except Exception as e:
                    log.warning(f"Could not delete {old_folder}: {e}")
    except Exception as e:
        log.warning(f"Cleanup failed for {base_artifacts_path}: {e}")


@router.websocket("/ws/{session_id}")
async def workflow_websocket(websocket: WebSocket, session_id: str):
    email = websocket.query_params.get("email") or ""
    if not email:
        await websocket.close(code=4001, reason="email query param required")
        return
    try:
        await ws_mgr.connect(session_id, websocket)
        log.info(f"WebSocket connected session_id={session_id[:8]} email={email}")
        workflow_state = WorkflowState(email, session_id, create_if_missing=False)
        if workflow_state.state_file.exists():
            payload = workflow_state.get_full_status_payload()
            await websocket.send_text(json.dumps(payload))
            log.debug(f"WebSocket sent initial state session_id={session_id[:8]} status={payload.get('status')}")
        else:
            await websocket.send_text(json.dumps({
                "session_id": session_id,
                "status": "initialized",
                "framework": "playwright",
                "agents": {},
                "agent_details": {},
                "current_agent": "ui_reader",
            }))
            log.debug(f"WebSocket sent empty initial state session_id={session_id[:8]}")
        while True:
            data = await websocket.receive_text()
            if data in ("ping", "pong"):
                await websocket.send_text(json.dumps({"type": "pong"}))
    except WebSocketDisconnect:
        log.info(f"WebSocket disconnected session_id={session_id[:8]}")
    except Exception as e:
        log.error(f"Workflow WebSocket error: {e}", exc_info=True)
    finally:
        await ws_mgr.disconnect(session_id, websocket)


@router.post("/init")
async def init_workflow(
    request: Request,
    email: str = Form(...),
    framework: Optional[str] = Form(None),
):
    try:
        username = _require_owner(request, email, email)
        storage_scope = "cypress/.workflow_states" if framework == "cypress_api" else "workflows"
        workflow_state = WorkflowState(username, storage_scope=storage_scope)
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
    """Unified background workflow runner that routes to correct handler based on framework."""
    framework = initial_state.get("framework", "playwright")
    log.info(f"Starting workflow for framework: {framework}")

    # Choose workflow based on framework selection
    if framework == "playwright":
        await _run_playwright_docx_background(
            initial_state, session_id, file_name, workflow_state
        )
        return

    if framework in ("swagger", "swagger_api", "swagger_playwright", "cypress_api", "jmeter", "jmeter_har", "jmeter_manual"):
        await _run_swagger_docx_background(
            initial_state, session_id, file_name, workflow_state
        )
        return

    if framework == "qaf":
        await _run_qaf_background(initial_state, session_id, file_name, workflow_state)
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


async def _run_qaf_background(
    initial_state: dict,
    session_id: str,
    file_name: str,
    workflow_state: WorkflowState,
):
    tmp_root: Optional[str] = None
    try:
        file_buffer: bytes = initial_state["document_file"]
        application_url: str = initial_state.get("application_url") or ""
        framework_zip_buffer: Optional[bytes] = initial_state.get("framework_structure_zip")
        repo_url: Optional[str] = initial_state.get("repo_url")
        repo_token: Optional[str] = initial_state.get("repo_token")
        bdd_mode: bool = bool(initial_state.get("bdd_mode") or False)

        log.info(f"QAF workflow started session_id={session_id} file_name={file_name}")

        workflow_state.state["framework"] = "qaf"
        workflow_state.state["file_name"] = file_name
        workflow_state.state["folder_name"] = Path(file_name).stem
        workflow_state._save_state()

        await asyncio.sleep(1.5)

        workflow_state.start_agent_execution("ui_reader")
        log.info(f"QAF ui_reader: parsing document session_id={session_id} file_name={file_name}")
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
        workflow_state.update_agent_output(
            "ui_reader",
            {"file_name": file_name, "parsed": True, "bdd_mode": bdd_mode},
        )
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))

        workflow_state.start_agent_execution("test_generator")
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
        from services.script_generation_service import generate_qaf_project_into

        qaf_dest = workflow_state.get_base_path() / "qaf_project"
        log.info(f"QAF generation started session_id={session_id} dest={str(qaf_dest)}")
        gen_result = await _run_with_qaf_keepalive(
            session_id,
            workflow_state,
            generate_qaf_project_into(
                document_buffer=file_buffer,
                file_name=file_name,
                email=workflow_state.email,
                destination_folder=str(qaf_dest),
                project_name=Path(file_name).stem,
                application_url=application_url or None,
                repo_url=repo_url,
                repo_token=repo_token,
                framework_structure_zip=framework_zip_buffer,
            ),
        )
        if not gen_result or not gen_result.get("success"):
            raise RuntimeError("QAF generation failed")

        project_root = gen_result.get("project_root") or ""
        if not project_root or not os.path.isdir(project_root):
            raise RuntimeError("QAF project_root missing")

        tmp_root = project_root
        workflow_state.state["output_dir"] = project_root
        workflow_state.state["folder_name"] = gen_result.get("new_name") or workflow_state.state.get("folder_name")
        workflow_state._save_state()

        log.info(f"QAF generation completed session_id={session_id} project_root={project_root}")
        workflow_state.update_agent_output(
            "test_generator",
            {
                "project_root": project_root,
                "feature_file_path": gen_result.get("feature_file_path"),
                "bdd_mode": bdd_mode,
            },
        )
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))

        workflow_state.start_agent_execution("test_executor")
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
        from services.test_executor.maven_executor import MavenExecutor

        executor = MavenExecutor(test_folder=project_root, framework="qaf")
        log.info(f"QAF maven execution started session_id={session_id} project_root={project_root}")
        exec_result = await _run_with_qaf_keepalive(
            session_id,
            workflow_state,
            executor.execute_tests(),
        )
        exec_summary = _parse_surefire_reports(project_root)
        if not exec_result.get("success"):
            err = (exec_result.get("error") or "").strip()
            if not err:
                err = "Maven test execution failed"
            workflow_state.mark_agent_failed("test_executor", err)
            await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
            workflow_state.update_status("failed")
            workflow_results[session_id] = {"status": "failed", "error": err}
            log.error(f"QAF maven execution failed session_id={session_id} error={err}")
            return
        log.info(
            "QAF maven execution completed session_id=%s log_file=%s total=%s passed=%s failed=%s",
            session_id,
            exec_result.get("log_file"),
            (exec_summary or {}).get("total") if isinstance(exec_summary, dict) else None,
            (exec_summary or {}).get("passed") if isinstance(exec_summary, dict) else None,
            (exec_summary or {}).get("failed") if isinstance(exec_summary, dict) else None,
        )
        workflow_state.update_agent_output(
            "test_executor",
            {
                "success": bool(exec_result.get("success")),
                "summary": exec_summary,
                "log_file": exec_result.get("log_file"),
            },
        )
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))

        workflow_state.start_agent_execution("test_healer")
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
        healer_output: Dict[str, Any] = {"skipped": True}
        if not exec_result.get("success"):
            try:
                from services.qaf_healer_service import heal_and_rerun_qaf

                log.info(f"QAF healer started session_id={session_id}")
                healer_output = await heal_and_rerun_qaf(
                    project_root=project_root,
                    application_url=application_url or "",
                    max_retries=2,
                )
                log.info(
                    "QAF healer completed session_id=%s healed_count=%s",
                    session_id,
                    (healer_output or {}).get("healed_count"),
                )
            except Exception as e:
                healer_output = {"skipped": False, "error": str(e)}
                log.error(f"QAF healer failed session_id={session_id} error={str(e)}", exc_info=True)
        workflow_state.update_agent_output("test_healer", healer_output)
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))

        workflow_state.start_agent_execution("test_reporter")
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
        report = {}
        summary = _parse_surefire_reports(project_root)
        tests = summary.get("tests") if isinstance(summary, dict) else None
        execution_results = []
        if isinstance(tests, list):
            for t in tests:
                if not isinstance(t, dict):
                    continue
                name = t.get("name") or t.get("test_name") or ""
                status = (t.get("status") or "").lower()
                if status in ("passed", "success"):
                    normalized = "passed"
                elif status in ("skipped",):
                    normalized = "skipped"
                else:
                    normalized = "failed"
                execution_results.append({"test_name": name, "status": normalized})

        total_tests = int(summary.get("total") or 0) if isinstance(summary, dict) else 0
        passed = int(summary.get("passed") or 0) if isinstance(summary, dict) else 0
        failed = int(summary.get("failed") or 0) if isinstance(summary, dict) else 0
        healed_tests = (healer_output or {}).get("healed_tests") or []
        healed = len(healed_tests) if isinstance(healed_tests, list) else 0
        report.update(
            {
                "total_tests": total_tests or len(execution_results),
                "passed": passed,
                "failed": failed,
                "healed": healed,
                "execution_results": execution_results,
                "healed_tests": healed_tests if isinstance(healed_tests, list) else [],
            }
        )
        workflow_state.update_agent_output(
            "test_reporter",
            {
                "final_metrics": report,
                "execution_results": report.get("execution_results"),
                "healed_tests": report.get("healed_tests"),
            },
        )
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))

        workflow_state.state["output_dir"] = project_root
        workflow_state.state["folder_name"] = workflow_state.state.get("folder_name") or Path(file_name).stem
        workflow_state.state["file_name"] = file_name
        workflow_state.update_status("completed")
        workflow_results[session_id] = {
            "status": "completed",
            "output_dir": project_root,
            "folder_name": workflow_state.state.get("folder_name") or Path(file_name).stem,
        }
        log.info(f"QAF workflow completed session_id={session_id} project_root={project_root}")
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
    except Exception as e:
        log.error(f"Error in QAF background workflow: {e}", exc_info=True)
        workflow_state.update_status("failed")
        workflow_results[session_id] = {"status": "failed", "error": str(e)}
        try:
            await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
        except Exception:
            pass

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
        auth_username: Optional[str] = initial_state.get("auth_username")
        auth_password: Optional[str] = initial_state.get("auth_password")

        if not application_url:
            raise ValueError("application_url is required for the Playwright docx flow")

        suffix = Path(file_name).suffix or ".docx"
        stem = Path(file_name).stem

        # INITIALIZE orchestrator state cache for status polling BEFORE workflow starts
        # This is critical - frontend needs this to find the session
        orchestrator_states[session_id] = {
            "status": "running",
            "agents": {
                "ui_reader": {"status": "idle"},
                "generator": {"status": "idle"},
                "script_evaluator": {"status": "idle"},
                "healer": {"status": "idle"},
                "reporter": {"status": "idle"},
            },
            "start_time": __import__("datetime").datetime.now().isoformat(),
            # Initialize metrics to 0 (will be updated by reporter agent callback)
            "total_tests_executed": 0,
            "tests_passed": 0,
            "tests_failed": 0,
            "tests_healed": 0,
        }
        log.info(f"INITIALIZED orchestrator_states for Playwright session {session_id}")

        tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix=f"{stem}_")
        with os.fdopen(tmp_fd, "wb") as f:
            f.write(file_buffer)
        log.info(f"Saved uploaded docx to temp path: {tmp_path}")

        # Pass session_id and orchestrator_states to the main flow setup
        from services.playwright_docx_flow.main import setup_status_callback_with_cache
        setup_status_callback_with_cache(workflow_state, session_id, orchestrator_states)

        result = await run_playwright_docx_flow(
            tmp_path, 
            application_url, 
            workflow_state,
            auth_username=auth_username,
            auth_password=auth_password
        )

        if result.get("status") != "completed":
            error_msg = result.get("error") or "Playwright docx flow did not complete"
            log.error(f"Playwright docx flow failed: {error_msg}")
            workflow_state.update_status("failed")
            workflow_results[session_id] = {"status": "failed", "error": error_msg}
            await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
            return

        output_dir = result.get("output_dir", "")
        if not output_dir or not os.path.exists(output_dir):
            raise FileNotFoundError(f"Output directory not found at: {output_dir}")

        workflow_state.update_status("completed")
        workflow_state.state["output_dir"] = output_dir
        workflow_state.state["file_name"] = file_name
        workflow_state.state["folder_name"] = stem
        workflow_state._save_state()
        workflow_results[session_id] = {
            "status": "completed",
            "output_dir": output_dir,
            "folder_name": stem,
            "file_name": file_name,
        }
        
        # UPDATE orchestrator state to reflect completion
        if session_id in orchestrator_states:
            orchestrator_states[session_id]["status"] = "completed"
            orchestrator_states[session_id]["agents"]["ui_reader"]["status"] = "completed"
            orchestrator_states[session_id]["agents"]["generator"]["status"] = "completed"
            orchestrator_states[session_id]["agents"]["script_evaluator"]["status"] = "completed"
            orchestrator_states[session_id]["agents"]["healer"]["status"] = "completed"
            orchestrator_states[session_id]["agents"]["reporter"]["status"] = "completed"

            # Populate test counts from final execution_results (aligned with reporter)
            exec_summary = result.get("execution_summary", {})
            execution_results = result.get("execution_results", [])
            healed_tests_list = result.get("healed_tests", [])
            total_tests = len(execution_results) or int(exec_summary.get("total_tests") or 0)
            tests_healed = (
                int(exec_summary["healed_count"])
                if exec_summary.get("healed_count") is not None
                else len(healed_tests_list)
            )
            if execution_results:
                tests_passed, tests_failed, _ = _playwright_execution_counts(execution_results)
            else:
                tests_passed = int(exec_summary.get("passed") or 0)
                tests_failed = int(exec_summary.get("failed") or 0)
            orchestrator_states[session_id]["total_tests_executed"] = total_tests
            orchestrator_states[session_id]["tests_passed"] = tests_passed
            orchestrator_states[session_id]["tests_failed"] = tests_failed
            orchestrator_states[session_id]["tests_healed"] = tests_healed
            orchestrator_states[session_id]["execution_results"] = execution_results
            orchestrator_states[session_id]["healed_tests"] = healed_tests_list
            log.info(f"Updated orchestrator_states to completed for {session_id}: total={total_tests}, passed={tests_passed}, failed={tests_failed}, healed={tests_healed}")
        
        log.info(f"Playwright docx workflow {session_id} completed — Output folder: {output_dir}")

    except Exception as e:
        log.error(f"Error in Playwright docx background workflow: {e}", exc_info=True)
        workflow_state.update_status("failed")
        workflow_results[session_id] = {"status": "failed", "error": str(e)}
        
        # UPDATE orchestrator state to reflect failure
        if session_id in orchestrator_states:
            orchestrator_states[session_id]["status"] = "failed"
            log.info(f"Updated orchestrator_states to failed for {session_id}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


async def _run_swagger_docx_background(
    initial_state: dict,
    session_id: str,
    file_name: str,
    workflow_state: WorkflowState,
):
    """Run the Swagger + manual test case flow using LLM-powered agentic agents and update workflow state for UI progress."""
    # CRITICAL: Use framework parameter to decide workflow, overriding env variables
    framework = initial_state.get("framework", "swagger")
    
    # DEBUG: Log the framework selection
    log.info("\n" + "="*80)
    log.info(f"_run_swagger_docx_background FRAMEWORK SELECTION:")
    log.info(f"  framework value: '{framework}'")
    log.info(f"  framework type: {type(framework)}")
    log.info(f"  framework == 'jmeter': {framework == 'jmeter'}")
    log.info(f"  framework == 'jmeter_har': {framework == 'jmeter_har'}")
    log.info(f"  framework == 'jmeter_manual': {framework == 'jmeter_manual'}")
    log.info(f"  framework == 'cypress_api': {framework == 'cypress_api'}")
    log.info(f"  initial_state.keys(): {list(initial_state.keys())}")
    log.info("="*80 + "\n")
    
    # Framework-based workflow selection (overrides USE_JMETER_GENERATOR env var)
    if framework == "jmeter":
        use_jmeter_generator = True
        log.info("=" * 80)
        log.info("JMETER WORKFLOW ENABLED (framework='jmeter')")
        log.info("Using: swagger_agentic_orchestrator_jmeter.py → JMeter Generator")
        log.info("=" * 80)
        from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_orchestrator_jmeter import (
            run_jmeter_workflow as run_workflow,
            set_status_callback,
        )
    elif framework == "jmeter_har":
        use_jmeter_generator = True
        log.info("=" * 80)
        log.info("JMETER HAR WORKFLOW ENABLED (framework='jmeter_har')")
        log.info("Using: swagger_agentic_orchestrator_jmeter_har.py → HAR-based JMeter Generator")
        log.info("=" * 80)
        log.info("[CALLBACK_SETUP] Importing set_status_callback from jmeter_har orchestrator")
        from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_orchestrator_jmeter_har import (
            run_jmeter_har_workflow as run_workflow,
            set_status_callback,
        )
        log.info(f"[CALLBACK_SETUP] Import successful - set_status_callback is: {set_status_callback}")
    elif framework == "jmeter_manual":
        use_jmeter_generator = True
        log.info("=" * 80)
        log.info("JMETER MANUAL WORKFLOW ENABLED (framework='jmeter_manual')")
        log.info("Using: swagger_agentic_orchestrator_jmeter_manual.py → DOCX steps to HAR + JMeter")
        log.info("=" * 80)
        from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_orchestrator_jmeter_manual import (
            run_jmeter_manual_workflow as run_workflow,
            set_status_callback,
        )
    elif framework == "cypress_api":
        use_jmeter_generator = False
        log.info("=" * 80)
        log.info("CYPRESS API WORKFLOW ENABLED (framework='cypress_api')")
        log.info("Using: cypress_api_orchestrator.py -> Cypress API 5-agent flow")
        log.info("=" * 80)
        from services.CypressAPI_flow.cypress_api_orchestrator import (
            run_cypress_api_workflow as run_workflow,
            set_status_callback,
        )
    else:
        use_jmeter_generator = False
        log.info("=" * 80)
        log.info(f"PLAYWRIGHT WORKFLOW ENABLED (framework='{framework}')")
        log.info("Using: swagger_agentic_orchestrator.py → Playwright Generator")
        log.info("=" * 80)
        from services.playwright_docx_flow.swagger_api_flow.swagger_agentic_orchestrator import (
            run_swagger_agentic_workflow as run_workflow,
            set_status_callback,
        )
    
    from services.playwright_docx_flow.utils.zip_utils import create_zip

    tmp_path: Optional[str] = None
    try:
        framework = initial_state.get("framework", "swagger")
        swagger_uri: str = (initial_state.get("swagger_uri") or "").strip()
        
        # Keep DOCX-only compatibility for API workflows; JMeter Swagger mode still requires swagger_uri.
        if framework == "jmeter" and not swagger_uri:
            raise ValueError("swagger_uri is required for the JMeter Swagger workflow")
        if framework in ("swagger", "swagger_api", "swagger_playwright", "cypress_api") and not swagger_uri:
            log.info("No swagger_uri provided; running API workflow in DOCX-only mode")

        file_buffer: bytes = initial_state.get("document_file") or b""
        suffix = Path(file_name).suffix or ".docx"
        stem = Path(file_name).stem

        if file_buffer:
            tmp_fd, tmp_path = tempfile.mkstemp(suffix=suffix, prefix=f"{stem}_")
            with os.fdopen(tmp_fd, "wb") as f:
                f.write(file_buffer)
            log.info(f"Saved uploaded docx to temp path: {tmp_path}")
        else:
            tmp_path = ""

        # CYPRESS: Use cleaner numbered structure; SWAGGER: Use session-based structure
        if framework == "cypress_api":
            # For Cypress, organize by document name with auto-numbered runs
            cypress_base = _artifacts_base_dir() / "cypress" / stem
            cypress_base.mkdir(parents=True, exist_ok=True)
            
            # Find next run number
            run_number = 1
            existing_runs = [d for d in cypress_base.iterdir() if d.is_dir() and d.name.isdigit()]
            if existing_runs:
                run_number = max(int(d.name) for d in existing_runs) + 1
            
            output_dir = cypress_base / str(run_number)
            log.info(f"CYPRESS Output structure: {stem}/{run_number}/")
        else:
            # For other frameworks, keep old swagger_behavior structure
            output_dir = _artifacts_base_dir() / "swagger_behavior" / session_id
        
        output_dir = output_dir.resolve()  # Convert to absolute path
        log.info(f"Output directory (absolute): {output_dir}")
        
        # CLEANUP: Delete old output folder to keep only latest run (non-Cypress only)
        if framework != "cypress_api" and output_dir.exists():
            try:
                import shutil
                shutil.rmtree(output_dir)
                log.info(f"Cleaned up old Swagger behavior folder: {output_dir}")
            except Exception as e:
                log.warning(f"Could not delete old folder {output_dir}: {e}")
        # output_dir.mkdir(parents=True, exist_ok=True)  # DISABLED: Reporter will create this

        # INITIALIZE orchestrator state cache for status polling BEFORE workflow starts
        orchestrator_states[session_id] = {
            "status": "running",
            "agents": {},
            "start_time": __import__("datetime").datetime.now().isoformat(),
        }
        log.info(f"Initialized orchestrator state cache for session {session_id}")

        # Setup status callback for UI progress tracking
        def _cb(agent_name: str, event: str, output: Optional[dict] = None):
            print(f"\n{'='*80}")
            print(f"[UI_CALLBACK] ENTERED - agent={agent_name}, event={event}")
            print(f"[UI_CALLBACK] session_id={session_id}")
            print(f"[UI_CALLBACK] workflow_state exists: {workflow_state is not None}")
            print(f"{'='*80}\n")
            
            try:
                log.info(f"[UI_CALLBACK] agent={agent_name}, event={event}")
                
                if event == "start":
                    log.info(f"[UI_CALLBACK] Agent {agent_name} STARTED - calling start_agent_execution")
                    if not hasattr(workflow_state, 'start_agent_execution'):
                        log.error(f"[UI_CALLBACK] ERROR: workflow_state missing start_agent_execution method!")
                        return
                    workflow_state.start_agent_execution(agent_name)
                    log.info(f"[UI_CALLBACK] start_agent_execution completed for {agent_name}")

                    
                elif event == "complete":
                    log.info(f"[UI_CALLBACK] Agent {agent_name} COMPLETED with output keys: {list((output or {}).keys())}")
                    if not hasattr(workflow_state, 'update_agent_output'):
                        log.error(f"[UI_CALLBACK] ERROR: workflow_state missing update_agent_output method!")
                        return
                    workflow_state.update_agent_output(agent_name, output or {})
                    log.info(f"[UI_CALLBACK] update_agent_output completed for {agent_name}")
                    
                elif event == "failed":
                    error_msg = (output or {}).get("error", "Unknown error") if output else "Unknown error"
                    log.error(f"[UI_CALLBACK] Agent {agent_name} FAILED: {error_msg}")
                    if not hasattr(workflow_state, 'mark_agent_failed'):
                        log.error(f"[UI_CALLBACK] ERROR: workflow_state missing mark_agent_failed method!")
                        return
                    workflow_state.mark_agent_failed(agent_name, error_msg)
                    log.info(f"[UI_CALLBACK] mark_agent_failed completed for {agent_name}")

                    
                else:
                    log.warning(f"[UI_CALLBACK] Unknown event type: {event}")
                
                # Cache current state in memory for status polling (even if disk writes disabled)
                if session_id in orchestrator_states:
                    # Update the cached state with current workflow_state info
                    agents_data = workflow_state.state.get("agents", {})
                    log.info(f"[UI_CALLBACK] Updating orchestrator_states for {session_id}")
                    log.info(f"[UI_CALLBACK] workflow_state.state.agents keys: {list(agents_data.keys())}")
                    log.info(f"[UI_CALLBACK] Agent {agent_name} data: {agents_data.get(agent_name, 'NOT FOUND')}")
                    orchestrator_states[session_id]["agents"] = agents_data
                    orchestrator_states[session_id]["last_update"] = __import__("datetime").datetime.now().isoformat()
                    log.info(f"[UI_CALLBACK] Cache updated - orchestrator_states[agents] now has {len(agents_data)} agents")
                else:
                    log.error(f"[UI_CALLBACK] session_id {session_id} NOT in orchestrator_states cache!")
                    
            except Exception as e:
                log.error(f"[UI_CALLBACK] EXCEPTION in status callback for {agent_name}/{event}: {e}", exc_info=True)

        log.info(f"[CALLBACK_SETUP] About to call set_status_callback with _cb function")
        log.info(f"[CALLBACK_SETUP] _cb function is: {_cb}")
        set_status_callback(_cb)
        log.info(f"[CALLBACK_SETUP] set_status_callback(_cb) completed successfully!")

        application_url_val = initial_state.get("application_url") or ""
        email_val = initial_state.get("email") or ""

        if framework == "cypress_api" and not str(application_url_val).strip() and tmp_path:
            docx_base = _extract_base_url_from_docx(tmp_path)
            if docx_base:
                application_url_val = docx_base
                log.info(f"Cypress base URL extracted from DOCX: {application_url_val}")
        
        log.info(f"CRITICAL: URL from initial_state")
        log.info(f"   application_url_val = '{application_url_val}' (empty: {not application_url_val})")
        log.info(f"   swagger_uri = '{swagger_uri}'")
        log.info(f"   swagger_uri domain: {swagger_uri.split('/')[2] if '://' in swagger_uri else 'N/A'}")
        
        # Run agentic workflow (Playwright, JMeter, or JMeter HAR based on framework)
        if framework == "jmeter_har":
            # HAR workflow uses different parameters
            har_file_path = initial_state.get("har_file_path", "")
            if not har_file_path or not os.path.exists(har_file_path):
                # Fallback: recover HAR file from session folder if state propagation missed it.
                har_dir = _artifacts_base_dir() / "swagger_workflows" / session_id / "har_files"
                har_candidates = []
                if har_dir.exists():
                    try:
                        har_candidates = sorted(
                            har_dir.glob("*.har"),
                            key=lambda p: p.stat().st_mtime,
                            reverse=True,
                        )
                    except Exception:
                        har_candidates = []
                if har_candidates:
                    har_file_path = str(har_candidates[0])
                    log.warning(f"Recovered missing HAR file path from session folder: {har_file_path}")
                else:
                    raise ValueError("HAR file path is missing or invalid for jmeter_har workflow")
            log.info(f"Running HAR workflow with HAR file: {har_file_path}")
            result = await run_workflow(
                har_file_path=har_file_path,
                output_dir=str(output_dir),
                email=email_val,
                session_id=session_id,
            )
        elif framework == "jmeter_manual":
            # Manual Perf workflow uses uploaded DOCX and generates HAR first
            result = await run_workflow(
                docx_path=tmp_path or "",
                output_dir=str(output_dir),
                email=email_val,
                session_id=session_id,
            )
        else:
            # Standard Swagger or Playwright workflow
            result = await run_workflow(
                swagger_uri=swagger_uri,
                docx_path=tmp_path or "",
                output_dir=str(output_dir),
                base_url=application_url_val,
                email=email_val,
                session_id=session_id,
            )

        # Handle JMeter vs Playwright workflow results differently
        if use_jmeter_generator:
            # JMeter workflow returns full execution results (jmx + jtl + performance analysis)
            # Supports both regular jmeter and jmeter_har workflows
            if result.get("status") not in ("jmeter_generation_complete", "jmeter_workflow_complete", "jmeter_har_workflow_complete", "jmeter_manual_workflow_complete"):
                error_msg = result.get("error_message") or result.get("error") or "JMeter workflow did not complete"
                log.error(f"JMeter workflow failed: {error_msg}")
                workflow_state.update_status("failed")
                workflow_results[session_id] = {"status": "failed", "error": error_msg}
                return
            
            # JMeter workflow complete - store all workflow data
            jmx_file = result.get("jmx_file", "")
            jmx_filename = result.get("jmx_filename", "")
            enhanced_jmx_file = result.get("enhanced_jmx_file", "")
            enhanced_jmx_filename = result.get("enhanced_jmx_filename", "")
            test_count = result.get("test_count", 0)
            bodies_generated = result.get("bodies_generated", 0)
            
            # Execution results (if workflow included executor + reporter)
            jtl_file = result.get("jtl_file", "")
            jtl_filename = result.get("jtl_filename", "")
            html_report_dir = result.get("html_report_dir", "")
            performance_metrics = result.get("performance_metrics", {})
            bottlenecks = result.get("bottlenecks", [])
            insights = result.get("insights", [])
            analysis_report = result.get("analysis_report", "")
            
            log.info(f"JMeter workflow completed successfully:")
            log.info(f"  - Base JMX file: {jmx_file}")
            log.info(f"  - Modified JMX file: {enhanced_jmx_file}")
            log.info(f"  - Test count: {test_count}")
            log.info(f"  - Request bodies generated: {bodies_generated}")
            if jtl_file:
                log.info(f"  - JTL results file: {jtl_file}")
                log.info(f"  - HTML report: {html_report_dir}")
                log.info(f"  - Performance metrics: {bool(performance_metrics)}")
            
            # Store result for UI
            workflow_results[session_id] = {
                "status": "completed",
                "workflow_type": "jmeter",
                "output_dir": str(output_dir),  # CRITICAL: For download functionality
                "folder_name": f"jmeter_performance_test_{session_id[:8]}",
                "jmx_file": jmx_file,
                "jmx_filename": jmx_filename,
                "enhanced_jmx_file": enhanced_jmx_file,
                "enhanced_jmx_filename": enhanced_jmx_filename,
                "test_count": test_count,
                "bodies_generated": bodies_generated,
                "jtl_file": jtl_file,
                "jtl_filename": jtl_filename,
                "html_report_dir": html_report_dir,
                "performance_metrics": performance_metrics,
                "bottlenecks": bottlenecks,
                "insights": insights,
                "analysis_report": analysis_report,
                "message": f"JMeter test scripts generated: {test_count} tests, {bodies_generated} request bodies auto-generated",
            }
            
            # CRITICAL: Update orchestrator_states cache with JMeter fields for status polling AND download
            if session_id in orchestrator_states:
                orchestrator_states[session_id].update({
                    "status": "completed",
                    "output_dir": str(output_dir),  # CRITICAL: For download functionality
                    "jmx_file": jmx_file,
                    "jmx_filename": jmx_filename,
                    "enhanced_jmx_file": enhanced_jmx_file,
                    "enhanced_jmx_filename": enhanced_jmx_filename,
                    "test_count": test_count,
                    "bodies_generated": bodies_generated,
                    "jtl_file": jtl_file,
                    "jtl_filename": jtl_filename,
                    "html_report_dir": html_report_dir,
                    "performance_metrics": performance_metrics,
                    "bottlenecks": bottlenecks,
                    "insights": insights,
                    "analysis_report": analysis_report,
                    "end_time": __import__("datetime").datetime.now().isoformat(),
                })
                log.info(f"Updated orchestrator_states cache with JMeter results for session {session_id}")
            
            # Persist output + JMeter summary on disk so /status (disk_cache) matches UI contract
            # after orchestrator_states is gone; agent outputs alone omit root-level jtl_file.
            workflow_state.state["output_dir"] = str(output_dir)
            workflow_state.state["jtl_file"] = jtl_file
            workflow_state.state["jtl_filename"] = jtl_filename
            workflow_state.state["html_report_dir"] = html_report_dir
            workflow_state.state["performance_metrics"] = performance_metrics
            workflow_state.state["bottlenecks"] = bottlenecks
            workflow_state.state["insights"] = insights
            workflow_state.state["analysis_report"] = analysis_report
            workflow_state.state["test_count"] = test_count
            workflow_state.update_status("completed")
            
            log.info(f"JMeter workflow result stored for session {session_id}")
            return
        
        # PLAYWRIGHT WORKFLOW HANDLING (original code)
        if result.get("status") != "completed":
            error_msg = result.get("error_message") or result.get("error") or "Swagger API workflow did not complete"
            log.error(f"Swagger API agentic workflow failed: {error_msg}")
            workflow_state.update_status("failed")
            workflow_results[session_id] = {"status": "failed", "error": error_msg}
            return

        # Extract metrics from workflow_state (single source of truth)
        # Read actual execution results and healed tests from state
        execution_results = result.get("execution_results", [])
        healed_tests_list = result.get("healed_tests", [])
        permanent_failures = result.get("permanent_failures", [])
        
        total_tests = len(execution_results)
        tests_healed = len(healed_tests_list)
        tests_permanent_failed = len(permanent_failures)
        tests_passed, tests_failed, _tests_skipped = _playwright_execution_counts(
            execution_results
        )
        
        log.info(f"METRICS FROM STATE (Source of Truth):")
        log.info(f"  - execution_results: {total_tests} tests")
        log.info(f"  - healed_tests: {tests_healed} tests")
        log.info(f"  - permanent_failures: {tests_permanent_failed} tests")
        log.info(f"  ➜ Final: {total_tests} total, {tests_passed} passed, {tests_failed} failed (includes {tests_healed} healed)")
        
        # Write metrics to disk for verification
        # Keep Cypress in the exact executor output folder to avoid run-number drift.
        original_output_dir = result.get("output_dir", "")
        if framework == "cypress_api" and original_output_dir:
            artifacts_path = str(Path(original_output_dir).resolve())
        else:
            artifacts_path = str((_artifacts_base_dir() / "swagger_workflows" / session_id).resolve())
        try:
            metrics_file = os.path.join(artifacts_path, "final_metrics.json")
            metrics_data = {
                "total_tests": total_tests,
                "passed": tests_passed,
                "healed": tests_healed,
                "failed": tests_failed,
                "permanent_failures": tests_permanent_failed,
                "pass_rate": (tests_passed / total_tests * 100) if total_tests > 0 else 0,
                "execution_results_count": len(execution_results),
                "healed_tests_count": len(healed_tests_list),
                "permanent_failures_count": len(permanent_failures)
            }
            os.makedirs(artifacts_path, exist_ok=True)
            with open(metrics_file, 'w') as f:
                json.dump(metrics_data, f, indent=2)
            log.info(f"Metrics written to disk: {metrics_file}")
        except Exception as e:
            log.warning(f"Failed to write metrics to disk: {e}")

        # STORE OUTPUT FOLDER (no ZIP, just folders)
        log.info("Organizing test files in output folder...")
        import json as json_lib
        
        # CRITICAL: Save ORIGINAL orchestrator output_dir (where executor/reporter saved files)
        # This is needed for ZIP download to find the actual files
        log.info(f"CRITICAL: Saved original orchestrator output_dir for ZIP: {original_output_dir}")
        
        # Create support folders in ORIGINAL output_dir for ZIP
        try:
            if original_output_dir and os.path.isdir(original_output_dir):
                orig_path = Path(original_output_dir)
                # Create support folders AND add .gitkeep files so they appear in ZIP
                support_folders = ["config", "docs", "scripts", "utils"]
                for folder in support_folders:
                    folder_path = orig_path / folder
                    folder_path.mkdir(exist_ok=True)
                    # Add .gitkeep file so folder appears in ZIP
                    (folder_path / ".gitkeep").write_text("")
                log.info(f"✓ Created support folders with .gitkeep: {', '.join(support_folders)}/")
        except Exception as e:
            log.warning(f"Could not create support folders in original output_dir: {e}")
        
        # Use document name as base folder
        base_folder = stem  # From the uploaded document name
        
        # Create output directory on disk (for display/reference)
        # For Cypress, this must be the same folder used by the executor.
        if framework == "cypress_api" and original_output_dir:
            output_folder = Path(original_output_dir)
        else:
            output_folder = _artifacts_base_dir() / "swagger_workflows" / session_id / base_folder
        output_folder = output_folder.resolve()
        
        # CLEANUP: Delete old folder to keep only latest run
        # Do not clean Cypress output folder because it's the active run folder.
        if framework != "cypress_api" and output_folder.exists():
            try:
                import shutil
                shutil.rmtree(output_folder)
                log.info(f"Cleaned up old Swagger workflows folder: {output_folder}")
            except Exception as e:
                log.warning(f"Could not delete old folder {output_folder}: {e}")
        
        output_folder.mkdir(parents=True, exist_ok=True)
        
        # Store files directly in folders
        try:
            # Create folder structure
            (output_folder / "tests").mkdir(exist_ok=True)
            (output_folder / "test-results").mkdir(exist_ok=True)
            (output_folder / "reports").mkdir(exist_ok=True)
            # Add support folders with .gitkeep so they appear in ZIP
            support_folders = ["config", "docs", "scripts", "utils"]
            for folder in support_folders:
                folder_path = output_folder / folder
                folder_path.mkdir(exist_ok=True)
                (folder_path / ".gitkeep").write_text("")
            log.info(f"Created folder structure: tests/, test-results/, reports/, config/, docs/, scripts/, utils/")
            
            is_cypress_api = framework == "cypress_api"

            # Add test scripts from healer result (or generator if no healer)
            test_code = result.get("healed_tests_code") or result.get("generated_tests_code", "")
            if test_code:
                if is_cypress_api:
                                        # Preserve Cypress layout expected by generator config (cypress/e2e/**/*.cy.js)
                                        fallback_spec_dir = output_folder / "cypress" / "e2e"
                                        fallback_spec_dir.mkdir(parents=True, exist_ok=True)
                                        test_file = fallback_spec_dir / "api.cy.js"
                                        # Avoid overwriting generator output when present.
                                        if not test_file.exists():
                                                test_file.write_text(test_code, encoding="utf-8")
                                                log.info("Added cypress/e2e/api.cy.js")
                else:
                    test_file = output_folder / "tests" / "api.spec.ts"
                    test_file.write_text(test_code, encoding="utf-8")
                    log.info("Added tests/api.spec.ts")

            if is_cypress_api:
                                # Preserve generator-produced Cypress config/package for Allure plugin wiring.
                                cypress_config_file = output_folder / "cypress.config.js"
                                if not cypress_config_file.exists():
                                        cypress_config = """const { defineConfig } = require('cypress');
const allureWriter = require('@shelex/cypress-allure-plugin/writer');

module.exports = defineConfig({
    env: {
        allure: true,
        allureResultsPath: 'allure-results',
    },
    e2e: {
        baseUrl: 'http://localhost',
        specPattern: 'cypress/e2e/**/*.cy.js',
        supportFile: 'cypress/support/e2e.js',
        setupNodeEvents(on, config) {
            allureWriter(on, config);
            return config;
        },
    },
    video: false,
});"""
                                        cypress_config_file.write_text(cypress_config, encoding="utf-8")
                                        log.info("Added fallback cypress.config.js")

                                package_json_file = output_folder / "package.json"
                                if not package_json_file.exists():
                                        package_json_content = {
                                                "name": "cypress-api-tests",
                                                "version": "1.0.0",
                                                "description": "Generated Cypress API tests from Swagger specification",
                                                "scripts": {
                                                        "test": "cypress run --headless",
                                                        "test:open": "cypress open",
                                                        "test:allure": "cypress run --headless --env allure=true,allureResultsPath=allure-results"
                                                },
                                                "devDependencies": {
                                                        "@shelex/cypress-allure-plugin": "^2.41.2",
                                                        "allure-commandline": "^2.34.1",
                                                        "cypress": "^13.17.0"
                                                },
                                                "keywords": ["cypress", "api-testing", "swagger"],
                                                "author": "AssureAlpha",
                                                "license": "MIT"
                                        }
                                        package_json_file.write_text(json_lib.dumps(package_json_content, indent=2), encoding="utf-8")
                                        log.info("Added fallback package.json for Cypress API flow")
            else:
                # Add playwright config
                playwright_config = """import { defineConfig, devices } from '@playwright/test';

export default defineConfig({
  testDir: './tests',
  testMatch: '**/*.spec.ts',
  timeout: 30000,
  reporters: [['json', { outputFile: 'playwright-results.json' }]],
  use: {
    baseURL: 'http://localhost',
    ignoreHTTPSErrors: true,
    screenshot: 'on',
    video: 'on',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] }}],
});"""
                (output_folder / "playwright.config.ts").write_text(playwright_config, encoding="utf-8")
                log.info("Added playwright.config.ts")

                # Add package.json with proper structure
                package_json_content = {
                    "name": "swagger-api-tests",
                    "version": "1.0.0",
                    "description": "Generated Playwright API tests from Swagger specification",
                    "scripts": {
                        "test": "playwright test",
                        "test:ui": "playwright test --ui",
                        "test:debug": "playwright test --debug"
                    },
                    "devDependencies": {
                        "@playwright/test": "^1.40.0"
                    },
                    "keywords": ["playwright", "api-testing", "swagger"],
                    "author": "AssureAlpha",
                    "license": "MIT"
                }
                (output_folder / "package.json").write_text(json_lib.dumps(package_json_content, indent=2), encoding="utf-8")
                log.info("Added package.json")
            
            # Add package-lock.json (empty structure)
            package_lock_path = output_folder / "package-lock.json"
            if not (is_cypress_api and package_lock_path.exists()):
                package_lock_content = {
                    "name": "cypress-api-tests" if is_cypress_api else "swagger-api-tests",
                    "version": "1.0.0",
                    "lockfileVersion": 3,
                    "requires": True,
                    "packages": {
                        "": {
                            "name": "cypress-api-tests" if is_cypress_api else "swagger-api-tests",
                            "version": "1.0.0",
                            "devDependencies": {
                                "@shelex/cypress-allure-plugin": "^2.41.2",
                                "allure-commandline": "^2.34.1",
                                "cypress": "^13.17.0"
                            } if is_cypress_api else {
                                "@playwright/test": "^1.40.0"
                            }
                        }
                    }
                }
                package_lock_path.write_text(json_lib.dumps(package_lock_content, indent=2), encoding="utf-8")
                log.info("Added package-lock.json")
            
            # Add tsconfig only for Playwright TypeScript output
            if not is_cypress_api:
                tsconfig = {
                    "compilerOptions": {
                        "target": "ES2020",
                        "module": "commonjs",
                        "lib": ["ES2020"],
                        "outDir": "./dist",
                        "rootDir": "./",
                        "strict": True,
                        "esModuleInterop": True,
                        "skipLibCheck": True,
                        "forceConsistentCasingInFileNames": True
                    }
                }
                (output_folder / "tsconfig.json").write_text(json_lib.dumps(tsconfig, indent=2), encoding="utf-8")
                log.info("Added tsconfig.json")
            
            # Add .gitignore
            gitignore_content = """node_modules/
dist/
.env
.env.local
cypress-results.json
playwright-results.json
test-results/
*.log
"""
            (output_folder / ".gitignore").write_text(gitignore_content, encoding="utf-8")
            log.info(f"Added .gitignore")
            
            # Add execution_report.json with test metrics
            execution_report = {
                "summary": {
                    "total_tests": total_tests,
                    "passed": tests_passed,
                    "failed": tests_failed,
                    "healed": tests_healed,
                    "execution_status": result.get("status", "completed")
                },
                "agents": result.get("agents", {}),
                "generation_timestamp": result.get("timestamp", ""),
                "swagger_uri": swagger_uri
            }
            (output_folder / "execution_report.json").write_text(json_lib.dumps(execution_report, indent=2), encoding="utf-8")
            log.info(f"Added execution_report.json")
            
            # Add HTML report in reports folder
            html_content = result.get("html_report_content", "")
            json_content = result.get("json_summary_content", "")
            csv_content = result.get("csv_content", "")
            
            log.debug(f"HTML: {len(html_content)}b, JSON: {len(json_content)}b, CSV: {len(csv_content)}b")
            
            if html_content:
                (output_folder / "reports" / "report.html").write_text(html_content, encoding="utf-8")
                log.info(f"Added reports/report.html ({len(html_content)} bytes)")
            else:
                log.error("Reporter failed to generate HTML content")
                raise Exception("Reporter failed to generate HTML content")
            
            # Add summary.json
            json_content = result.get("json_summary_content", "")
            if json_content:
                (output_folder / "summary.json").write_text(json_content, encoding="utf-8")
                log.info(f"Added summary.json")
            
            # Add results CSV
            csv_content = result.get("csv_content", "")
            if csv_content:
                (output_folder / "results.csv").write_text(csv_content, encoding="utf-8")
                log.info(f"Added results.csv")
            
            # Add README
            readme_content = f"""# {base_folder}

## Overview
This folder contains generated {"Cypress" if is_cypress_api else "Playwright"} API tests based on the Swagger specification.

## Structure
- **tests/**: Contains the generated test specifications
- **reports/**: Contains test execution reports
- **test-results/**: Contains raw test results
- **execution_report.json**: Summary of test execution
- **package.json**: NPM dependencies and scripts
{'- **cypress.config.js**: Cypress configuration' if is_cypress_api else '- **playwright.config.ts**: Playwright configuration'}

## Setup & Execution

1. Install dependencies:
   ```bash
   npm install
   ```

2. Run tests:
   ```bash
   npm test
   ```

3. View results:
   - Open `reports/report.html` in your browser for the detailed report
   - Check `execution_report.json` for structured test metrics

## Generated Configuration
- **Swagger URI**: {swagger_uri}
- **Base URL**: {application_url_val or 'from Swagger spec'}

## Notes
- Tests are generated from Swagger/OpenAPI specification
- Ensure the API server is running before executing tests
- Modify `.env` file if you need to override the base URL
"""
            (output_folder / "README.md").write_text(readme_content, encoding="utf-8")
            log.info(f"Added README.md")
            
            log.info(f"Output folder created: {output_folder}")
            
        except Exception as e:
            log.error(f"Error creating output folder: {e}", exc_info=True)
            workflow_state.update_status("failed")
            workflow_results[session_id] = {"status": "failed", "error": f"Failed to create output: {str(e)}"}
            return

        workflow_state.update_status("completed")
        workflow_state.state["output_dir"] = original_output_dir  # CRITICAL: Use original for ZIP
        workflow_state.state["organized_folder"] = str(output_folder)  # Separate path for reference
        workflow_state._save_state()
        
        # Store final orchestrator state in memory cache for status polling
        # IMPORTANT: Use workflow_state.agents which has proper status structure, not result.agents
        final_agents = workflow_state.state.get("agents", {})
        
        # Extract test_results_dir from executor result or use output_folder
        test_results_dir = result.get("test_results_dir") or str(output_folder)
        
        if session_id in orchestrator_states:
            orchestrator_states[session_id].update({
                "status": "completed",
                "final_state": result,
                "agents": final_agents,  # Use properly-formatted agents from workflow_state
                "html_report": result.get("html_report_content", ""),
                "json_summary": result.get("json_summary_content", ""),
                "csv_content": result.get("csv_content", ""),
                "total_tests_executed": total_tests,
                "tests_passed": tests_passed,
                "tests_failed": tests_failed,
                "tests_healed": tests_healed,
                "test_results_dir": test_results_dir,  # Directory where test results are stored
                "end_time": __import__("datetime").datetime.now().isoformat(),
            })
        else:
            orchestrator_states[session_id] = {
                "status": "completed",
                "final_state": result,
                "agents": final_agents,  # Use properly-formatted agents from workflow_state
                "html_report": result.get("html_report_content", ""),
                "json_summary": result.get("json_summary_content", ""),
                "csv_content": result.get("csv_content", ""),
                "total_tests_executed": total_tests,
                "tests_passed": tests_passed,
                "tests_failed": tests_failed,
                "tests_healed": tests_healed,
                "test_results_dir": test_results_dir,  # Directory where test results are stored
            }
        log.info(f"Cached final state: {total_tests} total, {tests_passed} passed, {tests_failed} failed, {tests_healed} healed")
        log.info(f"Final agents in cache: {list(final_agents.keys())} with statuses: {[(k, v.get('status', 'unknown')) for k, v in final_agents.items()]}")
        
        # Store output folder path - use ORIGINAL orchestrator output_dir for ZIP
        workflow_results[session_id] = {
            "status": "completed",
            "output_dir": original_output_dir,  # CRITICAL: Use original from orchestrator (where files are)
            "folder_name": base_folder,
            "organized_folder": str(output_folder),  # For reference/display
        }
        log.info(f"Swagger API workflow {session_id} completed")
        log.info(f"  ZIP will use: {original_output_dir}")
        log.info(f"  Display folder: {output_folder}")

    except Exception as e:
        log.error(f"Error in Swagger API background workflow: {e}", exc_info=True)
        workflow_state.update_status("failed")
        workflow_results[session_id] = {"status": "failed", "error": str(e)}
        await ws_mgr.send(session_id, json.dumps(workflow_state.get_full_status_payload()))
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


@router.post("/start")
async def start_workflow(
    request: Request,
    background_tasks: BackgroundTasks,
    document: UploadFile = File(...),
    framework_structure_zip: Optional[UploadFile] = File(None),
    application_url: Optional[str] = Form(None),
    swagger_uri: Optional[str] = Form(None),
    repo_url: Optional[str] = Form(None),
    repo_token: Optional[str] = Form(None),
    auth_username: Optional[str] = Form(None),
    auth_password: Optional[str] = Form(None),
    framework: str = Form(...),
    include_swagger_ops: Optional[bool] = Form(False),
    email: str = Form(...),
    session_id: Optional[str] = Form(None),
    bdd_mode: Optional[bool] = Form(False),
    har_file: Optional[UploadFile] = File(None),
):
    try:
        log.info("Workflow start API called")
        log.info(f"application_url='{application_url}', swagger_uri='{swagger_uri}', framework='{framework}'")

        username = _require_owner(request, email, email)
        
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
        swagger_uri_value = (
            swagger_uri.strip()
            if swagger_uri and swagger_uri.strip()
            else None
        )

        if framework == "jmeter" and not swagger_uri_value:
            raise HTTPException(
                status_code=400,
                detail="swagger_uri is required for JMeter Swagger workflow",
            )
        
        # HAR file handling for jmeter_har framework
        har_file_path = None
        state_storage_scope = "cypress/.workflow_states" if framework == "cypress_api" else "workflows"
        if framework == "jmeter_har":
            if not har_file:
                raise HTTPException(
                    status_code=400,
                    detail="har_file is required for HAR-based JMeter workflow",
                )
            # Save HAR file temporarily
            har_buffer = await har_file.read()
            workflow_state = (
                WorkflowState(username, session_id, storage_scope=state_storage_scope)
                if session_id
                else WorkflowState(username, storage_scope=state_storage_scope)
            )
            session_id = workflow_state.session_id
            har_dir = _artifacts_base_dir() / "swagger_workflows" / session_id / "har_files"
            har_dir.mkdir(parents=True, exist_ok=True)
            har_file_path = har_dir / (har_file.filename or "test.har")
            with open(har_file_path, "wb") as f:
                f.write(har_buffer)
            log.info(f"HAR file saved to: {har_file_path}")
        if session_id:
            workflow_state = WorkflowState(username, session_id, storage_scope=state_storage_scope)
        else:
            workflow_state = WorkflowState(username, storage_scope=state_storage_scope)
        session_id = workflow_state.session_id
        
        workflow_state.state["framework"] = framework
        workflow_state.state["file_name"] = file_name
        workflow_state._save_state()
        
        document_file_base64 = base64.b64encode(file_buffer).decode("utf-8")
        initial_state = {
            "document_file": file_buffer,
            "document_file_base64": document_file_base64,
            "file_name": file_name,
            "framework_structure_zip": framework_zip_buffer,
            "application_url": application_url_value,
            "swagger_uri": swagger_uri_value,
            "repo_url": repo_url.strip() if repo_url and repo_url.strip() else None,
            "repo_token": repo_token.strip() if repo_token and repo_token.strip() else None,
            "include_swagger_ops": include_swagger_ops,
            "auth_username": auth_username,
            "auth_password": auth_password,
            "framework": framework,
            "email": username,
            "bdd_mode": bdd_mode,
            "workflow_state": workflow_state,
            "session_id": session_id,
            "har_file_path": str(har_file_path) if har_file_path else None,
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
        
        log.debug(f"framework in initial_state: '{initial_state.get('framework')}'")
        
        workflow_results[session_id] = {"status": "running"}
        
        background_tasks.add_task(
            run_workflow_background,
            initial_state=initial_state,
            session_id=session_id,
            file_name=file_name,
            workflow_state=workflow_state,
        )
        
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
async def download_workflow_result(request: Request, session_id: str, email: str = Query(...)):
    try:
        log.info(f"Download request for session: {session_id}")
        ws = WorkflowState(email, session_id, create_if_missing=False)
        # Only if not found, and only for Cypress API, check cypress/.workflow_states
        if not ws.state_file.exists():
            # To avoid interfering with other frameworks, only check Cypress location if session_id is a Cypress workflow
            cypress_scope = "cypress/.workflow_states"
            ws_cypress = WorkflowState(email, session_id, create_if_missing=False, storage_scope=cypress_scope)
            if ws_cypress.state_file.exists():
                ws = ws_cypress
            else:
                # No state file found in either location, so this is not a Cypress workflow or does not exist
                raise HTTPException(status_code=404, detail="Workflow session not found")
        ws.reload_state()
        _require_owner(request, email, ws.state.get("email"))
        ws_status = ws.get_status()

        if ws_status == "failed":
            raise HTTPException(status_code=500, detail=ws.state.get("error") or "Workflow failed")
        if ws_status in ("initialized",) or (isinstance(ws_status, str) and ws_status.endswith("_running")):
            log.warning(f"  Workflow still running (status={ws_status})")
            raise HTTPException(status_code=202, detail="Workflow still in progress")

        output_dir = ws.state.get("output_dir", "")
        cached = workflow_results.get(session_id) or {}
        if not output_dir and cached.get("output_dir"):
            output_dir = cached["output_dir"]
            ws.state["output_dir"] = output_dir
        if not ws.state.get("file_name") and cached.get("file_name"):
            ws.state["file_name"] = cached["file_name"]
        if not ws.state.get("folder_name") and cached.get("folder_name"):
            ws.state["folder_name"] = cached["folder_name"]

        safe_zip_name = _resolve_workflow_zip_filename(ws)
        log.info(f"  Output dir from disk state: {output_dir}")
        log.info(f"  Download zip name: {safe_zip_name}")
        
        if not output_dir or not os.path.isdir(output_dir):
            log.error(f"  Output directory validation failed: dir={output_dir}, exists={os.path.isdir(output_dir) if output_dir else False}")
            raise HTTPException(status_code=404, detail="Workflow output folder not found")

        log.info(f"Output folder confirmed: {output_dir}")

        # Create ZIP on-the-fly from folder for download
        import io
        import zipfile
        
        # Define exclusions to prevent nested zips and large dependencies
        EXCLUDED_DIRS = {"node_modules", ".git", "__pycache__", ".cache", "test-results"}
        EXCLUDED_EXTENSIONS = {".zip"}  # Exclude zip files to prevent nested zips
        
        zip_buffer = io.BytesIO()
        try:
            file_count = 0
            # Use \\?\ prefix on Windows to bypass MAX_PATH (260 char) limit
            if os.name == "nt":
                walk_root = "\\\\?\\" + os.path.abspath(output_dir)
            else:
                walk_root = output_dir

            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
                for root, dirs, files in os.walk(walk_root):
                    # Filter out excluded directories in-place
                    dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
                    
                    for file in files:
                        # Skip files with excluded extensions
                        file_ext = os.path.splitext(file)[1]
                        if file_ext in EXCLUDED_EXTENSIONS:
                            log.debug(f"Excluding file from download ZIP: {file}")
                            continue
                        
                        file_path = os.path.join(root, file)
                        # Compute arcname relative to the original output_dir (strip \\?\ prefix)
                        real_root = root
                        if os.name == "nt" and real_root.startswith("\\\\?\\"):
                            real_root = real_root[4:]
                        arcname = os.path.relpath(real_root, output_dir)
                        arcname = os.path.join(arcname, file) if arcname != "." else file
                        try:
                            zf.write(file_path, arcname=arcname)
                            file_count += 1
                        except Exception as file_err:
                            log.warning(f"Skipping file in ZIP (path too long or inaccessible): {file_err}")
                            continue
                
                # ALSO INCLUDE ALLURE REPORT IF IT EXISTS
                allure_report_dir = _artifacts_base_dir() / "allure-report"
                if allure_report_dir.exists():
                    log.info(f"Including Allure report in ZIP from: {allure_report_dir}")
                    allure_walk_root = "\\\\?\\" + os.path.abspath(str(allure_report_dir)) if os.name == "nt" else str(allure_report_dir)
                    
                    for root, dirs, files in os.walk(allure_walk_root):
                        # Filter out excluded directories
                        dirs[:] = [d for d in dirs if d not in EXCLUDED_DIRS]
                        
                        for file in files:
                            file_ext = os.path.splitext(file)[1]
                            if file_ext in EXCLUDED_EXTENSIONS:
                                continue
                            
                            file_path = os.path.join(root, file)
                            real_root = root
                            if os.name == "nt" and real_root.startswith("\\\\?\\"):
                                real_root = real_root[4:]
                            
                            # Archive under "allure-report/" subfolder in zip
                            rel_path = os.path.relpath(real_root, str(allure_report_dir))
                            arcname = os.path.join("allure-report", rel_path, file) if rel_path != "." else os.path.join("allure-report", file)
                            
                            try:
                                zf.write(file_path, arcname=arcname)
                                file_count += 1
                            except Exception as file_err:
                                log.warning(f"Skipping Allure file in ZIP: {file_err}")
                                continue
            
            # CRITICAL: Must close ZipFile before reading buffer
            zip_data = zip_buffer.getvalue()
            
            if not zip_data or len(zip_data) == 0:
                log.error(f"ZIP buffer is EMPTY! No data to download!")
                raise ValueError("ZIP file is empty - no files were added")
            
            log.info(f"ZIP created: {safe_zip_name} ({len(zip_data)} bytes, {file_count} files)")
            
        except Exception as zip_err:
            log.error(f"Error creating ZIP: {zip_err}", exc_info=True)
            raise HTTPException(status_code=500, detail=f"Failed to create download: {str(zip_err)}")

        log.info(f"ZIP created and ready for download")
        
        response = Response(
            content=zip_data,
            media_type="application/zip",
            headers={
                "Content-Disposition": f'attachment; filename="{safe_zip_name}"',
                "Content-Length": str(len(zip_data)),
                "X-Session-Id": session_id,
                "Cache-Control": "no-store",
            },
        )
        return response
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error in download_workflow_result: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/files/{session_id}")
async def list_workflow_files(request: Request, session_id: str, email: str = Query(...), path: str = Query("")):
    """List files and folders in the workflow output directory."""
    try:
        ws = WorkflowState(email, session_id, create_if_missing=False)
        if not ws.state_file.exists():
            raise HTTPException(status_code=404, detail="Workflow session not found")
        ws.reload_state()
        _require_owner(request, email, ws.state.get("email"))
        output_dir = ws.state.get("output_dir", "")
        
        if not output_dir or not os.path.isdir(output_dir):
            raise HTTPException(status_code=404, detail="Output folder not found")
        
        # Get requested path (prevent directory traversal attacks)
        requested_path = path.strip("/").replace("..", "")
        full_path = os.path.join(output_dir, requested_path)
        full_path = os.path.normpath(full_path)
        
        # Security: Ensure requested path is within output_dir
        if not full_path.startswith(os.path.normpath(output_dir)):
            raise HTTPException(status_code=403, detail="Access denied")
        
        if not os.path.isdir(full_path):
            raise HTTPException(status_code=404, detail="Folder not found")
        
        # List files and folders
        items = []
        try:
            for item in os.listdir(full_path):
                item_path = os.path.join(full_path, item)
                rel_path = os.path.relpath(item_path, output_dir)
                
                if os.path.isdir(item_path):
                    items.append({
                        "type": "folder",
                        "name": item,
                        "path": rel_path.replace("\\", "/"),
                    })
                else:
                    size = os.path.getsize(item_path)
                    items.append({
                        "type": "file",
                        "name": item,
                        "path": rel_path.replace("\\", "/"),
                        "size": size,
                    })
        except Exception as e:
            log.error(f"Error listing files: {e}")
            raise HTTPException(status_code=500, detail=f"Error listing files: {str(e)}")
        
        return {
            "session_id": session_id,
            "current_path": requested_path or "/",
            "items": sorted(items, key=lambda x: (x["type"] != "folder", x["name"])),
        }
    
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error in list_workflow_files: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/file/{session_id}")
async def download_workflow_file(request: Request, session_id: str, email: str = Query(...), file_path: str = Query(...)):
    """Download a specific file from the workflow output directory."""
    try:
        ws = WorkflowState(email, session_id, create_if_missing=False)
        if not ws.state_file.exists():
            raise HTTPException(status_code=404, detail="Workflow session not found")
        ws.reload_state()
        _require_owner(request, email, ws.state.get("email"))
        output_dir = ws.state.get("output_dir", "")
        
        if not output_dir or not os.path.isdir(output_dir):
            raise HTTPException(status_code=404, detail="Output folder not found")
        
        # Get requested file (prevent directory traversal attacks)
        requested_file = file_path.strip("/").replace("..", "")
        full_path = os.path.join(output_dir, requested_file)
        full_path = os.path.normpath(full_path)
        
        # Security: Ensure requested file is within output_dir
        if not full_path.startswith(os.path.normpath(output_dir)):
            raise HTTPException(status_code=403, detail="Access denied")
        
        if not os.path.isfile(full_path):
            raise HTTPException(status_code=404, detail="File not found")
        
        # Read and return file
        try:
            file_data = Path(full_path).read_bytes()
            file_name = os.path.basename(full_path)
            
            # Determine content type
            content_type = "application/octet-stream"
            if full_path.endswith(".json"):
                content_type = "application/json"
            elif full_path.endswith(".html"):
                content_type = "text/html"
            elif full_path.endswith(".ts"):
                content_type = "text/typescript"
            elif full_path.endswith(".csv"):
                content_type = "text/csv"
            elif full_path.endswith(".md"):
                content_type = "text/markdown"
            
            return Response(
                content=file_data,
                media_type=content_type,
                headers={
                    "Content-Disposition": f'attachment; filename="{file_name}"',
                    "Content-Length": str(len(file_data)),
                },
            )
        except Exception as e:
            log.error(f"Error reading file: {e}")
            raise HTTPException(status_code=500, detail=f"Error reading file: {str(e)}")
    
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error in download_workflow_file: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/status/{session_id}")
async def get_workflow_status(request: Request, session_id: str, email: str = Query(...)):
    try:
        # Try default location first (for all frameworks)
        workflow_state = WorkflowState(email, session_id, create_if_missing=False)
        # Only if not found, and only for Cypress API, check cypress/.workflow_states
        if not workflow_state.state_file.exists():
            # To avoid interfering with other frameworks, only check Cypress location if session_id is a Cypress workflow
            # We detect this by checking if a state file exists in cypress/.workflow_states
            cypress_scope = "cypress/.workflow_states"
            workflow_state_cypress = WorkflowState(email, session_id, create_if_missing=False, storage_scope=cypress_scope)
            if workflow_state_cypress.state_file.exists():
                workflow_state = workflow_state_cypress
            else:
                # No state file found in either location, so this is not a Cypress workflow or does not exist
                raise HTTPException(status_code=404, detail="Workflow session not found")
        workflow_state.reload_state()
        _require_owner(request, email, workflow_state.state.get("email"))
        status_payload = workflow_state.get_full_status_payload()
        status = status_payload.get("status") or workflow_state.get_status()
        agent_outputs = status_payload.get("agents") or {}
        agent_details = status_payload.get("agent_details") or {}
        current_agent = status_payload.get("current_agent")
        log.debug(f"Status poll session_id={session_id[:8]} status={status} current_agent={current_agent}")
        for agent_name, agent_info in agent_outputs.items():
            if isinstance(agent_info, dict):
                log.info(
                    f"  {agent_name}: status={agent_info.get('status')}, "
                    f"completed={agent_info.get('completed')}, running={agent_info.get('running')}"
                )

        framework = workflow_state.state.get("framework", "playwright")
        is_api_workflow = framework in ["swagger", "swagger_api", "swagger_playwright", "cypress_api", "jmeter", "jmeter_har", "jmeter_manual"]

        reporter_output = (
            (agent_details.get("test_reporter") or {})
            if framework == "qaf"
            else (agent_details.get("reporter") or agent_details.get("test_reporter") or {})
        )
        execution_results = (
            reporter_output.get("execution_results", [])
            or reporter_output.get("tests", [])
        )
        healed_tests = reporter_output.get("healed_tests", []) or []
        permanent_failures = reporter_output.get("permanent_failures", []) or []

        if framework == "qaf" and isinstance(reporter_output.get("final_metrics"), dict):
            fm = reporter_output.get("final_metrics") or {}
            report_obj = {
                "total_tests": fm.get("total_tests", 0),
                "passed": fm.get("passed", 0),
                "failed": fm.get("failed", 0),
                "healed": fm.get("healed", 0),
                "execution_results": fm.get("execution_results", []) or [],
                "healed_tests": fm.get("healed_tests", []) or [],
            }
        else:
            exec_summary = (
                reporter_output.get("execution_summary")
                or (reporter_output.get("report") or {}).get("statistics")
                or {}
            )
            total_tests = len(execution_results) if isinstance(execution_results, list) else 0
            passed, failed, _skipped = _playwright_execution_counts(
                execution_results if isinstance(execution_results, list) else []
            )
            healed = len(healed_tests) if isinstance(healed_tests, list) else 0
            if isinstance(exec_summary, dict) and exec_summary.get("total_tests") is not None:
                total_tests = int(exec_summary.get("total_tests") or total_tests)
                passed = int(exec_summary.get("passed") if exec_summary.get("passed") is not None else passed)
                failed = int(exec_summary.get("failed") if exec_summary.get("failed") is not None else failed)
                healed = int(
                    exec_summary.get("healed_count")
                    if exec_summary.get("healed_count") is not None
                    else healed
                )

            report_obj = {
                "total_tests": total_tests,
                "passed": passed,
                "failed": failed,
                "healed": healed,
                "initial_failures": int(exec_summary.get("initial_failures") or 0)
                if isinstance(exec_summary, dict)
                else 0,
                "execution_results": execution_results if isinstance(execution_results, list) else [],
                "healed_tests": healed_tests if isinstance(healed_tests, list) else [],
                "permanent_failures": permanent_failures if isinstance(permanent_failures, list) else [],
            }
        
        # JMeter fields: workflow_state.json often has them only under agents.*.output, not at state root
        st = workflow_state.state
        exec_out = agent_details.get("test_executor") or {}
        rep_out = agent_details.get("test_reporter") or {}
        gen_out = agent_details.get("test_generator") or {}

        # Cypress fallback: reporter can be sparse while executor has true counts/results.
        if framework == "cypress_api":
            exec_results = exec_out.get("execution_results") if isinstance(exec_out.get("execution_results"), list) else []
            if (report_obj.get("total_tests", 0) == 0) and exec_results:
                p_count, f_count, _s_count = _playwright_execution_counts(exec_results)
                report_obj["execution_results"] = exec_results
                report_obj["total_tests"] = len(exec_results)
                report_obj["passed"] = p_count
                report_obj["failed"] = f_count
                report_obj["healed"] = len(report_obj.get("healed_tests") or [])
            elif report_obj.get("total_tests", 0) == 0:
                exec_total = int(exec_out.get("total_tests") or 0)
                exec_passed = int(exec_out.get("passed") or exec_out.get("passed_count") or 0)
                exec_failed = int(exec_out.get("failed") or exec_out.get("failed_count") or 0)
                if exec_total > 0:
                    report_obj["total_tests"] = exec_total
                    report_obj["passed"] = exec_passed
                    report_obj["failed"] = exec_failed
                    report_obj["healed"] = len(report_obj.get("healed_tests") or [])

        _pm_disk = rep_out.get("performance_metrics")
        _has_pm_disk = isinstance(_pm_disk, dict) and bool(_pm_disk)
        if (
            "jtl_file" in st
            or bool(st.get("jtl_file"))
            or bool(exec_out.get("jtl_file"))
            or _has_pm_disk
            or (
                framework in JMETER_FRAMEWORKS
                and (bool(exec_out.get("html_report_dir")) or bool(gen_out.get("jmx_file")))
            )
        ):
            report_obj["jtl_file"] = st.get("jtl_file") or exec_out.get("jtl_file")
            report_obj["jtl_filename"] = st.get("jtl_filename") or exec_out.get("jtl_filename")
            report_obj["html_report_dir"] = st.get("html_report_dir") or exec_out.get("html_report_dir")
            report_obj["performance_metrics"] = st.get("performance_metrics") or rep_out.get("performance_metrics") or {}
            report_obj["bottlenecks"] = st.get("bottlenecks") or rep_out.get("bottlenecks") or []
            report_obj["insights"] = st.get("insights") or rep_out.get("insights") or []
            report_obj["analysis_report"] = st.get("analysis_report") or rep_out.get("analysis_report") or ""
            report_obj["test_count"] = st.get("test_count") or gen_out.get("test_count") or 0
            log.info(
                f"Disk status: merged JMeter report fields from state/agents "
                f"jtl_file={bool(report_obj.get('jtl_file'))}, perf_metrics={bool(report_obj.get('performance_metrics'))}"
            )
        
        return {
            "session_id": session_id,
            "status": status,
            "framework": framework,
            "agents": agent_outputs,
            "agent_details": agent_details,
            "current_agent": current_agent,
            "source": "disk_cache",
            "test_results_dir": workflow_state.state.get("output_dir", ""),
            "report": report_obj,
        }
    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error getting workflow status: {e}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/cleanup-completed")
async def cleanup_completed_workflows(
    email: Optional[str] = Query(None),
    ttl_hours: int = Query(72, ge=1, le=24 * 30),
    max_delete: int = Query(200, ge=1, le=5000),
):
    try:
        from datetime import datetime, timedelta, timezone

        workflows_base = _artifacts_base_dir() / "workflows"
        if not workflows_base.exists():
            return {
                "success": True,
                "message": "No workflows directory found",
                "deleted_count": 0,
            }
        artifacts_base = _artifacts_base_dir()
        cutoff = datetime.now(timezone.utc) - timedelta(hours=ttl_hours)
        deleted_count = 0
        deleted_folders = []
        errors = []
        for workflow_folder in workflows_base.iterdir():
            if deleted_count >= max_delete:
                break
            if not workflow_folder.is_dir():
                continue
            workflow_state_file = workflow_folder / "workflow_state.json"
            if not workflow_state_file.exists():
                continue
            try:
                with open(workflow_state_file, "r", encoding="utf-8") as f:
                    state = json.load(f)
                status = state.get("status", "")
                if email:
                    state_email = state.get("email", "")
                    if state_email != email:
                        continue

                if status in ("initialized",) or (isinstance(status, str) and status.endswith("_running")):
                    continue

                if status not in ("completed", "failed"):
                    continue

                updated_at_raw = state.get("updated_at") or state.get("created_at")
                updated_at = None
                if isinstance(updated_at_raw, str) and updated_at_raw:
                    try:
                        updated_at = datetime.fromisoformat(updated_at_raw)
                        if updated_at.tzinfo is None:
                            updated_at = updated_at.replace(tzinfo=timezone.utc)
                    except Exception:
                        updated_at = None
                if updated_at is None:
                    try:
                        updated_at = datetime.fromtimestamp(workflow_state_file.stat().st_mtime, tz=timezone.utc)
                    except Exception:
                        updated_at = datetime.now(timezone.utc)

                if updated_at > cutoff:
                    continue

                output_dir = state.get("output_dir") or ""

                try:
                    shutil.rmtree(workflow_folder)
                    deleted_count += 1
                    deleted_folders.append(str(workflow_folder.name))
                    log.info(f"Deleted workflow folder: {workflow_folder}")
                except Exception as e:
                    error_msg = f"Error deleting workflow folder {workflow_folder.name}: {str(e)}"
                    errors.append(error_msg)
                    log.error(error_msg)
                    continue

                if output_dir and isinstance(output_dir, str):
                    try:
                        out_path = Path(output_dir).resolve()
                        if artifacts_base in out_path.parents or out_path == artifacts_base:
                            if out_path.exists() and out_path.is_dir():
                                shutil.rmtree(out_path)
                                log.info(f"Deleted workflow artifacts output_dir: {out_path}")
                    except Exception as e:
                        error_msg = f"Error deleting output_dir for {workflow_folder.name}: {str(e)}"
                        errors.append(error_msg)
                        log.error(error_msg)
            except Exception as e:
                error_msg = f"Error reading state for {workflow_folder.name}: {str(e)}"
                errors.append(error_msg)
                log.error(error_msg)
        return {
            "success": True,
            "message": f"Cleanup completed. Deleted {deleted_count} workflow session(s) older than {ttl_hours}h.",
            "deleted_count": deleted_count,
            "deleted_folders": deleted_folders,
            "errors": errors if errors else None,
        }
    except Exception as e:
        log.error(f"Error in cleanup: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/allure-report/{full_path:path}")
async def serve_allure_report(full_path: str):
    """Serve Allure report files without authentication (PUBLIC endpoint)."""
    try:

        # Prefer backend/allure-report if it exists, else fallback to repo-root allure-report
        backend_dir = Path(__file__).resolve().parent.parent
        backend_allure_dir = (backend_dir / "allure-report").resolve()
        repo_root = Path(__file__).resolve().parent.parent.parent
        repo_allure_dir = (repo_root / "allure-report").resolve()

        if backend_allure_dir.exists():
            allure_report_dir = backend_allure_dir
        elif repo_allure_dir.exists():
            allure_report_dir = repo_allure_dir
        else:
            raise HTTPException(status_code=404, detail=f"Allure report not found in backend or repo-root")

        # Default to index.html if no path specified
        if not full_path or full_path == "/":
            full_path = "index.html"

        # Prevent directory traversal attacks
        requested_file = full_path.strip("/").replace("..", "")
        file_path = (allure_report_dir / requested_file).resolve()

        # Ensure file is within allure-report directory
        if not str(file_path).startswith(str(allure_report_dir)):
            raise HTTPException(status_code=403, detail="Access denied")

        if not file_path.exists() or not file_path.is_file():
            raise HTTPException(status_code=404, detail=f"File not found: {full_path}")

        # Determine content type
        content_type = "application/octet-stream"
        if file_path.suffix == ".html":
            content_type = "text/html"
        elif file_path.suffix == ".json":
            content_type = "application/json"
        elif file_path.suffix == ".js":
            content_type = "text/javascript"
        elif file_path.suffix == ".css":
            content_type = "text/css"
        elif file_path.suffix == ".svg":
            content_type = "image/svg+xml"
        elif file_path.suffix == ".png":
            content_type = "image/png"
        elif file_path.suffix in [".jpg", ".jpeg"]:
            content_type = "image/jpeg"
        elif file_path.suffix == ".woff":
            content_type = "font/woff"
        elif file_path.suffix == ".woff2":
            content_type = "font/woff2"

        return FileResponse(str(file_path), media_type=content_type)

    except HTTPException:
        raise
    except Exception as e:
        log.error(f"Error serving Allure report: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
