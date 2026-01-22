import json
import os
from pathlib import Path
from typing import Any, Dict


class SystemSettingsManager:

    def __init__(self, config_file: str = None):
        if config_file is None:
            base_dir = Path(__file__).parent.parent
            config_file = os.path.join(base_dir, "config", "system_settings.json")
        self.config_file = config_file
        self.settings = self.load_settings()

    def load_settings(self) -> Dict[str, Any]:
        try:
            if os.path.exists(self.config_file):
                with open(self.config_file, "r") as f:
                    return json.load(f)
            else:
                return self.get_default_settings()
        except Exception as e:
            print(f"Error loading settings: {e}")
            return self.get_default_settings()

    def get_default_settings(self) -> Dict[str, Any]:
        if os.path.exists(self.config_file):
            with open(self.config_file, "r") as f:
                return json.load(f)
        else:
            raise FileNotFoundError(
                f"Configuration file not found: {self.config_file}. Please ensure system_settings.json exists in the config directory."
            )

    def save_settings(self) -> bool:
        try:
            os.makedirs(os.path.dirname(self.config_file), exist_ok=True)
            with open(self.config_file, "w") as f:
                json.dump(self.settings, f, indent=2)
            return True
        except Exception as e:
            print(f"Error saving settings: {e}")
            return False

    def get_default_model(self) -> Dict[str, Any]:
        return self.settings.get(
            "default_model", self.get_default_settings()["default_model"]
        )

    def set_default_model(self, model_type: str, model_params: Dict[str, Any]) -> bool:
        try:
            self.settings["default_model"] = {
                "type": model_type,
                "params": model_params,
            }
            return self.save_settings()
        except Exception as e:
            print(f"Error setting default model: {e}")
            return False

    def get_module_model(self, module: str) -> Dict[str, Any]:
        module_models = self.settings.get("module_models", {})
        if module in module_models:
            return module_models[module]
        else:
            return self.get_default_model()

    def set_module_model(
        self, module: str, model_type: str, model_params: Dict[str, Any]
    ) -> bool:
        try:
            if "module_models" not in self.settings:
                self.settings["module_models"] = {}
            self.settings["module_models"][module] = {
                "type": model_type,
                "params": model_params,
            }
            return self.save_settings()
        except Exception as e:
            print(f"Error setting module model: {e}")
            return False

    def get_available_models(self) -> Dict[str, Any]:
        return self.settings.get(
            "available_models", self.get_default_settings()["available_models"]
        )

    def get_claude_config(self) -> Dict[str, Any]:
        return self.settings.get(
            "claude_config", self.get_default_settings()["claude_config"]
        )

    def get_all_modules(self) -> list:
        return [
            "test_case_generation",
            "user_story_generation",
            "jira_integration",
            "similarity_analysis",
            "accessibility_testing",
        ]

    def reset_module_to_default(self, module: str) -> bool:
        try:
            if (
                "module_models" in self.settings
                and module in self.settings["module_models"]
            ):
                del self.settings["module_models"][module]
                return self.save_settings()
            return True
        except Exception as e:
            print(f"Error resetting module to default: {e}")
            return False

    def reset_to_defaults(self) -> bool:
        try:
            self.settings = self.get_default_settings()
            return self.save_settings()
        except Exception as e:
            print(f"Error resetting to defaults: {e}")
            return False

    def export_settings(self) -> Dict[str, Any]:
        return self.settings.copy()

    def import_settings(self, settings: Dict[str, Any]) -> bool:
        try:
            self.settings = settings
            return self.save_settings()
        except Exception as e:
            print(f"Error importing settings: {e}")
            return False


settings_manager = SystemSettingsManager()


def get_system_settings() -> SystemSettingsManager:
    return settings_manager


def get_model_config_for_module(module: str) -> Dict[str, Any]:
    return settings_manager.get_module_model(module)


def get_default_model_config() -> Dict[str, Any]:
    return settings_manager.get_default_model()
