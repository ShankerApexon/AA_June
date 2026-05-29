"""
Manual Perf Agent 1: Convert DOCX test steps into a HAR file using Playwright recording.

- Steps are extracted from an uploaded DOCX
- HAR is written to workflow output directory
"""

import asyncio
import logging
import re
from pathlib import Path
from typing import Any, Dict, List

from docx import Document
from playwright.sync_api import sync_playwright

log = logging.getLogger("JMeterManualHarCreator")


def _extract_steps_from_docx(docx_path: str) -> List[str]:
    """Read non-empty lines from DOCX as scenario steps."""
    doc = Document(docx_path)
    steps: List[str] = []
    for paragraph in doc.paragraphs:
        line = (paragraph.text or "").strip()
        if line:
            steps.append(line)
    return steps


def _normalize_quotes(text: str) -> str:
    """Normalize smart quotes to plain ASCII quotes."""
    return (
        text.replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2018", "'")
        .replace("\u2019", "'")
    )


def _extract_click_target(step: str) -> str:
    """
    Extract click target from a step.
    Supports both quoted and unquoted formats:
    - Click "Fish"
    - Click Fish
    """
    normalized = _normalize_quotes(step).strip()
    quoted = re.findall(r'"(.*?)"', normalized)
    if quoted:
        return quoted[0].strip()

    # Fallback: everything after leading "click"
    remainder = re.sub(r"^\s*click\s*", "", normalized, flags=re.IGNORECASE).strip()
    remainder = remainder.strip(" .")
    if remainder:
        return remainder
    raise Exception(f"Click step missing target text: {step}")


def _smart_click(page, text: str):
    text_upper = text.upper()
    text_lower = text.lower()
    text_dash = re.sub(r"\s+", "-", text_lower).strip("-")
    text_underscore = re.sub(r"\s+", "_", text_lower).strip("_")
    text_compact = re.sub(r"\s+", "", text_lower)
    candidates = [
        lambda: page.get_by_role("link", name=text),
        lambda: page.get_by_role("button", name=text),
        lambda: page.locator(f"text={text}"),
        lambda: page.locator(f"*:has-text('{text}')"),
        lambda: page.locator(f"a[href*='{text}']"),
        lambda: page.locator(f"a[href*='{text_upper}']"),
        lambda: page.locator(f"[aria-label*='{text}']"),
        lambda: page.locator(f"[title*='{text}']"),
        lambda: page.locator(f"[data-test*='{text_lower}']"),
        lambda: page.locator(f"[data-testid*='{text_lower}']"),
        lambda: page.locator(f"[class*='{text_lower}']"),
        lambda: page.locator(f"[data-test*='{text_dash}']"),
        lambda: page.locator(f"[data-testid*='{text_dash}']"),
        lambda: page.locator(f"[class*='{text_dash}']"),
        lambda: page.locator(f"[data-test*='{text_underscore}']"),
        lambda: page.locator(f"[data-testid*='{text_underscore}']"),
        lambda: page.locator(f"[class*='{text_underscore}']"),
        lambda: page.locator(f"[data-test*='{text_compact}']"),
        lambda: page.locator(f"[data-testid*='{text_compact}']"),
        lambda: page.locator(f"[class*='{text_compact}']"),
    ]

    # Generic ecommerce/cart fallback patterns for icon-only cart controls.
    # This is not tied to one site and only activates when "cart" intent is explicit.
    if "cart" in text_lower:
        candidates.extend([
            lambda: page.locator("[data-test*='cart']"),
            lambda: page.locator("[data-testid*='cart']"),
            lambda: page.locator("[aria-label*='cart' i]"),
            lambda: page.locator("[title*='cart' i]"),
            lambda: page.locator("a[href*='cart' i]"),
            lambda: page.locator("button[class*='cart' i], a[class*='cart' i]"),
        ])

    for _ in range(3):
        for get_locator in candidates:
            try:
                locator = get_locator().first
                if locator.count() == 0:
                    continue
                locator.scroll_into_view_if_needed()
                locator.click(timeout=3000)
                return
            except Exception:
                continue
        page.wait_for_timeout(2000)

    raise Exception(f"Element not found after retries: {text}")


def _smart_fill(page, field: str, value: str):
    field = field.strip()
    selectors = [
        f"input[name='{field}']",
        f"input[id='{field}']",
        f"input[placeholder*='{field}' i]",
        f"textarea[name='{field}']",
        f"textarea[id='{field}']",
        f"textarea[placeholder*='{field}' i]",
        f"[aria-label*='{field}' i]",
        f"[data-test*='{field}' i]",
        "input[type='text']",
        "input[type='password']",
    ]
    for sel in selectors:
        try:
            page.locator(sel).first.fill(value, timeout=3000)
            return
        except Exception:
            continue
    raise Exception(f"Input field not found: {field}")


def _wait_for_next_element(page, next_step: str):
    if "click" in next_step.lower():
        try:
            text = _extract_click_target(next_step)
            page.locator(f"*:has-text('{text}')").first.wait_for(timeout=10000)
        except Exception:
            pass


def _execute_steps(page, steps: List[str]):
    for i, step in enumerate(steps):
        step = _normalize_quotes(step)
        step_lower = step.lower()
        log.info(f"[Manual HAR] Step {i+1}/{len(steps)}: {step}")

        if step_lower.startswith("go to"):
            url = step.split("Go to", 1)[1].strip()
            log.info(f"[Manual HAR] Navigating to: {url}")
            page.goto(url)
            try:
                page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception:
                pass

        elif step_lower.startswith("enter ") and ":" in step:
            # Generic field entry parser: "Enter <field>: <value>"
            body = step[6:].strip()  # remove leading "Enter "
            field, value = body.split(":", 1)
            field = field.strip()
            value = value.strip()
            if not field:
                raise Exception(f"Enter step missing field name: {step}")
            _smart_fill(page, field, value)

        elif step_lower.startswith("click"):
            click_target = _extract_click_target(step)
            before_url = page.url
            _smart_click(page, click_target)
            after_click_url = page.url
            log.info(
                f"[Manual HAR] Clicked '{click_target}' | URL before: {before_url} | URL after click: {after_click_url}"
            )

            # Azure/headless runs often need explicit settle time to record
            # post-click navigation requests (e.g. /index.html) into HAR.
            try:
                page.wait_for_load_state("domcontentloaded", timeout=10000)
            except Exception:
                pass
            try:
                page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass

            if i + 1 < len(steps):
                _wait_for_next_element(page, steps[i + 1])
        else:
            log.info(f"Skipping unrecognized step format: {step}")


def _record_har_from_steps(steps: List[str], har_file_path: str):
    """Run browser flow and record HAR."""
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            record_har_path=har_file_path,
            record_har_mode="full",
            ignore_https_errors=True,
        )
        page = context.new_page()
        _execute_steps(page, steps)
        # Give any trailing requests a chance to flush into HAR before close.
        page.wait_for_timeout(1200)
        try:
            page.wait_for_load_state("networkidle", timeout=5000)
        except Exception:
            pass
        context.close()
        browser.close()


async def jmeter_manual_har_creator_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Agent 1: Generate HAR file from manual perf DOCX steps.
    """
    try:
        docx_path = state.get("docx_path", "") or state.get("document_path", "")
        output_dir = Path(state.get("output_dir", "."))
        if not docx_path:
            raise ValueError("docx_path is required for manual perf HAR creation")

        output_dir.mkdir(parents=True, exist_ok=True)
        har_file_path = output_dir / "jmeter_manual_perf_scenario.har"

        steps = _extract_steps_from_docx(docx_path)
        if not steps:
            raise ValueError("No steps found in uploaded DOCX for Manual Perf. Test Scenario")

        await asyncio.to_thread(_record_har_from_steps, steps, str(har_file_path))

        return {
            "status": "success",
            "har_file_path": str(har_file_path),
            "har_filename": har_file_path.name,
            "steps_count": len(steps),
        }
    except Exception as e:
        log.error(f"Manual HAR creation failed: {e}", exc_info=True)
        return {"status": "failed", "error": str(e)}

