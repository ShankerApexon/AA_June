import argparse
import asyncio
import os
import sys
import uuid
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
load_dotenv(env_path, override=True)

import uvicorn
from api import react_routes
from api.enhanced_jira_routes import enhanced_jira_router
from api.jira_config_routes import jira_config_router
from api.react_routes import legacy_router
from api.react_routes import router as react_router
from api.react_routes import react_compat_router
from api.script_generation_routes import router as script_generation_router
from api.system_settings_routes import system_settings_router
from api.insights_routes import insights_router
from api.workflow_routes import router as workflow_router
from chatbot.routes import router as chatbot_router
from config.config_file import APP_HOST, APP_PORT, FRONTEND_URL, FRONTEND_PORT, PARIVARTAK_CLIENT_PORT, PARIVARTAK_SERVER_PORT
from starlette.datastructures import MutableHeaders
from starlette.middleware.base import BaseHTTPMiddleware
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response, JSONResponse
from fastapi.staticfiles import StaticFiles
from logger import get_session_id, putlog, reset_session, set_correlation_id, reset_correlation_id, set_tab_session_id, reset_tab_session_id
from utilities.parivartak_manager import start_parivartak_async
from utils.jwt_auth import verify_token
import httpx

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

def sync_api_keys_from_db():
    try:
        api_key = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
        api_base = os.getenv("AZURE_OPENAI_API_BASE") or os.getenv("AZURE_OPENAI_ENDPOINT")
        api_version = os.getenv("AZURE_OPENAI_API_VERSION")
        engine = os.getenv("AZURE_OPENAI_ENGINE")
        if api_key:
            os.environ["AZURE_OPENAI_API_KEY"] = str(api_key).strip()
            os.environ["OPENAI_API_KEY"] = str(api_key).strip()
        if api_base:
            os.environ["AZURE_OPENAI_ENDPOINT"] = str(api_base).rstrip("/")
        if api_version:
            os.environ["AZURE_OPENAI_API_VERSION"] = api_version
        if engine:
            os.environ["AZURE_OPENAI_ENGINE"] = engine
        os.environ["OPENAI_API_TYPE"] = os.getenv("OPENAI_API_TYPE", "azure")
        print("[Startup] API keys loaded from .env")
    except Exception as e:
        print(f"[Startup] Warning: Failed to sync API keys: {e}")
        import traceback
        traceback.print_exc()


sync_api_keys_from_db()

if sys.platform == "win32":
    print("WIN32 DETECTED - SETTING PROACTOR POLICY at STARTUP")
    asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
try:
    from utilities.ensure_node import setup_node_environment

    setup_node_environment()
except ImportError:
    pass
except Exception as e:
    print(f"Warning: Failed to setup Node environment: {e}")
if os.environ.get("RUN_MAIN") != "false":
    try:
        logs_dir = os.path.join(os.path.dirname(os.path.dirname(__file__)), "logs")
        if os.path.exists(logs_dir):
            print(f"Cleaning up logs directory: {logs_dir}")
            count = 0
            for f in os.listdir(logs_dir):
                if f.startswith("session_") and f.endswith(".log"):
                    f_path = os.path.join(logs_dir, f)
                    try:
                        if os.path.getsize(f_path) < 1024:
                            os.remove(f_path)
                            count += 1
                    except Exception:
                        pass
            print(f"Removed {count} small/empty log files")
        (session_id, log_file) = reset_session()
        startup_log = putlog("AppStartup")
        startup_log.info(
            f"Initializing AssureAlpha React-Compatible Backend - Session: {session_id}"
        )
    except Exception as e:
        import logging

        logging.basicConfig(level=logging.INFO)
        logging.warning(f"Failed to initialize session logger: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _log_monitor_server
    try:
        react_routes.sessions.clear()
        startup_log = putlog("AppStartup")
        startup_log.info("All sessions cleared - users must re-authenticate")
        print("All sessions cleared - users must re-authenticate")
    except Exception as e:
        startup_log = putlog("AppStartup")
        startup_log.warning(f"Failed to clear sessions: {e}")
        print(f"WARNING: Failed to clear sessions: {e}")
    try:
        print("[Parivartak] Starting Parivartak services...")
        start_parivartak_async(PARIVARTAK_SERVER_PORT, PARIVARTAK_CLIENT_PORT)
    except Exception as e:
        print(f"[Parivartak] Failed to start services: {e}")
    yield


app = FastAPI(
    title="AssureAlpha Backend API",
    description="Backend API with React-compatible endpoints",
    version="2.0.0",
    lifespan=lifespan,
)

PUBLIC_PATHS = {
    ("POST", "/api/login"),
    ("POST", "/api/sso-login"),
    ("POST", "/api/logout"),
    ("POST", "/api/log"),
    ("GET", "/api/check-auth"),
    ("GET", "/health"),
    ("GET", "/api"),
    ("GET", "/api/"),
    ("GET", "/api/workflow/allure-report/*"),
    ("GET", "/allure-report/*"),
    ("GET", "/backend/allure-report/*"),
}

STATIC_EXTENSIONS = (".html", ".js", ".css", ".json", ".ico", ".svg", ".png", ".jpg", ".jpeg", ".woff", ".woff2", ".ttf", ".eot")
API_PATH_PREFIXES = ("/api", "/enhanced-jira", "/jira-config", "/system-settings", "/parivartak", "/parivartak-api")


def _is_public_path(method: str, path: str) -> bool:
    path_normalized = path.rstrip("/") if path != "/" else path
    if (method, path_normalized) in PUBLIC_PATHS:
        return True
    if method == "OPTIONS":
        return True
    if path == "/" or path.startswith("/assets/"):
        return True
    if method == "GET" and any(path.endswith(ext) for ext in STATIC_EXTENSIONS):
        if not any(path.startswith(prefix) for prefix in API_PATH_PREFIXES):
            return True
    if path.startswith("/parivartak/"):
        return True
    for (pub_method, pub_path) in PUBLIC_PATHS:
        if pub_method == method and pub_path.endswith("/*"):
            prefix = pub_path[:-2]
            if path_normalized == prefix or path_normalized.startswith(prefix + "/"):
                return True
    return False


class JWTAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if _is_public_path(request.method, request.url.path):
            return await call_next(request)
        auth_header = request.headers.get("Authorization")
        if not auth_header or not auth_header.startswith("Bearer "):
            return JSONResponse(status_code=401, content={"detail": "Authentication required"})
        token = auth_header[7:].strip()
        username = verify_token(token)
        if not username:
            return JSONResponse(status_code=401, content={"detail": "Invalid or expired token"})
        request.state.username = username
        return await call_next(request)


class CorrelationIDMiddleware:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return

        headers = dict(scope.get("headers", []))
        cid = headers.get(b"x-correlation-id", b"").decode("latin-1") or str(uuid.uuid4())
        tab_sid = headers.get(b"x-session-id", b"").decode("latin-1") or "-"

        cid_token = set_correlation_id(cid)
        tab_token = set_tab_session_id(tab_sid)

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                mutable = MutableHeaders(scope=message)
                mutable.append("X-Correlation-ID", cid)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            reset_correlation_id(cid_token)
            reset_tab_session_id(tab_token)


origins = [
    "https://assurealpha.azurewebsites.net",
    "https://assurealpha-react.azurewebsites.net",
    FRONTEND_URL,
    f"http://localhost:{FRONTEND_PORT}",
    f"http://localhost:{APP_PORT}",
    f"http://127.0.0.1:{FRONTEND_PORT}",
    f"http://127.0.0.1:{APP_PORT}",
    "http://43.205.118.130",
    f"http://43.205.118.130:{FRONTEND_PORT}",
    f"http://43.205.118.130:{APP_PORT}",
    "http://43.205.118.130:80",
]
app.add_middleware(GZipMiddleware, minimum_size=512)
app.add_middleware(JWTAuthMiddleware)
app.add_middleware(CorrelationIDMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["*"],
)
app.include_router(legacy_router)
app.include_router(enhanced_jira_router)
app.include_router(jira_config_router)
app.include_router(system_settings_router)
app.include_router(react_router)
app.include_router(script_generation_router)
app.include_router(workflow_router)
app.include_router(chatbot_router)
app.include_router(insights_router)
app.include_router(react_compat_router)



PARIVARTAK_URL = f"http://127.0.0.1:{PARIVARTAK_CLIENT_PORT}"
PARIVARTAK_SERVER_URL = f"http://127.0.0.1:{PARIVARTAK_SERVER_PORT}"
parivartak_client = httpx.AsyncClient(timeout=300.0)
EXCLUDED_HEADERS = {'content-length', 'transfer-encoding', 'connection'}


@app.api_route("/parivartak/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def parivartak_proxy(path: str, request: Request):
    try:
        target_url = f"{PARIVARTAK_URL}/{path}"
        if request.query_params:
            target_url += f"?{request.query_params}"
        
        headers = dict(request.headers)
        headers.pop("host", None)
        headers.pop("content-length", None)
        
        content = await request.body()
        
        response = await parivartak_client.request(
            method=request.method,
            url=target_url,
            headers=headers,
            content=content,
        )
        
        response_headers = {k: v for k, v in response.headers.items() if k.lower() not in EXCLUDED_HEADERS}
        
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=response_headers,
            media_type=response.headers.get("content-type"),
        )
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Parivartak client not available")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Parivartak proxy error: {str(e)}")


@app.api_route("/parivartak-api/{path:path}", methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS", "HEAD"])
async def parivartak_api_proxy(path: str, request: Request):
    try:
        target_url = f"{PARIVARTAK_SERVER_URL}/{path}"
        if request.query_params:
            target_url += f"?{request.query_params}"
        
        headers = dict(request.headers)
        headers.pop("host", None)
        headers.pop("content-length", None)
        
        content = await request.body()
        
        response = await parivartak_client.request(
            method=request.method,
            url=target_url,
            headers=headers,
            content=content,
        )
        
        response_headers = {k: v for k, v in response.headers.items() if k.lower() not in EXCLUDED_HEADERS}
        
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=response_headers,
            media_type=response.headers.get("content-type"),
        )
    except httpx.ConnectError:
        raise HTTPException(status_code=503, detail="Parivartak API not available")
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"Parivartak API proxy error: {str(e)}")


@app.get("/api")
@app.get("/api/")
def api_root():
    return {
        "service": "AssureAlpha Backend API",
        "version": "2.0.0",
        "description": "React-compatible backend",
        "app_type": "app_react.py",
        "server_start_time": datetime.now().isoformat(),
        "endpoints": {"health": "/health", "react_api": "/api/*", "legacy_api": "/*"},
        "react_endpoints": [
            "/api/login",
            "/api/logout",
            "/api/check-auth",
            "/api/generate-from-paste",
            "/api/generate-from-upload",
            "/api/generate-from-jira",
            "/api/amplify-tests",
            "/api/coverage-analysis",
            "/api/duplication-analysis",
            "/api/domains",
            "/api/admin-users",
            "/api/jira-instances",
            "/api/system-settings",
            "/api/generate-test-data",
        ],
    }


BASE_DIR = Path(__file__).parent.parent
STATIC_DIR = Path(__file__).parent / "static"
REACT_BUILD_DIR = (
    STATIC_DIR if STATIC_DIR.exists() else BASE_DIR / "react_frontend" / "dist"
)
if REACT_BUILD_DIR.exists():
    assets_dir = REACT_BUILD_DIR / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_react_app(full_path: str, request: Request):
        if (
            full_path.startswith("api/")
            or full_path.startswith("docs")
            or full_path.startswith("openapi.json")
            or full_path.startswith("redoc")
        ):
            from fastapi import HTTPException

            raise HTTPException(status_code=404, detail="Not found")
        if not full_path or full_path == "/":
            full_path = "index.html"
        file_path = REACT_BUILD_DIR / full_path
        if (
            file_path.exists()
            and file_path.is_file()
            and (
                file_path.suffix
                in [
                    ".html",
                    ".js",
                    ".css",
                    ".json",
                    ".ico",
                    ".svg",
                    ".png",
                    ".jpg",
                    ".jpeg",
                    ".woff",
                    ".woff2",
                    ".ttf",
                    ".eot",
                ]
            )
        ):
            return FileResponse(str(file_path))
        index_file = REACT_BUILD_DIR / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="React app not found")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="AssureAlpha Backend Server")
    parser.add_argument(
        "--reload",
        action="store_true",
        default=False,
        help="Enable auto-reload on code changes (creates parent watcher process)",
    )
    parser.add_argument(
        "--host",
        type=str,
        default=None,
        help=f"Host to bind to (default: {APP_HOST} from config_file.py)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"Port to bind to (default: {APP_PORT} from config_file.py)",
    )
    args = parser.parse_args()
    session_id = get_session_id()
    log_file = os.path.join(
        os.path.dirname(os.path.dirname(__file__)), "logs", "session_*.log"
    )
    startup_log = putlog("AppStartup")
    startup_log.info(
        f"Starting AssureAlpha React-Compatible Backend - Session: {session_id}"
    )
    port = args.port or APP_PORT
    host = args.host or APP_HOST
    use_reload = args.reload
    print("=" * 80)
    print("  AssureAlpha React-Compatible Backend")
    print("=" * 80)
    print(f"  Session ID: {session_id}")
    print("  Log File: Check logs/ directory")
    print(f"  Backend URL: http://{host}:{port} (from config_file.py)")
    print(f"  Frontend URL: {FRONTEND_URL} (from config_file.py)")
    print(f"  API Docs: http://localhost:{port}/docs")
    if use_reload:
        print("  Reload Mode: ENABLED (parent watcher + worker process)")
    else:
        print("  Reload Mode: DISABLED (single process)")
    print("=" * 80)
    print("\n  React-Compatible Endpoints:")
    print("    POST /api/login")
    print("    POST /api/generate-from-paste")
    print("    POST /api/generate-from-upload")
    print("    GET  /api/domains")
    print("    ... and more (see /docs for full list)")
    print("\n  Original Endpoints:")
    print("    POST /generate")
    print("    POST /upload-requirement/")
    print("    GET  /domains")
    print("    ... (all existing endpoints still work)")
    print("=" * 80)
    print("\n")
    uvicorn.run(
        "app_react:app" if use_reload else app,
        reload=use_reload,
        host=host,
        port=port,
        loop="asyncio",
    )
