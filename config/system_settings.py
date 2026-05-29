import json
import os
from typing import Any, Dict

from postgresDB.fetch_config import fetch_system_settings_from_db
from postgresDB.write_config import upsert_system_settings


def _fallback_settings() -> Dict[str, Any]:
    config_path = os.path.join(os.path.dirname(__file__), "app.setting.json")
    try:
        with open(config_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        app = data.get("Application", {})
        default_model = app.get("default_model") or {"type": "openai", "params": {"model": "gpt-4"}}
        return {
            "default_model": default_model,
            "module_models": app.get("module_models", {}),
            "available_models": app.get("available_models", {"openai": [], "claude": []}),
            "claude_config": app.get("claude_config", {}),
            "storage_provider": app.get("storage_provider", "azure"),
            "aws_config": app.get("aws_config", {}),
            "azure_config": app.get("azure_config", {}),
        }
    except Exception:
        return {
            "default_model": {"type": "openai", "params": {"model": "gpt-4"}},
            "module_models": {},
            "available_models": {"openai": [], "claude": []},
            "claude_config": {},
        }


class SystemSettingsManager:
    def __init__(self, config_file: str = None):
        self.config_file = config_file
        self.settings = self.load_settings()

    def load_settings(self) -> Dict[str, Any]:
        cfg = fetch_system_settings_from_db()
        if not isinstance(cfg, dict) or not cfg:
            cfg = _fallback_settings()
        return cfg

    def get_default_settings(self) -> Dict[str, Any]:
        return self.load_settings()

    def save_settings(self) -> bool:
        # Persist settings to PostgreSQL
        return upsert_system_settings(self.settings)

    def get_default_model(self) -> Dict[str, Any]:
        return self.settings.get(
            "default_model", self.get_default_settings()["default_model"]
        )

    def set_default_model(self, model_type: str, model_params: Dict[str, Any]) -> bool:
        self.settings["default_model"] = {"type": model_type, "params": model_params}
        return self.save_settings()

    def get_module_model(self, module: str) -> Dict[str, Any]:
        module_models = self.settings.get("module_models", {})
        return module_models.get(module, self.get_default_model())

    def set_module_model(self, module: str, model_type: str, model_params: Dict[str, Any]) -> bool:
        if "module_models" not in self.settings:
            self.settings["module_models"] = {}
        self.settings["module_models"][module] = {"type": model_type, "params": model_params}
        return self.save_settings()

    def get_available_models(self) -> Dict[str, Any]:
        return self.settings.get("available_models", self.get_default_settings()["available_models"])

    def get_claude_config(self) -> Dict[str, Any]:
        return self.settings.get("claude_config", self.get_default_settings()["claude_config"])

    def get_all_modules(self) -> list:
        return [
            "test_case_generation",
            "user_story_generation",
            "jira_integration",
            "similarity_analysis",
            "accessibility_testing",
        ]

    def reset_module_to_default(self, module: str) -> bool:
        if "module_models" in self.settings and module in self.settings["module_models"]:
            del self.settings["module_models"][module]
            return self.save_settings()
        return True

    def reset_to_defaults(self) -> bool:
        self.settings = self.get_default_settings()
        return self.save_settings()

    def export_settings(self) -> Dict[str, Any]:
        return self.settings.copy()

    def import_settings(self, settings: Dict[str, Any]) -> bool:
        self.settings = settings
        return self.save_settings()


settings_manager = SystemSettingsManager()


def get_system_settings() -> SystemSettingsManager:
    return settings_manager


def get_model_config_for_module(module: str) -> Dict[str, Any]:
    return settings_manager.get_module_model(module)


def get_default_model_config() -> Dict[str, Any]:
    return settings_manager.get_default_model()
