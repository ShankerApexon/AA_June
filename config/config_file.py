import os

from dotenv import load_dotenv

_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_PROJECT_ROOT, ".env"))

BACKEND_URL = os.getenv("REACT_APP_BACKEND_URL") or os.getenv("BACKEND_URL") or "http://localhost:9000"
FRONTEND_URL = os.getenv("REACT_APP_FRONTEND_URL") or os.getenv("FRONTEND_URL") or "http://localhost:3000"
APP_HOST = os.getenv("APP_HOST") or "0.0.0.0"
APP_PORT = int(os.getenv("APP_PORT") or os.getenv("BACKEND_PORT") or "9000")
FRONTEND_PORT = int(os.getenv("REACT_APP_FRONTEND_PORT") or os.getenv("FRONTEND_PORT") or "3000")
BACKEND_PORT = int(os.getenv("BACKEND_PORT") or os.getenv("APP_PORT") or "9000")
PARIVARTAK_CLIENT_PORT = int(os.getenv("PARIVARTAK_CLIENT_PORT") or "3005")
PARIVARTAK_SERVER_PORT = int(os.getenv("PARIVARTAK_SERVER_PORT") or "5005")

def _load_configuration():
    try:
        from postgresDB.fetch_config import fetch_app_config_from_db
        return fetch_app_config_from_db()
    except Exception:
        return {}

configuration = _load_configuration()
