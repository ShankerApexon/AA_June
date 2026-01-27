import logging
import os
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional, Tuple

_parivartak_server_process: Optional[subprocess.Popen] = None
_parivartak_client_process: Optional[subprocess.Popen] = None
_startup_lock = threading.Lock()
_is_started = False

_logs_dir = Path(__file__).parent.parent.parent / "logs"
_logs_dir.mkdir(exist_ok=True)

_logger = logging.getLogger("Parivartak")
_logger.setLevel(logging.DEBUG)

if not _logger.handlers:
    _file_handler = logging.FileHandler(
        _logs_dir / "Parivartak_Manager.log",
        mode="a",
        encoding="utf-8"
    )
    _file_handler.setLevel(logging.DEBUG)
    _file_handler.setFormatter(logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    ))
    _logger.addHandler(_file_handler)
    
    _console_handler = logging.StreamHandler(sys.stdout)
    _console_handler.setLevel(logging.INFO)
    _console_handler.setFormatter(logging.Formatter(
        "[Parivartak] %(levelname)s: %(message)s"
    ))
    _logger.addHandler(_console_handler)


def get_parivartak_dirs() -> Tuple[Optional[Path], Optional[Path]]:
    base_dir = Path(__file__).parent.parent.parent
    parivartak_root = base_dir / "Parivartak"
    server_dir = parivartak_root / "parivartak-azure-open-ai-server"
    client_dir = parivartak_root / "parivartak-azure-open-ai-client"
    server_exists = server_dir.exists() and (server_dir / "package.json").exists()
    client_exists = client_dir.exists() and (client_dir / "package.json").exists()
    return (server_dir if server_exists else None, client_dir if client_exists else None)


def is_port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def kill_process_on_port(port: int) -> bool:
    try:
        if sys.platform.startswith("win"):
            result = subprocess.run(
                ["netstat", "-ano"], capture_output=True, text=True, timeout=5
            )
            for line in result.stdout.splitlines():
                if f":{port}" in line and "LISTENING" in line:
                    parts = line.split()
                    if parts:
                        pid = parts[-1]
                        if pid.isdigit() and pid != "0":
                            _logger.info(f"Killing process PID={pid} on port {port}")
                            subprocess.run(
                                ["taskkill", "/F", "/PID", pid],
                                capture_output=True, timeout=5
                            )
            time.sleep(1)
            port_freed = not is_port_in_use(port)
            if port_freed:
                _logger.info(f"Port {port} successfully freed")
            else:
                _logger.warning(f"Port {port} still in use after kill attempt")
            return port_freed
        else:
            result = subprocess.run(
                ["lsof", "-ti", f":{port}"], capture_output=True, text=True, timeout=5
            )
            pids = result.stdout.strip().split()
            for pid in pids:
                if pid:
                    _logger.info(f"Killing process PID={pid} on port {port}")
                    subprocess.run(["kill", "-9", pid], timeout=5)
            time.sleep(1)
            port_freed = not is_port_in_use(port)
            if port_freed:
                _logger.info(f"Port {port} successfully freed")
            else:
                _logger.warning(f"Port {port} still in use after kill attempt")
            return port_freed
    except Exception as e:
        _logger.error(f"Error killing process on port {port}: {e}")
        return False


def get_npm_command() -> str:
    if sys.platform.startswith("win"):
        return "npm.cmd"
    return "npm"


_log_file_handles = {}

def _run_service(cwd: Path, command: str, name: str, port: int) -> Optional[subprocess.Popen]:
    global _log_file_handles
    log_file = _logs_dir / f"{name}_service.log"
    try:
        _logger.debug(f"Preparing to start {name} in directory: {cwd}")
        _logger.debug(f"Command: {command}")
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        if "Client" in name:
            env["PORT"] = str(port)
            env["BROWSER"] = "none"
            _logger.debug(f"Client environment: PORT={port}, BROWSER=none")
        
        if name in _log_file_handles:
            try:
                _log_file_handles[name].close()
            except:
                pass
        
        f = open(log_file, "w", encoding="utf-8", buffering=1)
        _log_file_handles[name] = f
        
        f.write(f"=== {name} Service Log ===\n")
        f.write(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Working directory: {cwd}\n")
        f.write(f"Command: {command}\n")
        f.write(f"Port: {port}\n")
        f.write("=" * 50 + "\n\n")
        f.flush()
        
        process = subprocess.Popen(
            command,
            cwd=str(cwd),
            shell=True,
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
        )
        _logger.info(f"{name} started successfully - PID: {process.pid}, Port: {port}")
        _logger.debug(f"{name} log file: {log_file}")
        return process
    except FileNotFoundError as e:
        _logger.error(f"{name} failed to start - Command not found: {e}")
        return None
    except PermissionError as e:
        _logger.error(f"{name} failed to start - Permission denied: {e}")
        return None
    except Exception as e:
        _logger.error(f"{name} failed to start - Unexpected error: {type(e).__name__}: {e}")
        return None


def start_parivartak_services(
    server_port: int = 5005,
    client_port: int = 3005,
    force_restart: bool = True
) -> bool:
    global _parivartak_server_process, _parivartak_client_process, _is_started
    
    if os.environ.get("PARIVARTAK_MANAGED_EXTERNALLY") == "1":
        _logger.info("Parivartak managed by start_servers.py, skipping internal startup")
        return True
    
    with _startup_lock:
        _logger.info("=" * 50)
        _logger.info("Starting Parivartak Services")
        _logger.info(f"Server Port: {server_port}, Client Port: {client_port}")
        _logger.info("=" * 50)
        
        if _is_started and not force_restart:
            _logger.info("Services already started in this process, skipping")
            return True
        
        server_dir, client_dir = get_parivartak_dirs()
        if not server_dir:
            _logger.warning("Server directory not found, skipping auto-start")
            _logger.debug(f"Expected server dir: Parivartak/parivartak-azure-open-ai-server")
            return False
        
        _logger.debug(f"Server directory: {server_dir}")
        _logger.debug(f"Client directory: {client_dir}")
        
        npm_cmd = get_npm_command()
        _logger.debug(f"Using npm command: {npm_cmd}")
        
        server_running = is_port_in_use(server_port)
        client_running = is_port_in_use(client_port)
        
        _logger.debug(f"Port {server_port} in use: {server_running}")
        _logger.debug(f"Port {client_port} in use: {client_running}")
        
        if server_running:
            _logger.info(f"Stopping existing server on port {server_port}")
            kill_process_on_port(server_port)
        if client_running:
            _logger.info(f"Stopping existing client on port {client_port}")
            kill_process_on_port(client_port)
        
        _logger.info(f"Starting Parivartak Server on port {server_port}")
        _parivartak_server_process = _run_service(
            server_dir, f"{npm_cmd} start", "Parivartak_Server", server_port
        )
        
        if _parivartak_server_process:
            _logger.info("Waiting 3 seconds for server to initialize...")
            time.sleep(3)
            if is_port_in_use(server_port):
                _logger.info(f"Server is responding on port {server_port}")
            else:
                _logger.warning(f"Server may not be fully ready on port {server_port}")
        else:
            _logger.error("Failed to start Parivartak Server")
            return False
        
        if client_dir:
            _logger.info(f"Starting Parivartak Client on port {client_port}")
            _parivartak_client_process = _run_service(
                client_dir, f"{npm_cmd} start", "Parivartak_Client", client_port
            )
            if not _parivartak_client_process:
                _logger.warning("Failed to start Parivartak Client")
        else:
            _logger.info("Client directory not found, skipping client startup")
        
        _is_started = True
        _logger.info("Parivartak Services startup complete")
        return True


def stop_parivartak_services() -> None:
    global _parivartak_server_process, _parivartak_client_process, _is_started, _log_file_handles
    with _startup_lock:
        _logger.info("=" * 50)
        _logger.info("Stopping Parivartak Services")
        _logger.info("=" * 50)
        
        if _parivartak_client_process:
            client_pid = _parivartak_client_process.pid
            _logger.info(f"Stopping Parivartak Client (PID: {client_pid})")
            try:
                _parivartak_client_process.terminate()
                _parivartak_client_process.wait(timeout=5)
                _logger.info(f"Client terminated gracefully (PID: {client_pid})")
            except subprocess.TimeoutExpired:
                _logger.warning(f"Client did not terminate gracefully, forcing kill (PID: {client_pid})")
                try:
                    _parivartak_client_process.kill()
                    _logger.info(f"Client force killed (PID: {client_pid})")
                except Exception as e:
                    _logger.error(f"Failed to kill client (PID: {client_pid}): {e}")
            except Exception as e:
                _logger.error(f"Error stopping client: {e}")
            _parivartak_client_process = None
        else:
            _logger.debug("No client process to stop")
        
        if _parivartak_server_process:
            server_pid = _parivartak_server_process.pid
            _logger.info(f"Stopping Parivartak Server (PID: {server_pid})")
            try:
                _parivartak_server_process.terminate()
                _parivartak_server_process.wait(timeout=5)
                _logger.info(f"Server terminated gracefully (PID: {server_pid})")
            except subprocess.TimeoutExpired:
                _logger.warning(f"Server did not terminate gracefully, forcing kill (PID: {server_pid})")
                try:
                    _parivartak_server_process.kill()
                    _logger.info(f"Server force killed (PID: {server_pid})")
                except Exception as e:
                    _logger.error(f"Failed to kill server (PID: {server_pid}): {e}")
            except Exception as e:
                _logger.error(f"Error stopping server: {e}")
            _parivartak_server_process = None
        else:
            _logger.debug("No server process to stop")
        
        for name, handle in list(_log_file_handles.items()):
            try:
                handle.close()
                _logger.debug(f"Closed log file handle for {name}")
            except:
                pass
        _log_file_handles.clear()
        
        _is_started = False
        _logger.info("Parivartak Services stopped")


def start_parivartak_async(server_port: int = 5005, client_port: int = 3005) -> None:
    _logger.debug(f"Starting Parivartak services asynchronously (server: {server_port}, client: {client_port})")
    thread = threading.Thread(
        target=start_parivartak_services,
        args=(server_port, client_port),
        daemon=True
    )
    thread.start()
    _logger.debug(f"Async startup thread created: {thread.name}")


def get_service_status() -> dict:
    server_running = _parivartak_server_process is not None and _parivartak_server_process.poll() is None
    client_running = _parivartak_client_process is not None and _parivartak_client_process.poll() is None
    return {
        "server": {
            "running": server_running,
            "pid": _parivartak_server_process.pid if server_running else None
        },
        "client": {
            "running": client_running,
            "pid": _parivartak_client_process.pid if client_running else None
        },
        "is_started": _is_started
    }


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="Parivartak Service Manager")
    parser.add_argument("--server-port", type=int, default=5005)
    parser.add_argument("--client-port", type=int, default=3005)
    parser.add_argument("--stop", action="store_true", help="Stop services")
    parser.add_argument("--status", action="store_true", help="Show service status")
    args = parser.parse_args()
    
    if args.status:
        status = get_service_status()
        _logger.info(f"Service Status: {status}")
    elif args.stop:
        stop_parivartak_services()
    else:
        start_parivartak_services(args.server_port, args.client_port)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            _logger.info("Keyboard interrupt received")
            stop_parivartak_services()
