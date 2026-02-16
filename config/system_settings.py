import json
import os
from typing import Any, Dict

from postgresDB.fetch_config import fetch_system_settings_from_db
from postgresDB.write_config import upsert_system_settings


class SystemSettingsManager:
    def __init__(self, config_file: str = None):
        if config_file is None:
            config_file = os.path.join("config", "system_settings.json")
        self.config_file = config_file
        self.settings = self.load_settings()

    def load_settings(self) -> Dict[str, Any]:
        cfg = fetch_system_settings_from_db()
        if not isinstance(cfg, dict) or not cfg:
            raise RuntimeError("Failed to load system settings from database")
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
