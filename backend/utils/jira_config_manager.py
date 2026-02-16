import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from postgresDB.fetch_config import fetch_jira_config_from_db
from postgresDB.write_config import upsert_jira_config


class JiraConfigManager:

    def __init__(self, config_file_path: str = None):
        pass

    def _load_config(self) -> Dict[str, Any]:
        try:
            config = fetch_jira_config_from_db()
            if not config:
                return {
                    "instances": [],
                    "active_instance_id": None,
                }
            return config
        except Exception:
            return {
                "instances": [],
                "active_instance_id": None,
            }

    def _save_config(self, config: Dict[str, Any]):
        try:
            upsert_jira_config(config)
        except Exception as e:
            raise Exception(f"Failed to save configuration: {str(e)}")

    def get_all_instances(self) -> List[Dict[str, Any]]:
        config = self._load_config()
        return config.get("instances", [])

    def get_instance(self, instance_id: str) -> Optional[Dict[str, Any]]:
        instances = self.get_all_instances()
        for instance in instances:
            if instance.get("id") == instance_id:
                return instance
        return None

    def get_active_instance(self) -> Optional[Dict[str, Any]]:
        config = self._load_config()
        active_id = config.get("active_instance_id")
        if active_id:
            return self.get_instance(active_id)
        return None

    def create_instance(self, instance_data: Dict[str, Any]) -> Dict[str, Any]:
        config = self._load_config()
        if "id" not in instance_data:
            instance_data["id"] = str(uuid.uuid4())
        instance_id = instance_data["id"]
        now = datetime.utcnow().isoformat() + "Z"
        instance_data["created_at"] = now
        instance_data["updated_at"] = now
        if "is_active" not in instance_data:
            instance_data["is_active"] = False
        required_fields = ["JiraUrl", "Username", "Jira_API_Token"]
        config_data = instance_data.get("config", {})
        missing_fields = [
            field for field in required_fields if not config_data.get(field)
        ]
        if missing_fields:
            raise ValueError(
                f"Missing required configuration fields: {', '.join(missing_fields)}"
            )
        config["instances"].append(instance_data)
        if not config.get("active_instance_id") or instance_data.get("is_active"):
            config["active_instance_id"] = instance_id
            instance_data["is_active"] = True
        self._save_config(config)
        return instance_data

    def update_instance(
        self, instance_id: str, instance_data: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        config = self._load_config()
        for i, instance in enumerate(config["instances"]):
            if instance.get("id") == instance_id:
                instance.update(instance_data)
                instance["updated_at"] = datetime.utcnow().isoformat() + "Z"
                if instance.get("is_active"):
                    config["active_instance_id"] = instance_id
                    for other_instance in config["instances"]:
                        if other_instance.get("id") != instance_id:
                            other_instance["is_active"] = False
                self._save_config(config)
                return instance
        return None

    def delete_instance(self, instance_id: str) -> bool:
        config = self._load_config()
        for i, instance in enumerate(config["instances"]):
            if instance.get("id") == instance_id:
                if config.get("active_instance_id") == instance_id:
                    config["active_instance_id"] = None
                config["instances"].pop(i)
                if config["instances"] and (not config.get("active_instance_id")):
                    config["active_instance_id"] = config["instances"][0]["id"]
                    config["instances"][0]["is_active"] = True
                self._save_config(config)
                return True
        return False

    def set_active_instance(self, instance_id: str) -> bool:
        config = self._load_config()
        instance_exists = False
        for instance in config["instances"]:
            if instance.get("id") == instance_id:
                instance_exists = True
                break
        if not instance_exists:
            return False
        config["active_instance_id"] = instance_id
        for instance in config["instances"]:
            instance["is_active"] = instance.get("id") == instance_id
            if instance.get("id") == instance_id:
                instance["updated_at"] = datetime.utcnow().isoformat() + "Z"
        self._save_config(config)
        try:
            from utils.cache import clear_pattern
            clear_pattern("enhanced_jira")
        except:
            pass
        return True

    def test_connection(self, instance_id: str) -> Dict[str, Any]:
        instance = self.get_instance(instance_id)
        if not instance:
            return {"success": False, "error": "Instance not found"}
        try:
            from jira import JIRA

            config = instance.get("config", {})
            jira = JIRA(
                server=config["JiraUrl"],
                basic_auth=(config["Username"], config["Jira_API_Token"]),
                options={
                    "server": config["JiraUrl"],
                    "rest_api_version": config.get("ApiVersion", "3"),
                },
            )
            server_info = jira.server_info()
            return {
                "success": True,
                "server_info": server_info,
                "message": "Connection successful",
            }
        except Exception as e:
            return {"success": False, "error": str(e), "message": "Connection failed"}

    def validate_instance_config(self, config_data: Dict[str, Any]) -> Dict[str, Any]:
        errors = []
        warnings = []
        required_fields = ["JiraUrl", "Username", "Jira_API_Token"]
        for field in required_fields:
            if not config_data.get(field):
                errors.append(f"Missing required field: {field}")
        url = config_data.get("JiraUrl", "")
        if url and (not url.startswith(("http://", "https://"))):
            errors.append("JiraUrl must start with http:// or https://")
        if config_data.get("Timeout") and (not isinstance(config_data["Timeout"], int)):
            warnings.append("Timeout should be an integer")
        if config_data.get("MaxResults") and (
            not isinstance(config_data["MaxResults"], int)
        ):
            warnings.append("MaxResults should be an integer")
        return {"valid": len(errors) == 0, "errors": errors, "warnings": warnings}
