import os
import subprocess
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, List, Optional

from logger import putlog

log = putlog("BaseExecutor")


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
            result = subprocess.run(
                command,
                cwd=working_dir,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            log.info(f"Command finished with return code: {result.returncode}")
            if result.stdout:
                log.debug(f"STDOUT (first 200 chars): {result.stdout[:200]}")
            if result.stderr:
                log.debug(f"STDERR (first 200 chars): {result.stderr[:200]}")
            return {
                "success": result.returncode == 0,
                "returncode": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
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
