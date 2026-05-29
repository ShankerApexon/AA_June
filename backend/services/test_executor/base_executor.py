import os
import re
import shutil
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional

from logger import putlog

log = putlog("BaseExecutor")


def _strip_ansi(text: str) -> str:
    """Remove ANSI terminal escape sequences from text."""
    return re.sub(r"\x1b\[[0-9;]*[mGKHF]", "", text or "")


def _strip_env_quotes(value: str) -> str:
    value = (value or "").strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("\"", "'"):
        return value[1:-1]
    return value


def _jdk_home_is_usable(home: Path) -> bool:
    java_bin = home / "bin" / ("java.exe" if os.name == "nt" else "java")
    if not java_bin.is_file():
        return False
    jvm_cfg = home / "lib" / "jvm.cfg"
    if not jvm_cfg.is_file():
        return False
    return True


def _resolve_java_home_for_maven(env: dict) -> Optional[str]:
    raw = _strip_env_quotes(env.get("JAVA_HOME", "") or "")
    if raw:
        p = Path(raw)
        if _jdk_home_is_usable(p):
            try:
                return str(p.resolve())
            except OSError:
                return str(p)
    java_exe = shutil.which("java")
    if not java_exe:
        return None
    try:
        proc = subprocess.run(
            [java_exe, "-XshowSettings:properties", "-version"],
            capture_output=True,
            text=True,
            timeout=60,
        )
        blob = (proc.stderr or "") + (proc.stdout or "")
        for line in blob.splitlines():
            m = re.match(r"\s*java\.home\s*=\s*(.+)\s*$", line)
            if m:
                jh = Path(m.group(1).strip())
                if _jdk_home_is_usable(jh):
                    try:
                        return str(jh.resolve())
                    except OSError:
                        return str(jh)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return None


def _command_is_maven(command: List[str]) -> bool:
    if not command:
        return False
    bn = Path(command[0]).name.lower()
    return bn in ("mvn", "mvn.cmd", "mvn.exe")


class BaseExecutor(ABC):

    def __init__(self, test_folder: str, framework: str):
        self.test_folder = Path(test_folder)
        self.framework = framework

    @abstractmethod
    async def execute_tests(self) -> Dict[str, any]:
        pass

    @abstractmethod
    def parse_results(self, result_path: str) -> Dict[str, any]:
        pass

    def run_command(
        self, command: List[str], cwd: Optional[str] = None, timeout: int = 300
    ) -> Dict[str, any]:
        try:
            if os.name == "nt" and command and (command[0] in ["npm", "npx"]):
                command[0] = f"{command[0]}.cmd"
            working_dir = cwd or str(self.test_folder)
            log.info(f"Running command: {' '.join(command)}")
            log.info(f"CWD: {working_dir}")
            if not Path(working_dir).exists():
                error_msg = f"Working directory does not exist: {working_dir}"
                log.error(error_msg)
                return {
                    "success": False,
                    "error": error_msg,
                    "command": " ".join(command),
                    "stderr": error_msg,
                }
            env = os.environ.copy()
            if _command_is_maven(command):
                resolved_jh = _resolve_java_home_for_maven(env)
                if resolved_jh:
                    env["JAVA_HOME"] = resolved_jh
            nvm_dir = os.environ.get("NVM_DIR", os.path.expanduser("~/.nvm"))
            nvm_bin = os.path.join(nvm_dir, "versions", "node")
            if os.path.isdir(nvm_bin):
                node_versions = sorted(os.listdir(nvm_bin), reverse=True)
                if node_versions:
                    node_bin = os.path.join(nvm_bin, node_versions[0], "bin")
                    if node_bin not in env.get("PATH", ""):
                        env["PATH"] = node_bin + os.pathsep + env.get("PATH", "")
                        log.info(f"Added NVM node bin to PATH: {node_bin}")
            result = subprocess.run(
                command,
                cwd=working_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
                env=env,
            )
            log.info(f"Command finished with return code: {result.returncode}")
            if result.stdout:
                log.debug(f"STDOUT (first 200 chars): {result.stdout[:200]}")
            if result.stderr:
                log.debug(f"STDERR (first 200 chars): {result.stderr[:200]}")
            return {
                "success": result.returncode == 0,
                "returncode": result.returncode,
                "stdout": _strip_ansi(result.stdout),
                "stderr": _strip_ansi(result.stderr),
                "command": " ".join(command),
            }
        except subprocess.TimeoutExpired:
            error_msg = f"Command timed out after {timeout} seconds"
            log.error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "command": " ".join(command),
                "stderr": error_msg,
                "returncode": -1,
            }
        except FileNotFoundError as e:
            error_msg = (
                f"Command not found: {(command[0] if command else 'unknown')}. {str(e)}"
            )
            log.error(error_msg)
            return {
                "success": False,
                "error": error_msg,
                "command": " ".join(command),
                "stderr": error_msg,
                "returncode": -1,
            }
        except Exception as e:
            error_msg = f"Error running command: {str(e)}"
            log.error(error_msg, exc_info=True)
            return {
                "success": False,
                "error": error_msg,
                "command": " ".join(command),
                "stderr": error_msg,
                "returncode": -1,
            }

    def save_log(self, log_content: str, filename: str = "execution.log"):
        log_file = self.test_folder / filename
        with open(log_file, "w", encoding="utf-8") as f:
            f.write(log_content)
        log.info(f"Saved log file: {log_file}")
        return str(log_file)

    def get_results_summary(self) -> Dict[str, any]:
        return {"framework": self.framework, "test_folder": str(self.test_folder)}
