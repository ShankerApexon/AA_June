import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, TypedDict, List
from logger import putlog

log = putlog("PlaywrightWorkflowState")

class PlaywrightWorkflowStateTypedDict(TypedDict):
    document_file: bytes
    document_file_base64: str
    file_name: str
    framework_structure_zip: Optional[bytes]
    application_url: Optional[str]
    auth_username: Optional[str]
    auth_password: Optional[str]
    framework: str
    email: str
    bdd_mode: Optional[bool]
    workflow_state: Any
    session_id: str

    agent_generator_output: Optional[Dict[str, Any]]
    agent_executor_output: Optional[Dict[str, Any]]
    agent_evaluator_output: Optional[Dict[str, Any]]
    agent_reporter_output: Optional[Dict[str, Any]]

    zip_data: Optional[bytes]
    zip_file_path: Optional[str]

    locator_map: Optional[Dict[str, str]]
    page_snapshot: Optional[str]

    current_agent: str
    status: str
    errors: Optional[str]
    destination_folder: Optional[str]

    retry_count: int
    test_execution_errors: Optional[List[str]]

class WorkflowState:
    def __init__(
        self,
        email: str,
        session_id: Optional[str] = None,
        create_if_missing: bool = True,
        storage_scope: Optional[str] = None,
    ):
        self.email = email
        self.session_id = session_id or str(uuid.uuid4())
        self.user_name = email.split("@") [0] if "@" in email else email
        backend_dir = Path(__file__).resolve().parent.parent.parent
        artifacts_base = (backend_dir / "generated_artifacts").resolve()
        scope_dir = storage_scope if storage_scope is not None else "workflows"
        self.base_path = artifacts_base / scope_dir / self.session_id
        # NOTE: NOT creating directory - all workflows are in-memory only
        # if create_if_missing:
        #     self.base_path.mkdir(parents=True, exist_ok=True)
        #     log.info(f"Created workflow state directory: {self.base_path}")
        self.state_file = self.base_path / "workflow_state.json"
        self.state = self._load_state()

    def reload_state(self):
        self.state = self._load_state()

    def _load_state(self) -> Dict[str, Any]:
        import time
        max_retries = 5
        retry_delay = 0.1
        if self.state_file.exists():
            for attempt in range(max_retries):
                try:
                    with open(self.state_file, "r", encoding="utf-8") as f:
                        return json.load(f)
                except Exception as e:
                    if attempt == max_retries - 1:
                        log.error(f"Error loading workflow state after {max_retries} attempts: {e}")
                    else:
                        time.sleep(retry_delay)
                        retry_delay *= 2
        return {
            "session_id": self.session_id,
            "email": self.email,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "agents": {},
            "status": "initialized",
        }

    def _make_json_serializable(self, obj):
        if isinstance(obj, bytes):
            return f"<bytes:{len(obj)} bytes>"
        elif isinstance(obj, dict):
            return {k: self._make_json_serializable(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._make_json_serializable(item) for item in obj]
        elif hasattr(obj, '__dict__'):
            return f"<object:{type(obj).__name__}>"
        else:
            try:
                json.dumps(obj)
                return obj
            except (TypeError, ValueError):
                return str(obj)

    def _save_state(self):
        try:
            self.base_path.mkdir(parents=True, exist_ok=True)
            self.state["updated_at"] = datetime.now().isoformat()
            serializable = self._make_json_serializable(self.state)
            with open(self.state_file, "w", encoding="utf-8") as f:
                json.dump(serializable, f, indent=2)
            log.debug(f"Saved workflow state to disk: {self.state_file}")
        except Exception as e:
            log.error(f"Error saving workflow state: {e}")

    def update_agent_output(self, agent_name: str, output: Dict[str, Any]):
        if "agents" not in self.state:
            self.state["agents"] = {}
        agent_failed = isinstance(output, dict) and output.get("status") == "failed"
        self.state["agents"][agent_name] = {
            "output": output,
            "timestamp": datetime.now().isoformat(),
            "status": "failed" if agent_failed else "completed",
            "completed_at": datetime.now().isoformat()
        }
        if agent_failed:
            self.state["status"] = "failed"
            if output.get("error"):
                self.state["error"] = output.get("error")
        else:
            self.state["status"] = f"{agent_name}_completed"
        self._save_state()
        log.info(f"Agent {agent_name} marked as {'failed' if agent_failed else 'completed'} and state saved")

    def get_agent_output(self, agent_name: str) -> Optional[Dict[str, Any]]:
        agent_data = self.state.get("agents", {}).get(agent_name)
        return agent_data.get("output") if agent_data else None

    def save_agent_file(self, agent_name: str, filename: str, content: Any):
        agent_dir = self.base_path / agent_name
        agent_dir.mkdir(exist_ok=True)
        file_path = agent_dir / filename
        if isinstance(content, (dict, list)):
            with open(file_path, "w", encoding="utf-8") as f:
                json.dump(content, f, indent=2)
        else:
            with open(file_path, "w", encoding="utf-8") as f:
                f.write(str(content))
        log.info(f"Saved {agent_name} file: {file_path}")
        return str(file_path)

    def start_agent_execution(self, agent_name: str):
        if "agents" not in self.state:
            self.state["agents"] = {}
        if agent_name not in self.state["agents"]:
            self.state["agents"][agent_name] = {}
        self.state["agents"][agent_name]["status"] = "running"
        self.state["agents"][agent_name]["started_at"] = datetime.now().isoformat()
        self.state["agents"][agent_name]["output"] = {}  # Initialize output
        self.state["status"] = f"{agent_name}_running"
        self._save_state()
        log.info(f"Started execution for {agent_name}, state saved")

    def mark_agent_failed(self, agent_name: str, error: str):
        if "agents" not in self.state:
            self.state["agents"] = {}
        if agent_name not in self.state["agents"]:
            self.state["agents"][agent_name] = {}
        self.state["agents"][agent_name]["status"] = "failed"
        self.state["agents"][agent_name]["error"] = error
        self.state["agents"][agent_name]["failed_at"] = datetime.now().isoformat()
        self.state["status"] = "failed"
        self._save_state()
        log.error(f"Agent {agent_name} failed: {error}")
    
    def update_status(self, status: str):
        self.state["status"] = status
        self._save_state()
        log.info(f"Workflow status updated to: {status}")

    def get_status(self):
        return self.state.get("status", "unknown")

    def _expected_agent_names(self) -> List[str]:
        framework = (self.state.get("framework") or "playwright").lower()
        if framework == "qaf":
            return ["ui_reader", "test_generator", "test_executor", "test_healer", "test_reporter"]
        if framework in (
            "swagger",
            "swagger_api",
            "swagger_playwright",
            "jmeter",
            "jmeter_har",
            "jmeter_manual",
        ):
            if framework == "jmeter_manual":
                return ["test_planner", "test_generator", "test_executor", "test_reporter"]
            if framework == "jmeter_har":
                return ["test_generator", "test_executor", "test_reporter"]
            if framework == "jmeter":
                return ["test_planner", "test_generator", "test_executor", "test_reporter"]
            return [
                "test_planner",
                "test_generator",
                "test_executor",
                "test_healer",
                "test_reporter",
            ]
        return ["ui_reader", "generator", "script_evaluator", "healer", "reporter"]

    def _agent_after(self, agent_name: str) -> Optional[str]:
        expected = self._expected_agent_names()
        try:
            idx = expected.index(agent_name)
            if idx + 1 < len(expected):
                return expected[idx + 1]
        except ValueError:
            pass
        return None

    def _resolve_current_agent(self, status: str) -> Optional[str]:
        if status.endswith("_running"):
            return status.replace("_running", "")
        if status.endswith("_completed"):
            completed = status.replace("_completed", "")
            return self._agent_after(completed) or completed
        expected = self._expected_agent_names()
        if status == "initialized":
            return expected[0] if expected else "ui_reader"
        if status in ("completed", "failed"):
            return None
        for agent_name in expected:
            agent_data = self.state.get("agents", {}).get(agent_name, {})
            if agent_data.get("status") == "running":
                return agent_name
        return None

    def get_full_status_payload(self) -> Dict[str, Any]:
        if self.state_file.exists():
            self.reload_state()
        expected = self._expected_agent_names()
        agents_in_state = self.state.get("agents") or {}
        if not isinstance(agents_in_state, dict):
            agents_in_state = {}
        agent_names = list(expected)
        for k in sorted(x for x in agents_in_state if x not in agent_names):
            agent_names.append(k)
        status = self.get_status()
        agent_outputs = {}
        agent_details = {}
        for agent_name in agent_names:
            agent_data = self.state.get("agents", {}).get(agent_name, {})
            output = agent_data.get("output")
            agent_status = agent_data.get("status")
            if agent_status in ["completed", "failed", "running"]:
                agent_info = {
                    "completed": agent_status == "completed",
                    "failed": agent_status == "failed",
                    "running": agent_status == "running",
                    "status": agent_status,
                    "error": agent_data.get("error"),
                    "timestamp": agent_data.get("timestamp")
                    or agent_data.get("failed_at")
                    or agent_data.get("started_at"),
                }
                agent_outputs[agent_name] = agent_info
                if output and isinstance(output, dict) and len(output) > 0:
                    agent_details[agent_name] = output
                elif agent_status == "failed":
                    agent_details[agent_name] = {"error": agent_data.get("error")}
        for agent_name in agent_names:
            if agent_name not in agent_outputs:
                agent_data = self.state.get("agents", {}).get(agent_name, {})
                if agent_data.get("status") == "running":
                    agent_outputs[agent_name] = {
                        "completed": False,
                        "failed": False,
                        "running": True,
                        "status": "running",
                    }
        current_agent = self._resolve_current_agent(status)
        return {
            "session_id": self.session_id,
            "status": status,
            "framework": (self.state.get("framework") or "playwright").lower(),
            "agents": agent_outputs,
            "agent_details": agent_details,
            "current_agent": current_agent,
        }

    def get_agent_status(self, agent_name: str) -> str:
        return self.state.get("agents", {}).get(agent_name, {}).get("status", "idle")

    def get_base_path(self) -> Path:
        return self.base_path

