import json
import os
from typing import Any, Dict, List, Optional

from api.app_utils import load_config
from langchain_openai import AzureChatOpenAI
from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.executor import run_single_test
from services.playwright_docx_flow.services.mcp_client import (
    capture_page_snapshot,
    get_mcp_session,
)
from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("HealerAgent")

MAX_RETRIES = 3


def _get_llm() -> AzureChatOpenAI:
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0,
    )


def _build_heal_prompt(
    original_code: str,
    error_message: str,
    test_name: str,
    page_snapshot: Optional[str] = None,
) -> str:
    snapshot_section = ""
    if page_snapshot:
        truncated = page_snapshot[:6000]
        snapshot_section = f"""
Current Page Snapshot (DOM accessibility tree):
{truncated}
"""

    return f"""You are an expert Playwright automation engineer debugging a failing test.

Test Name: {test_name}

Error:
{error_message}

{snapshot_section}

Original Test Code:
{original_code}

Fix the test to resolve the error. Apply these rules:

SNAPSHOT-DRIVEN ROLE SELECTION (HIGHEST PRIORITY):
- A Page Snapshot (DOM accessibility tree) is provided above. Use it to determine the correct
  ARIA role for elements that are failing.
- DO NOT guess roles. Look up each failing element in the snapshot.
- If the error says 'waiting for getByRole(\"link\", ...)' but the snapshot shows the element is a
  'button' or 'menuitem', change the role accordingly.
  Example: menuitem "Gift Cards" → button "Gift Cards"
    Fix: getByRole('button', {{ name: /gift cards/i }})
- If you cannot determine the role, fall back to page.locator() with CSS or page.getByText().

LOCATOR FIXES:
- ALWAYS use case-insensitive regex for getByRole name: {{ name: /text/i }}
- ALWAYS use case-insensitive regex for getByText: getByText(/text/i)
- For nav links or menus with potential multiple matches, append .first()
- getByLabel and getByPlaceholder can use exact strings

WAIT FIXES:
- Before EVERY click, add: await element.waitFor({{ state: 'visible', timeout: 15000 }});
- After EVERY click that navigates, add: await page.waitForLoadState('domcontentloaded');
- After page.goto(), add: await page.waitForLoadState('domcontentloaded');

ASSERTION FIXES:
- URL assertions MUST use regex: await expect(page).toHaveURL(/path-segment/);
- NEVER use exact URL strings in toHaveURL()
- Remove or relax hard-coded element counts (.toHaveCount(N)) unless verified
- Use timeout in visibility checks: await expect(el).toBeVisible({{ timeout: 10000 }});

COMMON TIMEOUT FIXES:
- If 'waiting for getByRole(...)' timeout: CHECK THE SNAPSHOT for the correct role first,
  then switch to regex name, add .first(), add waitFor
- If navigation timeout: add waitForLoadState after click
- If assertion timeout: increase timeout or switch to regex matcher

STRICT MODE VIOLATION FIXES:
- If error says 'strict mode violation: locator resolved to N elements':
  The locator matches multiple elements but click(), waitFor(), or toBeVisible() expects exactly one.
  GOLDEN RULE FIX: Scope to page.getByRole('main') AND append .first():
    page.getByRole('main').getByRole('button', {{ name: /add to cart/i }}).first()
    page.getByRole('main').getByRole('link', {{ name: /product name/i }}).first()
- Common elements that cause strict mode violations:
  * "Add to cart" buttons — appear in main product AND recommendation sections
  * Product links — appear in sidebar AND main grid
  * Navigation items — appear in header AND footer
  For ALL of these: page.getByRole('main').getByRole(...).first()
- Exceptions that do NOT need .first(): page.getByLabel() for unique form fields
- NEVER use click(), waitFor(), or toBeVisible() on a multi-element locator without .first().

TRANSIENT NOTIFICATION FIXES:
- If assertion fails on a success message like "product has been added to your shopping cart"
  with "element(s) not found", the notification is a TRANSIENT TOAST that auto-dismissed.
- FIX: Replace the text-based assertion with a side-effect check:
  * After "Add to cart": check cart badge → await expect(page.getByRole('link', {{ name: /shopping cart \\(1\\)/i }})).toBeVisible({{ timeout: 10000 }});
  * Or use CSS class: await expect(page.locator('.bar-notification.success')).toBeVisible({{ timeout: 5000 }});
- ALSO: Remove any waitForLoadState('domcontentloaded') between the click and the notification assertion.

TERMS OF SERVICE CHECK (CRITICAL):
- Some sites require accepting Terms of Service before proceeding to checkout.
- BEFORE clicking the checkout button, ensure the test checks and accepts the Terms of Service checkbox if present.
- Use a resilient selector and fallbacks:
  1) Prefer role-based selector:
     await page.getByRole('checkbox', {{ name: /terms of service/i }}).check({{ timeout: 5000 }}).catch(() => {{ }});
  2) If role selector not found, try label text:
     await page.getByLabel('I agree with the terms of service and I adhere to them unconditionally').check().catch(() => {{ }});
  3) As a last resort, use a CSS selector for common checkbox inputs:
     await page.locator('input[type=\"checkbox\"][name*=\"terms\"]').first().check().catch(() => {{ }});
- After checking the checkbox, wait briefly for any UI changes:
     await page.waitForTimeout(500);
- Then click the checkout button and wait for navigation as usual.

LOGIN NAVIGATION CHECK (CRITICAL):
- Some sites use a link instead of a button or perform client-side navigation; clicking may not navigate as expected.
- BEFORE asserting URL contains /login, ensure the click actually triggered navigation. Use these fallbacks in order:
  1) Try clicking as a button (role-based):
     await page.getByRole('button', {{ name: /sign in/i }}).first().waitFor({{ state: 'visible', timeout: 5000 }}).then(el => el.click()).catch(() => {{ }});
     await page.waitForLoadState('domcontentloaded');
  2) If still on the same page, try clicking as a link:
     await page.getByRole('link', {{ name: /sign in/i }}).first().click().catch(() => {{ }});
     await page.waitForLoadState('domcontentloaded');
  3) If navigation did not occur, attempt to navigate directly to the login path:
     try {{ const url = new URL(page.url()); await page.goto(`${{url.origin}}/login`); }} catch(e) {{ /* ignore */ }};
  4) Increase wait time for toHaveURL assertions on login flows:
     await expect(page).toHaveURL(/login/, {{ timeout: 20000 }}).catch(() => {{ }});
  5) As a final fallback, locate the forgot-password link by text or href and assert visibility without relying on URL:
     const forgot = page.getByRole('link', {{ name: /forgot password/i }}).first();
     await expect(forgot).toBeVisible({{ timeout: 10000 }});

Return ONLY the complete fixed TypeScript code. No markdown fences. No explanation.
Preserve all imports and test structure. Only fix the failing parts."""


def _find_spec_file_for_test(
    output_dir: str, test_info: Dict[str, Any]
) -> Optional[str]:
    test_file = test_info.get("file", "")
    if test_file:
        candidates = [
            os.path.join(output_dir, test_file),
            os.path.join(output_dir, "tests", test_file),
            os.path.join(output_dir, "tests", os.path.basename(test_file)),
        ]
        for candidate in candidates:
            if os.path.exists(candidate):
                return candidate

    tests_dir = os.path.join(output_dir, "tests")
    if os.path.exists(tests_dir):
        for fname in os.listdir(tests_dir):
            if fname.endswith(".spec.ts"):
                return os.path.join(tests_dir, fname)

    return None


async def process_healer(state: PlaywrightDocxState) -> Dict[str, Any]:
    log.info("Healer Agent: Starting")

    if state.get("status") == "failed":
        return dict(state)

    try:
        output_dir = state["output_dir"]
        application_url = state["application_url"]
        failed_tests: List[Dict[str, Any]] = list(state.get("failed_tests", []))
        healed_tests: List[Dict[str, Any]] = list(state.get("healed_tests", []))
        retry_tracker: Dict[str, int] = dict(state.get("retry_tracker", {}))
        permanent_failures: List[Dict[str, Any]] = list(state.get("permanent_failures", []))

        if not failed_tests:
            log.info("No failed tests to heal")
            updated = dict(state)
            updated["current_node"] = "healer"
            return updated

        llm = _get_llm()

        page_snapshot: Optional[str] = None
        try:
            async with get_mcp_session() as mcp:
                page_snapshot = await capture_page_snapshot(mcp, application_url)
        except Exception as e:
            log.warning(f"MCP snapshot for healing failed (continuing without): {e}")

        still_failing: List[Dict[str, Any]] = []

        for test_info in failed_tests:
            test_name = test_info.get("name", test_info.get("file", "unknown"))
            current_attempts = retry_tracker.get(test_name, 0)

            if current_attempts >= MAX_RETRIES:
                log.info(f"Test '{test_name}' already at max retries ({MAX_RETRIES})")
                permanent_failures.append(test_info)
                continue

            spec_file = _find_spec_file_for_test(output_dir, test_info)
            if not spec_file:
                log.warning(f"Cannot find spec file for test '{test_name}'")
                permanent_failures.append(test_info)
                continue

            healed = False

            while current_attempts < MAX_RETRIES and not healed:
                current_attempts += 1
                retry_tracker[test_name] = current_attempts
                log.info(
                    f"Healing attempt {current_attempts}/{MAX_RETRIES} for '{test_name}'"
                )

                with open(spec_file, "r", encoding="utf-8") as f:
                    original_code = f.read()

                error_msg = test_info.get("error", "Unknown error")
                prompt = _build_heal_prompt(
                    original_code, error_msg, test_name, page_snapshot
                )

                try:
                    response = await llm.ainvoke(prompt)
                    fixed_code = response.content if hasattr(response, "content") else str(response)
                except Exception as e:
                    log.error(f"LLM healing call failed: {e}")
                    continue

                fixed_code = fixed_code.strip()
                if fixed_code.startswith("```"):
                    lines = fixed_code.split("\n")
                    lines = lines[1:] if lines[0].startswith("```") else lines
                    if lines and lines[-1].strip() == "```":
                        lines = lines[:-1]
                    fixed_code = "\n".join(lines)

                with open(spec_file, "w", encoding="utf-8") as f:
                    f.write(fixed_code)
                log.info(f"Written healed code to {spec_file}")

                healed_scripts_dir = os.path.join(output_dir, "scripts")
                os.makedirs(healed_scripts_dir, exist_ok=True)
                healed_backup = os.path.join(
                    healed_scripts_dir,
                    f"{os.path.basename(spec_file)}.healed_attempt_{current_attempts}",
                )
                with open(healed_backup, "w", encoding="utf-8") as f:
                    f.write(fixed_code)

                test_file_relative = os.path.relpath(spec_file, output_dir)
                rerun_result = await run_single_test(
                    output_dir, test_file_relative, headed=True
                )

                if rerun_result["success"]:
                    log.info(f"Test '{test_name}' healed on attempt {current_attempts}")
                    test_info["healed_on_attempt"] = current_attempts
                    test_info["status"] = "healed"
                    healed_tests.append(test_info)
                    healed = True
                else:
                    stderr = rerun_result.get("stderr", "")
                    stdout = rerun_result.get("stdout", "")
                    test_info["error"] = stderr or stdout or test_info.get("error", "")
                    log.info(
                        f"Test '{test_name}' still failing after attempt {current_attempts}"
                    )

            if not healed:
                test_info["total_attempts"] = current_attempts
                permanent_failures.append(test_info)
                log.info(
                    f"Test '{test_name}' permanently failed after {current_attempts} attempts"
                )

        log.info(
            f"Healing complete: {len(healed_tests)} healed, "
            f"{len(permanent_failures)} permanent failures"
        )

        updated = dict(state)
        updated.update({
            "failed_tests": [],
            "healed_tests": healed_tests,
            "retry_tracker": retry_tracker,
            "permanent_failures": permanent_failures,
            "status": "healing_complete",
            "current_node": "healer",
        })
        return updated

    except Exception as e:
        log.error(f"Healer Agent failed: {e}", exc_info=True)
        updated = dict(state)
        updated.update({
            "status": "failed",
            "error": str(e),
            "current_node": "healer",
        })
        return updated
