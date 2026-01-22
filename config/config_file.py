import json
import os

BACKEND_URL = "http://localhost:9000"
FRONTEND_URL = "http://localhost:3000"
APP_HOST = "0.0.0.0"
APP_PORT = 9000
FRONTEND_PORT = 3000
BACKEND_PORT = 9000
PARIVARTAK_CLIENT_PORT = 3005
PARIVARTAK_SERVER_PORT = 5005
CONFIG_FILE_PATH = "config/app.setting.json"


def _load_configuration():
    config_path = os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "app.setting.json"
    )
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


configuration = _load_configuration()
