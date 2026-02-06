import json
import os
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional, TypedDict, List
from logger import putlog

log = putlog("WorkflowStateUpdated")

class WorkflowStateTypedDict(TypedDict):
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
    workflow_state: Any  # This is the WorkflowState object instance
    session_id: str
    
    # Agent Outputs
    agent_generator_output: Optional[Dict[str, Any]]
    agent_executor_output: Optional[Dict[str, Any]]
    agent_evaluator_output: Optional[Dict[str, Any]]
    agent_reporter_output: Optional[Dict[str, Any]]
    
    # Final Outputs
    zip_data: Optional[bytes]
    zip_file_path: Optional[str]
    
    # UI Reader Outputs
    locator_map: Optional[Dict[str, str]]
    page_snapshot: Optional[str]
    
    current_agent: str
    status: str
    errors: Optional[str]
    destination_folder: Optional[str]
    
    # Feedback Loop State
    retry_count: int
    test_execution_errors: Optional[List[str]]

class WorkflowState:
    def __init__(
        self,
        email: str,
        session_id: Optional[str] = None,
        create_if_missing: bool = True,
    ):
        self.email = email
        self.session_id = session_id or str(uuid.uuid4())
        self.user_name = email.split("@")[0] if "@" in email else email
        self.base_path = Path("generated_artifacts") / "workflows" / self.session_id
        if create_if_missing:
            self.base_path.mkdir(parents=True, exist_ok=True)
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
            temp_file = self.state_file.with_suffix(".tmp")
            serializable_state = self._make_json_serializable(self.state)
            with open(temp_file, "w", encoding="utf-8") as f:
                json.dump(serializable_state, f, indent=2)
            os.replace(temp_file, self.state_file)
        except Exception as e:
            log.error(f"Error saving workflow state: {e}")

    def update_agent_output(self, agent_name: str, output: Dict[str, Any]):
        if "agents" not in self.state:
            self.state["agents"] = {}
        self.state["agents"][agent_name] = {
            "output": output,
            "timestamp": datetime.now().isoformat(),
            "status": "completed"
        }
        self.state["status"] = f"{agent_name}_completed"
        self._save_state()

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
        self.state["status"] = f"{agent_name}_running"
        self._save_state()
        log.info(f"Started execution for {agent_name}")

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

    def get_status(self):
        return self.state.get("status", "unknown")  
    
    def get_base_path(self) -> Path:
        return self.base_path