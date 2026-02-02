from __future__ import annotations

import argparse
import os
import socket
import subprocess
import sys
import threading
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BASE_DIR)

try:
    from config.config_file import (
        APP_PORT,
        BACKEND_URL,
        FRONTEND_PORT,
        FRONTEND_URL,
        PARIVARTAK_CLIENT_PORT,
        PARIVARTAK_SERVER_PORT,
    )
except ImportError:
    APP_PORT = 9000
    BACKEND_URL = "http://localhost:9000"
    FRONTEND_PORT = 3000
    FRONTEND_URL = "http://localhost:3000"
    PARIVARTAK_CLIENT_PORT = 3005
    PARIVARTAK_SERVER_PORT = 5005

PARIVARTAK_SERVER_URL = f"http://localhost:{PARIVARTAK_SERVER_PORT}"
PARIVARTAK_CLIENT_URL = f"http://localhost:{PARIVARTAK_CLIENT_PORT}"
IGNORED_DIRS = {"__pycache__", ".git", "venv", "node_modules", "logs"}
IGNORED_EXTENSIONS = {".log", ".json", ".cache", ".tmp", ".temp", ".pyc", ".pyo"}
IGNORED_PATHS = {
    os.path.join("backend", "jsonfiles"),
    os.path.join("backend", "logs"),
    os.path.join("backend", "templates"),
    os.path.join("backend", "bin"),
    os.path.join("backend", "config"),
    os.path.join("frontend", "logs"),
    os.path.join("frontend", ".vscode"),
    os.path.join("react_frontend", "node_modules"),
    os.path.join("react_frontend", "dist"),
    os.path.join("react_frontend", ".vite"),
    os.path.join("logs"),
    os.path.join("backend", "venv"),
    os.path.join("frontend", "venv"),
    os.path.join("venv"),
    os.path.join("Parivartak", "parivartak-azure-open-ai-server", "node_modules"),
    os.path.join("Parivartak", "parivartak-azure-open-ai-server", "output"),
    os.path.join("Parivartak", "parivartak-azure-open-ai-client", "node_modules"),
    os.path.join("Parivartak", "parivartak-azure-open-ai-client", "build"),
}
IGNORED_FILES = {
    os.path.join("frontend", "test_login_system.py"),
    os.path.join("backend", "utils", "jira_config_manager.py"),
    os.path.join("backend", "json_to_aws_uploader.py"),
    os.path.join("backend", "api", "amplify_utils.py"),
    os.path.join("backend", "api", "react_routes.py"),
    os.path.join("backend", "connectors", "jira_connector.py"),
    os.path.join("backend", "utilities", "prompts.py"),
    os.path.join("backend", "chatbot", "file_search.py"),
    os.path.join("backend", "chatbot", "service.py"),
    os.path.join("backend", "chatbot", "embeddings.py"),
}


def now_ts() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def print_log(name: str, msg: str, color_code: str = "36") -> None:
    try:
        sys.stdout.write(f"\x1b[{color_code}m[{now_ts()}] [{name}] {msg}\x1b[0m\n")
        sys.stdout.flush()
    except UnicodeEncodeError:
        clean_msg = msg.encode("ascii", "replace").decode("ascii")
        sys.stdout.write(f"[{now_ts()}] [{name}] {clean_msg}\n")
        sys.stdout.flush()


def setup_platform_environment() -> None:
    os.environ["PYTHONIOENCODING"] = "utf-8"
    os.environ["PYTHONUTF8"] = "1"
    if sys.platform.startswith("win"):
        try:
            subprocess.run(
                ["chcp", "65001"], shell=True, capture_output=True, timeout=2
            )
        except Exception:
            pass
    elif sys.platform.startswith(("darwin", "linux")):
        os.environ.setdefault("LC_ALL", "en_US.UTF-8")
        os.environ.setdefault("LANG", "en_US.UTF-8")


def get_platform_commands() -> Dict[str, List[str]]:
    commands: Dict[str, List[str]] = {}
    venv_paths = [
        os.path.join(BASE_DIR, "..", "venv", "Scripts", "python.exe"),
        os.path.join(BASE_DIR, "..", "venv", "bin", "python"),
        os.path.join(BASE_DIR, "venv", "Scripts", "python.exe"),
        os.path.join(BASE_DIR, "venv", "bin", "python"),
    ]
    python_cmd = None
    for venv_path in venv_paths:
        abs_path = os.path.abspath(venv_path)
        if os.path.exists(abs_path):
            python_cmd = abs_path
            print_log("watcher", f"✓ Found virtual environment: {abs_path}", "32")
            break
    if not python_cmd:
        python_candidates = [sys.executable, "python3", "python", "py"]
        for cand in python_candidates:
            try:
                proc = subprocess.run(
                    [cand, "--version"], capture_output=True, text=True, timeout=3
                )
                if proc.returncode == 0:
                    python_cmd = cand
                    print_log("watcher", f"Using system Python: {cand}", "33")
                    break
            except Exception:
                continue
        if not python_cmd:
            python_cmd = sys.executable
    commands["python"] = [python_cmd]
    npm_candidates = ["npm", "npm.cmd"] if sys.platform.startswith("win") else ["npm"]
    npm_cmd = None
    for cand in npm_candidates:
        try:
            proc = subprocess.run(
                [cand, "--version"], capture_output=True, text=True, timeout=3
            )
            if proc.returncode == 0:
                npm_cmd = cand
                break
        except Exception:
            continue
    if not npm_cmd:
        npm_cmd = "npm"
    commands["npm"] = [npm_cmd]
    return commands


def kill_process_on_port(port: int) -> bool:
    start_time = time.time()
    while time.time() - start_time < 10:
        try:
            if sys.platform.startswith("win"):
                result = subprocess.run(
                    ["netstat", "-ano"], capture_output=True, text=True, timeout=5
                )
                pids = []
                for line in result.stdout.splitlines():
                    if f":{port}" in line and "LISTENING" in line:
                        parts = line.split()
                        if parts:
                            pid = parts[-1]
                            if pid.isdigit() and pid not in pids and pid != "0":
                                pids.append(pid)
                if not pids:
                    return True
                for pid in pids:
                    print_log(
                        "watcher", f"🔪 Killing process {pid} on port {port}", "33"
                    )
                    subprocess.run(
                        ["taskkill", "/F", "/PID", pid], capture_output=True, timeout=5
                    )
            else:
                result = subprocess.run(
                    ["lsof", "-ti", f":{port}"], capture_output=True, text=True, timeout=5
                )
                pids = result.stdout.strip().split()
                if not pids:
                    return True
                for pid in pids:
                    print_log(
                        "watcher", f"🔪 Killing process {pid} on port {port}", "33"
                    )
                    subprocess.run(["kill", "-9", pid], timeout=5)
            time.sleep(1)
        except Exception as e:
            print_log("watcher", f"Error killing process on port {port}: {e}", "33")
            time.sleep(1)
    return False


def wait_for_port(host: str, port: int, timeout: int = 60) -> bool:
    addresses = ["127.0.0.1", "localhost"]
    try:
        local_ip = socket.gethostbyname(socket.gethostname())
        addresses.append(local_ip)
    except Exception:
        pass
    start = time.time()
    tcp_ready = False
    while time.time() - start < timeout:
        for addr in addresses:
            try:
                with socket.create_connection((addr, port), timeout=1):
                    tcp_ready = True
                    break
            except OSError:
                continue
        if tcp_ready:
            break
        time.sleep(0.5)
    if not tcp_ready:
        return False
    time.sleep(2)
    import urllib.request

    http_ready = False
    start = time.time()
    http_timeout = min(timeout - (time.time() - start), 30)
    while time.time() - start < http_timeout:
        for addr in addresses:
            try:
                url = f"http://{addr}:{port}/"
                req = urllib.request.Request(url)
                req.add_header("User-Agent", "start_servers.py")
                with urllib.request.urlopen(req, timeout=3) as response:
                    if response.getcode() in (200, 404, 405, 500):
                        http_ready = True
                        break
            except (urllib.error.URLError, OSError, Exception):
                continue
        if http_ready:
            return True
        time.sleep(0.5)
    return tcp_ready


class RestartHandler(FileSystemEventHandler):
    backend_ready = False
    frontend_ready = False
    browser_opened = False
    lock = threading.Lock()
    file_hash_cache: dict[str, str] = {}

    def __init__(
        self,
        command: Sequence[str],
        name: str,
        color_code: str,
        watch_dir: str,
        delay_start: float = 0,
        debug: bool = False,
        url: Optional[str] = None,
        port: Optional[int] = None,
        restart_cooldown: float = 5,
    ):
        super().__init__()
        self.command = list(command)
        self.name = name
        self.color_code = color_code
        self.watch_dir = watch_dir
        self.delay_start = delay_start
        self.debug = debug
        self.url = url
        self.port = port
        self.restart_cooldown = restart_cooldown
        self.process: Optional[subprocess.Popen] = None
        self.thread: Optional[threading.Thread] = None
        self.last_restart = 0
        self.retry_count = 0
        self.max_retries = 3
        self.start_process(initial=True)

    def stream_output(self, process: subprocess.Popen) -> None:
        assert process.stdout is not None
        for raw_line in iter(process.stdout.readline, b""):
            line = raw_line.decode("utf-8", errors="replace").rstrip("\n")
            print_log(self.name, line, self.color_code)
        process.stdout.close()

    def start_process(self, initial: bool = False) -> None:
        if self.process:
            self.stop_process()
            time.sleep(1)
            if self.port:
                kill_process_on_port(self.port)
                time.sleep(2)
        if initial and self.delay_start > 0:
            print_log(
                self.name, f"Waiting {self.delay_start}s before starting...", "33"
            )
            time.sleep(self.delay_start)
        if self.retry_count > 0 and self.port:
            print_log(
                self.name,
                f"🔄 Retry attempt {self.retry_count}/{self.max_retries}",
                "33",
            )
            kill_process_on_port(self.port)
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        if sys.platform.startswith("win"):
            env["PYTHONLEGACYWINDOWSSTDIO"] = "1"
        env["DEV_RELOADER"] = "false"
        kwargs = dict(
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            cwd=self.watch_dir,
            env=env,
        )
        try:
            self.process = subprocess.Popen(self.command, **kwargs)
            self.thread = threading.Thread(
                target=self.stream_output, args=(self.process,)
            )
            self.thread.daemon = True
            self.thread.start()
            print_log(self.name, f"Started: {' '.join(self.command)}", self.color_code)
            if self.port:
                threading.Thread(target=self._check_server_ready, daemon=True).start()
            self.retry_count = 0
        except Exception as e:
            print_log(self.name, f"Error starting process: {e}", "31")
            if self.retry_count < self.max_retries:
                self.retry_count += 1
                print_log(self.name, "Starting retry in 3 seconds...", "33")
                time.sleep(3)
                self.start_process(initial=initial)
            else:
                print_log(
                    self.name, f"Failed to start after {self.max_retries} retries", "31"
                )
                self.retry_count = 0

    def _check_server_ready(self):
        time.sleep(2)
        if not wait_for_port("localhost", self.port, timeout=90):
            print_log(
                self.name, f"Port {self.port} not responding within timeout.", "33"
            )
            self.stop_process()
            if self.retry_count < self.max_retries:
                self.retry_count += 1
                retry_msg = f"🔄 Server failed to start. Retrying... ({self.retry_count}/{self.max_retries})"
                print_log(self.name, retry_msg, "33")
                kill_process_on_port(self.port)
                time.sleep(2)
                self.start_process()
            else:
                print_log(
                    self.name,
                    f"Server failed to start after {self.max_retries} attempts",
                    "31",
                )
                self.retry_count = 0
            return
        with RestartHandler.lock:
            if "backend" in self.name.lower():
                RestartHandler.backend_ready = True
            elif "frontend" in self.name.lower():
                RestartHandler.frontend_ready = True
            if (
                RestartHandler.backend_ready
                and RestartHandler.frontend_ready
                and (not RestartHandler.browser_opened)
            ):
                RestartHandler.browser_opened = True
                print_log(
                    "watcher",
                    "Both servers are up — opening React app in browser...",
                    "32",
                )
                time.sleep(2)
                webbrowser.open_new_tab(FRONTEND_URL)

    def stop_process(self) -> None:
        if not self.process:
            return
        try:
            self.process.terminate()
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
        self.process = None

    def should_ignore(self, path: str) -> bool:
        norm_path = os.path.abspath(path)
        rel_path = os.path.relpath(norm_path, BASE_DIR)
        for ignored_file in IGNORED_FILES:
            abs_ignored = os.path.abspath(os.path.join(BASE_DIR, ignored_file))
            try:
                if os.path.samefile(norm_path, abs_ignored):
                    return True
            except FileNotFoundError:
                pass
        for ignored_dir in IGNORED_PATHS:
            abs_ignored_dir = os.path.abspath(os.path.join(BASE_DIR, ignored_dir))
            if norm_path.startswith(abs_ignored_dir):
                return True
        if any((d in norm_path for d in IGNORED_DIRS)):
            return True
        if os.path.splitext(path)[1].lower() in IGNORED_EXTENSIONS:
            return True
        for ignored in IGNORED_PATHS:
            if rel_path.startswith(ignored):
                return True
        return False

    def _get_file_hash(self, path: str) -> str:
        import hashlib

        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                content = f.read()
            normalized = "".join(content.split())
            return hashlib.md5(normalized.encode("utf-8")).hexdigest()
        except (OSError, FileNotFoundError):
            return ""

    def _file_content_changed(self, path: str) -> bool:
        new_hash = self._get_file_hash(path)
        old_hash = RestartHandler.file_hash_cache.get(path)
        if new_hash and new_hash != old_hash:
            RestartHandler.file_hash_cache[path] = new_hash
            return True
        return False

    def restart_allowed(self) -> bool:
        return time.time() - self.last_restart > self.restart_cooldown

    def on_modified(self, event):
        if event.is_directory:
            return
        if self.should_ignore(event.src_path):
            if self.debug:
                print_log(self.name, f"Ignored change: {event.src_path}", "90")
            return
        if not event.src_path.endswith(".py"):
            return
        if not self._file_content_changed(event.src_path):
            if self.debug:
                print_log(self.name, f"No content change: {event.src_path}", "90")
            return
        if not self.restart_allowed():
            return
        self.last_restart = time.time()
        print_log(
            self.name, f"Restarting due to content change: {event.src_path}", "33"
        )
        self.start_process()


def watch_and_run(
    command,
    name,
    color,
    directory,
    delay_start=0,
    debug=False,
    url=None,
    port=None,
    restart_cooldown=5,
):
    handler = RestartHandler(
        command,
        name,
        color,
        directory,
        delay_start,
        debug,
        url,
        port,
        restart_cooldown,
    )
    observer = Observer()
    observer.schedule(handler, directory, recursive=True)
    observer.start()
    return (handler, observer)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Start React backend (FastAPI), React frontend (Vite), and Parivartak servers with auto-reload"
    )
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    parser.add_argument(
        "--no-parivartak",
        action="store_true",
        help="Skip starting Parivartak servers",
    )
    args = parser.parse_args()
    setup_platform_environment()
    print_log("watcher", "=" * 60, "36")
    print_log("watcher", "  AssureAlpha - React App Launcher", "36")
    print_log("watcher", "=" * 60, "36")
    print_log("watcher", f"Platform: {sys.platform}", "36")
    commands = get_platform_commands()
    print_log("watcher", f"Using Python: {' '.join(commands['python'])}", "36")
    print_log("watcher", f"Using npm: {' '.join(commands['npm'])}", "36")
    backend_dir = os.path.join(BASE_DIR, "backend")
    frontend_dir = os.path.join(BASE_DIR, "react_frontend")
    parivartak_server_dir = os.path.join(
        BASE_DIR, "Parivartak", "parivartak-azure-open-ai-server"
    )
    parivartak_client_dir = os.path.join(
        BASE_DIR, "Parivartak", "parivartak-azure-open-ai-client"
    )
    if not os.path.exists(backend_dir):
        print_log("watcher", f"Error: Backend directory not found: {backend_dir}", "31")
        sys.exit(1)
    if not os.path.exists(frontend_dir):
        print_log(
            "watcher",
            f"Error: React frontend directory not found: {frontend_dir}",
            "31",
        )
        sys.exit(1)
    node_modules = os.path.join(frontend_dir, "node_modules")
    if not os.path.exists(node_modules):
        print_log("watcher", "node_modules not found. Running 'npm install'...", "33")
        try:
            subprocess.run(commands["npm"] + ["install"], cwd=frontend_dir, check=True)
            print_log("watcher", "npm install completed", "32")
        except subprocess.CalledProcessError:
            print_log(
                "watcher",
                "npm install failed. Please run 'npm install' manually.",
                "31",
            )
            sys.exit(1)

    # Check Parivartak dependencies if not skipping Parivartak
    parivartak_handlers = []
    parivartak_observers = []
    start_parivartak = not args.no_parivartak and os.path.exists(parivartak_server_dir)

    if start_parivartak:
        # Check and install Parivartak server dependencies
        parivartak_server_node_modules = os.path.join(
            parivartak_server_dir, "node_modules"
        )
        if not os.path.exists(parivartak_server_node_modules):
            print_log(
                "watcher",
                "Parivartak server node_modules not found. Running 'npm install'...",
                "33",
            )
            try:
                subprocess.run(
                    commands["npm"] + ["install"], cwd=parivartak_server_dir, check=True
                )
                print_log("watcher", "Parivartak server npm install completed", "32")
            except subprocess.CalledProcessError:
                print_log(
                    "watcher",
                    "Parivartak server npm install failed. Skipping Parivartak.",
                    "31",
                )
                start_parivartak = False

        # Check and install Parivartak client dependencies
        if start_parivartak and os.path.exists(parivartak_client_dir):
            parivartak_client_node_modules = os.path.join(
                parivartak_client_dir, "node_modules"
            )
            if not os.path.exists(parivartak_client_node_modules):
                print_log(
                    "watcher",
                    "Parivartak client node_modules not found. Running 'npm install'...",
                    "33",
                )
                try:
                    subprocess.run(
                        commands["npm"] + ["install"],
                        cwd=parivartak_client_dir,
                        check=True,
                    )
                    print_log("watcher", "Parivartak client npm install completed", "32")
                except subprocess.CalledProcessError:
                    print_log(
                        "watcher",
                        "Parivartak client npm install failed. Skipping Parivartak client.",
                        "31",
                    )

    backend_cmd = commands["python"] + ["app_react.py"]
    frontend_cmd = commands["npm"] + ["run", "dev"]
    parivartak_server_cmd = commands["npm"] + ["start"]
    parivartak_client_cmd = commands["npm"] + ["start"]

    print_log("watcher", "", "36")
    print_log("watcher", "Starting servers...", "36")
    print_log(
        "watcher", f"  Backend:           {BACKEND_URL} (FastAPI with React endpoints)", "36"
    )
    print_log("watcher", f"  Frontend:          {FRONTEND_URL} (React + Vite)", "36")
    if start_parivartak:
        print_log(
            "watcher",
            f"  Parivartak Server: {PARIVARTAK_SERVER_URL} (Node.js Express)",
            "35",
        )
        print_log(
            "watcher",
            f"  Parivartak Client: {PARIVARTAK_CLIENT_URL} (React)",
            "35",
        )
    print_log("watcher", "", "36")
    print_log("watcher", "🧹 Clearing ports before starting...", "36")
    kill_process_on_port(APP_PORT)
    kill_process_on_port(FRONTEND_PORT)
    if start_parivartak:
        kill_process_on_port(PARIVARTAK_SERVER_PORT)
        kill_process_on_port(PARIVARTAK_CLIENT_PORT)

    (backend_handler, backend_observer) = watch_and_run(
        backend_cmd,
        "backend",
        "34",
        backend_dir,
        debug=args.debug,
        url=BACKEND_URL,
        port=APP_PORT,
        restart_cooldown=30,
    )
    (frontend_handler, frontend_observer) = watch_and_run(
        frontend_cmd,
        "frontend",
        "32",
        frontend_dir,
        delay_start=6,
        debug=args.debug,
        url=FRONTEND_URL,
        port=FRONTEND_PORT,
    )

    # Start Parivartak servers
    if start_parivartak:
        (parivartak_server_handler, parivartak_server_observer) = watch_and_run(
            parivartak_server_cmd,
            "parivartak-server",
            "35",
            parivartak_server_dir,
            delay_start=2,
            debug=args.debug,
            url=PARIVARTAK_SERVER_URL,
            port=PARIVARTAK_SERVER_PORT,
        )
        parivartak_handlers.append(parivartak_server_handler)
        parivartak_observers.append(parivartak_server_observer)

        if os.path.exists(parivartak_client_dir):
            (parivartak_client_handler, parivartak_client_observer) = watch_and_run(
                parivartak_client_cmd,
                "parivartak-client",
                "33",
                parivartak_client_dir,
                delay_start=4,
                debug=args.debug,
                url=PARIVARTAK_CLIENT_URL,
                port=PARIVARTAK_CLIENT_PORT,
            )
            parivartak_handlers.append(parivartak_client_handler)
            parivartak_observers.append(parivartak_client_observer)

    print_log("watcher", "=" * 60, "36")
    print_log("watcher", "  Watching for file changes. Press Ctrl+C to stop.", "36")
    print_log("watcher", "=" * 60, "36")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print_log("watcher", "Stopping processes...", "33")
    finally:
        backend_handler.stop_process()
        frontend_handler.stop_process()
        for handler in parivartak_handlers:
            handler.stop_process()
        backend_observer.stop()
        frontend_observer.stop()
        for observer in parivartak_observers:
            observer.stop()
        backend_observer.join()
        frontend_observer.join()
        for observer in parivartak_observers:
            observer.join()
        print_log("watcher", "Shutdown complete.", "36")


if __name__ == "__main__":
    main()

