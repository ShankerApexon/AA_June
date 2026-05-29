import asyncio
import json             # added for package.json creation
import os
import platform
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("Executor")

_NODE_BIN_DIR: Optional[str] = None


def _find_node_bin_dir() -> Optional[str]:
    global _NODE_BIN_DIR
    if _NODE_BIN_DIR is not None:
        return _NODE_BIN_DIR or None

    backend_dir = Path(__file__).resolve().parent.parent.parent.parent
    candidates = [
        backend_dir / "bin" / "node_install",
    ]
    for base in candidates:
        if not base.exists():
            continue
        for child in base.iterdir():
            bin_path = child / "bin"
            if bin_path.is_dir() and (bin_path / "node").exists():
                _NODE_BIN_DIR = str(bin_path)
                return _NODE_BIN_DIR
    _NODE_BIN_DIR = ""
    return None


_PW_BROWSERS_PATH = "/tmp/pw-browsers" if platform.system() == "Linux" else ""


def _env_with_node() -> Dict[str, str]:
    env = os.environ.copy()
    env["PW_TEST_HTML_REPORT_OPEN"] = "never"
    node_bin = _find_node_bin_dir()
    if node_bin:
        current_path = env.get("PATH", "")
        if node_bin not in current_path:
            env["PATH"] = f"{node_bin}:{current_path}"
    if _PW_BROWSERS_PATH:
        env["PLAYWRIGHT_BROWSERS_PATH"] = _PW_BROWSERS_PATH
    return env


def _has_display() -> bool:
    if os.name == "nt":
        return True
    return bool(os.environ.get("DISPLAY"))


async def run_shell_command(
    command: List[str],
    cwd: str,
    timeout: int = 600,
) -> Dict[str, Any]:
    if os.name == "nt" and command and command[0] in ("npm", "npx"):
        command[0] = f"{command[0]}.cmd"

    cmd_str = " ".join(command)
    log.info(f"Running: {cmd_str} in {cwd}")

    loop = asyncio.get_running_loop()
    env = _env_with_node()

    result = await loop.run_in_executor(
        None,
        lambda: subprocess.run(
            command,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout,
            env=env,
        ),
    )

    log.info(f"Command finished with return code: {result.returncode}")
    if result.stdout:
        log.debug(f"STDOUT (first 300): {result.stdout[:300]}")
    if result.stderr:
        log.debug(f"STDERR (first 300): {result.stderr[:300]}")

    return {
        "success": result.returncode == 0,
        "returncode": result.returncode,
        "stdout": result.stdout,
        "stderr": result.stderr,
    }


async def install_dependencies(cwd: str) -> Dict[str, Any]:
    log.info("Installing npm dependencies...")

    # ensure a package.json exists – the API flow just writes specs, there is
    # no boilerplate file in tmp/api-output, so create a minimal one.
    pkg_file = Path(cwd) / "package.json"
    if not pkg_file.exists():
        log.info("package.json not found in %s; creating minimal file", cwd)
        pkg_file.write_text(
            json.dumps(
                {
                    "name": "pw-api-tests",
                    "version": "1.0.0",
                    "private": True,
                    "devDependencies": {"@playwright/test": "^1.40.0"},
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    result = await run_shell_command(["npm", "install"], cwd=cwd, timeout=600)
    if not result["success"]:
        log.error(f"npm install failed: {result.get('stderr', '')}")
        return result

    # Check the correct system-level browser cache path
    if _PW_BROWSERS_PATH:
        browsers_cache = Path(_PW_BROWSERS_PATH)
    else:
        browsers_cache = Path.home() / ".cache" / "ms-playwright"
    chromium_present = browsers_cache.exists() and any(browsers_cache.glob("chromium*"))
    if not chromium_present:
        log.info("Installing Playwright browsers (chromium)...")
        install_cmd = ["npx", "playwright", "install", "chromium"]
        if platform.system() == "Linux":
            install_cmd.append("--with-deps")
        browser_result = await run_shell_command(install_cmd, cwd=cwd, timeout=600)
        if not browser_result["success"]:
            log.warning(f"Browser install warning: {browser_result.get('stderr', '')}")

    return result


async def run_all_tests(
    cwd: str,
    headed: bool = False,
    extra_args: Optional[List[str]] = None,
) -> Dict[str, Any]:
    command = ["npx", "playwright", "test"]

    if headed and _has_display():
        command.append("--headed")

    if extra_args:
        command.extend(extra_args)

    timeout = 1200 if platform.system() == "Linux" else 600
    return await run_shell_command(command, cwd=cwd, timeout=timeout)


_PW_SPECIAL_CHARS = re.compile(r'([.()\[\]{}+*?^$|\\])')


async def run_single_test(
    cwd: str,
    test_file: str,
    test_name: Optional[str] = None,
    headed: bool = False,
    timeout: int = 120,
) -> Dict[str, Any]:
    command = [
        "npx",
        "playwright",
        "test",
        test_file.replace("\\", "/"),
        "--reporter=json",
    ]
    if test_name:
        escaped_name = _PW_SPECIAL_CHARS.sub(r'\\\1', test_name)
        command.extend(["-g", escaped_name])
    if headed and _has_display():
        command.append("--headed")

    linux_timeout = 300 if platform.system() == "Linux" else timeout
    result = await run_shell_command(command, cwd=cwd, timeout=linux_timeout)

    if test_name and not result["success"]:
        try:
            stdout = result.get("stdout", "")
            json_start = stdout.find("{")
            if json_start != -1:
                import json as _json
                data = _json.loads(stdout[json_start:])

                def _check_test_passed(suites, target_name):
                    for suite in suites:
                        for spec in suite.get("specs", []):
                            for t in spec.get("tests", []):
                                if target_name.lower() in t.get("title", "").lower():
                                    for r in t.get("results", []):
                                        if r.get("status") in ("passed", "expected"):
                                            return True
                        if "suites" in suite:
                            if _check_test_passed(suite["suites"], target_name):
                                return True
                    return False

                if _check_test_passed(data.get("suites", []), test_name):
                    log.info(f"Target test '{test_name}' passed despite other failures")
                    result["success"] = True
        except Exception as e:
            log.warning(f"Failed to parse JSON for targeted test check: {e}")

    return result