import os
import re
from functools import lru_cache


_ROOT_DIR = os.path.dirname(
    os.path.dirname(
        os.path.dirname(
            os.path.dirname(os.path.abspath(__file__))
        )
    )
)
_PROMPTS_DIR = os.path.join(_ROOT_DIR, "prompts")

_PROMPT_FILES = {
    "planner": "playwright-test-planner.agent.md",
    "generator": "playwright-test-generator.agent.md",
    "healer": "playwright-test-healer.agent.md",
}


@lru_cache(maxsize=8)
def _read_prompt_file(filename: str) -> str:
    path = os.path.join(_PROMPTS_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def get_official_prompt(prompt_key: str) -> str:
    if prompt_key not in _PROMPT_FILES:
        raise ValueError(f"Unsupported prompt key: {prompt_key}")

    return _read_prompt_file(_PROMPT_FILES[prompt_key])
