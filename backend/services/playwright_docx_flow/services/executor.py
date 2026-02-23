import asyncio
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("Executor")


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
    env = os.environ.copy()
    env["PW_TEST_HTML_REPORT_OPEN"] = "never"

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
    result = await run_shell_command(["npm", "install"], cwd=cwd, timeout=600)
    if not result["success"]:
        log.error(f"npm install failed: {result.get('stderr', '')}")
        return result

    browsers_cache = Path(cwd) / "node_modules" / ".cache" / "ms-playwright"
    if not browsers_cache.exists():
        log.info("Installing Playwright browsers (chromium)...")
        browser_result = await run_shell_command(
            ["npx", "playwright", "install", "chromium"],
            cwd=cwd,
            timeout=600,
        )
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

    return await run_shell_command(command, cwd=cwd, timeout=600)


_PW_SPECIAL_CHARS = re.compile(r'([.()\[\]{}+*?^|\\])')


async def run_single_test(
    cwd: str,
    test_file: str,
    test_name: Optional[str] = None,
    headed: bool = False,
) -> Dict[str, Any]:
    command = [
        "npx",
        "playwright",
        "test",
        test_file,
        "--reporter=json",
    ]
    if test_name:
        escaped_name = _PW_SPECIAL_CHARS.sub(r'\\\1', test_name)
        command.extend(["-g", f"^{escaped_name}$"])
    if headed and _has_display():
        command.append("--headed")

    return await run_shell_command(command, cwd=cwd, timeout=300)

