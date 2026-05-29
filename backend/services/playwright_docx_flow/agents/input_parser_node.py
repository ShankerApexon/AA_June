import os
import uuid
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import aiohttp

from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.utils.docx_parser import parse_docx
from services.playwright_docx_flow.utils.pw_logger import get_logger

# Import Langfuse configuration (gracefully handles if not installed)
try:
    from utils.langfuse_config import observe_agent
    LANGFUSE_AVAILABLE = True
except ImportError:
    LANGFUSE_AVAILABLE = False
    # Define no-op function if Langfuse not available
    def observe_agent(name):
        def decorator(func):
            return func
        return decorator

log = get_logger("InputParser")

GENERATED_TESTS_BASE = os.path.join(
    os.path.join(
        os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        ),
        "generated_artifacts",
    ),
    "generated_tests",
)


def _extract_base_url(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


async def _validate_url(url: str) -> bool:
    try:
        async with aiohttp.ClientSession() as session:
            async with session.head(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                log.info(f"URL validation: {url} → {resp.status}")
                return resp.status < 500
    except Exception as e:
        log.warning(f"URL validation failed for {url}: {e}")
        return False


@observe_agent("input_parser")
async def process_input_parser(state: PlaywrightDocxState) -> Dict[str, Any]:
    log.info("Input Parser: Starting")
    try:
        docx_file_path = state["docx_file_path"]
        application_url = state["application_url"]

        test_cases = parse_docx(docx_file_path)
        if not test_cases:
            raise ValueError(f"No test cases found in {docx_file_path}")
        log.info(f"Parsed {len(test_cases)} test cases")

        await _validate_url(application_url)

        base_url = _extract_base_url(application_url)
        log.info(f"Base URL: {base_url} (from {application_url})")

        input_filename = Path(docx_file_path).stem
        # Append a uuid suffix to guarantee uniqueness across concurrent requests
        # (prevents shutil.rmtree from deleting another user's in-progress run)
        unique_suffix = uuid.uuid4().hex[:8]
        output_dir = os.path.join(GENERATED_TESTS_BASE, f"{input_filename}_{unique_suffix}")

        # No cleanup needed — each run gets its own unique directory

        for subdir in ["scripts", "report", "logs"]:
            os.makedirs(os.path.join(output_dir, subdir), exist_ok=True)
        log.info(f"Output directory: {output_dir}")

        updated = dict(state)
        updated.update({
            "test_cases": test_cases,
            "base_url": base_url,
            "input_filename": input_filename,
            "output_dir": output_dir,
            "status": "input_parsed",
            "current_node": "input_parser",
        })
        return updated

    except Exception as e:
        log.error(f"Input Parser failed: {e}", exc_info=True)
        updated = dict(state)
        updated.update({
            "status": "failed",
            "error": str(e),
            "current_node": "input_parser",
        })
        return updated
