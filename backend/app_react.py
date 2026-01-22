import argparse
import asyncio
import os
import sys
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn
from api import react_routes
from api.enhanced_jira_routes import enhanced_jira_router
from api.jira_config_routes import jira_config_router
from api.react_routes import legacy_router
from api.react_routes import router as react_router
from api.script_generation_routes import router as script_generation_router
from api.system_settings_routes import system_settings_router
from api.workflow_routes import router as workflow_router
from chatbot.routes import router as chatbot_router
from config.config_file import APP_HOST, APP_PORT, FRONTEND_URL, PARIVARTAK_CLIENT_PORT, PARIVARTAK_SERVER_PORT
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from logger import get_session_id, putlog, reset_session
import httpx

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
    yield


app = FastAPI(
    title="AssureAlpha Backend API",
    description="Backend API with React-compatible endpoints",
    version="2.0.0",
    lifespan=lifespan,
)
origins = [
    "https://assurealpha.azurewebsites.net",
    "https://assurealpha-react.azurewebsites.net",
    FRONTEND_URL,
    "http://localhost:3000",
    "http://localhost:9000",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:9000",
    "http://43.205.118.130",
    "http://43.205.118.130:3000",
    "http://43.205.118.130:9000",
    "http://43.205.118.130:80",
]
app.add_middleware(GZipMiddleware, minimum_size=512)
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

    def start_parivartak_services():
        import subprocess
        import threading
        import time

        from config.config_file import PARIVARTAK_CLIENT_PORT

        def run_service(cwd, command, name):
            print(f"[{name}] Starting service in {cwd}...")
            log_file = os.path.join(
                os.path.dirname(os.path.dirname(__file__)),
                "logs",
                f"{name}_service.log",
            )
            os.makedirs(os.path.dirname(log_file), exist_ok=True)
            with open(log_file, "w") as f:
                try:
                    env = os.environ.copy()
                    if "Client" in name:
                        env["PORT"] = str(PARIVARTAK_CLIENT_PORT)
                        env["BROWSER"] = "none"
                    process = subprocess.Popen(
                        command,
                        cwd=cwd,
                        shell=True,
                        stdout=f,
                        stderr=subprocess.STDOUT,
                        env=env,
                    )
                    print(
                        f"[{name}] Service started with PID: {process.pid}. Logs: {log_file}"
                    )
                except Exception as e:
                    print(f"[{name}] Failed to start service: {e}")

        base_dir = os.path.dirname(os.path.abspath(__file__))
        repo_root = os.path.dirname(base_dir)
        parivartak_root = os.path.join(repo_root, "Parivartak")
        server_dir = os.path.join(parivartak_root, "parivartak-azure-open-ai-server")
        client_dir = os.path.join(parivartak_root, "parivartak-azure-open-ai-client")
        if os.path.exists(server_dir) and os.path.exists(client_dir):
            threading.Thread(
                target=run_service,
                args=(server_dir, "npm start", "Parivartak_Server"),
                daemon=True,
            ).start()
            time.sleep(2)
            threading.Thread(
                target=run_service,
                args=(client_dir, "npm start", "Parivartak_Client"),
                daemon=True,
            ).start()
        else:
            print("[Parivartak] Directories not found, skipping auto-start.")

    try:
        print("Attempting to auto-start Parivartak services...")
        start_parivartak_services()
    except Exception as e:
        print(f"Failed to auto-start Parivartak services: {e}")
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
        "app_react:app", reload=use_reload, host=host, port=port, loop="asyncio"
    )
