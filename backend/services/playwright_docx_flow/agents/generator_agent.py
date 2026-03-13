import json
import os
import re
from typing import Any, Dict, List, Optional

from api.app_utils import configuration
from langchain_openai import AzureChatOpenAI
from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.mcp_client import (
    capture_page_snapshot,
    get_mcp_session,
)
from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("GeneratorAgent")


def _get_llm() -> AzureChatOpenAI:
    api_key = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
    azure_endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
    api_version = os.getenv("AZURE_OPENAI_API_VERSION")
    engine = os.getenv("AZURE_OPENAI_ENGINE")

    if not api_key or not azure_endpoint:
        config = configuration
        openai_cfg = config.get("Openai", {})
        azure_cfg = config.get("Azure", {})
        api_key = api_key or azure_cfg.get("AzureApiKey") or openai_cfg.get("API_Key")
        azure_endpoint = azure_endpoint or azure_cfg.get("AzureEndpoint") or openai_cfg.get("API_Base")
        api_version = api_version or openai_cfg.get("API_Version")
        engine = engine or openai_cfg.get("Engine")

    return AzureChatOpenAI(
        azure_deployment=engine,
        openai_api_version=api_version,
        azure_endpoint=azure_endpoint.rstrip("/") if azure_endpoint else None,
        api_key=api_key,
        temperature=0,
    )


def _build_config_ts(base_url: str) -> str:
    return f"""import {{ defineConfig, devices }} from '@playwright/test';

export default defineConfig({{
  testDir: './tests',
  timeout: 60000,
  expect: {{ timeout: 10000 }},
  fullyParallel: false,
  reporter: [
    ['html', {{ open: 'never' }}],
    ['json', {{ outputFile: 'playwright-results.json' }}]
  ],
  use: {{
    baseURL: '{base_url}',
    headless: true,
    trace: 'on-first-retry',
    screenshot: 'on',
    video: 'retain-on-failure',
  }},
  projects: [
    {{
      name: 'chromium',
      use: {{ ...devices['Desktop Chrome'] }},
    }},
  ],
}});
"""


def _build_package_json(name: str) -> str:
    pkg = {
        "name": name,
        "version": "1.0.0",
        "description": f"Auto-generated Playwright tests for {name}",
        "scripts": {
            "test": "npx playwright test",
            "test:headed": "npx playwright test --headed",
            "report": "npx playwright show-report"
        },
        "devDependencies": {
            "@playwright/test": "^1.49.0"
        }
    }
    return json.dumps(pkg, indent=2)


def _build_generation_prompt(
    test_cases: List[Dict[str, Any]],
    application_url: str,
    base_url: str,
    page_snapshot: Optional[str] = None,
) -> str:
    test_cases_json = json.dumps(test_cases, indent=2)
    snapshot_section = ""
    if page_snapshot:
        truncated = page_snapshot[:8000]
        snapshot_section = f"""
Page Snapshot (DOM accessibility tree):
{truncated}
"""

    return f"""You are an expert Playwright automation engineer.

Generate a complete, runnable Playwright test spec file based on the manual test cases below.

Application URL: {application_url}
Base URL (for config): {base_url}
{snapshot_section}

Manual Test Cases:
{test_cases_json}

REQUIREMENTS:
1. Use TypeScript with @playwright/test
2. Import test and expect from @playwright/test
3. Use test.describe to group related tests
4. Use test.step for each manual step
5. Start each test by navigating to the full application URL: {application_url}
6. Each test must be independent and self-contained
7. Use meaningful test names based on test case titles

SNAPSHOT-DRIVEN ROLE SELECTION (HIGHEST PRIORITY):
- A Page Snapshot (DOM accessibility tree) is provided above. You MUST use it to determine the
  correct ARIA role for every element you interact with.
- DO NOT guess roles. Look up each element in the snapshot.
- Navigation menus often use 'button' or 'menuitem' roles, NOT 'link'. Check the snapshot.
  Example from a typical nav snapshot:
    menuitem "Gift Cards" → button "Gift Cards"
  Correct:  page.getByRole('button', {{ name: /gift cards/i }})
  WRONG:    page.getByRole('link', {{ name: /gift cards/i }})
- If an element appears as a 'link' in the snapshot, use 'link'. If 'button', use 'button'.
- If you cannot determine the role from the snapshot, prefer page.locator() with a CSS selector
  or page.getByText() rather than guessing a role.

RESILIENT LOCATOR RULES (CRITICAL):
- ALWAYS use case-insensitive regex for getByRole name matching:
    page.getByRole('button', {{ name: /gift cards/i }})
- ALWAYS use case-insensitive regex for getByText:
    page.getByText(/add to cart/i)
- ALWAYS ESCAPE $ in regex patterns ($ means "end of string" in regex):
    CORRECT: /\\$25 virtual gift card/i
    WRONG:   /$25 virtual gift card/i  ← $ is NOT treated as a dollar sign!
- For navigation items or menus that may have multiple matches, append .first():
    page.getByRole('button', {{ name: /gift cards/i }}).first()
- getByLabel and getByPlaceholder can use exact strings since form labels are stable

WAIT AND NAVIGATION RULES (CRITICAL):
- After EVERY click that triggers navigation, add:
    await page.waitForLoadState('domcontentloaded');
- Before clicking any element, add waitFor:
    await element.waitFor({{ state: 'visible', timeout: 15000 }});
    await element.click();
- After page.goto(), always add:
    await page.waitForLoadState('domcontentloaded');

FORM INPUT AND VALUE RULES (CRITICAL):
- When filling quantity fields or inputs, use `.fill()` without aggressively chaining extra asserts.
- DO NOT add a `.toHaveValue` assertion *after* filling the field if the manual test step demands changing it.
- CRITICAL: "Virtual gift card value" on the page (e.g., $25.00) is NOT an input box! It is plain text. The "Enter a quantity" box is for quantity, NOT gift card value.
- If a test says "Verify virtual gift card value is not editable", simply verify the quantity input is present and the actual value text itself ($25.00) is a plain text element, NOT an input. DO NOT attempt to `.fill()` the gift card value.

ASSERTION RULES (CRITICAL):
- URL assertions MUST use regex, NEVER exact strings:
    await expect(page).toHaveURL(/gift-cards/);
- NEVER assert hard-coded element counts (.toHaveCount(N)) unless the exact count is explicitly stated in the test case
- For visibility checks, use:
    await expect(element).toBeVisible({{ timeout: 10000 }});
- For text content checks, use regex:
    await expect(element).toContainText(/success/i);

STRICT MODE PREVENTION (CRITICAL — #1 cause of test failure):
- Playwright strict mode requires locators to resolve to EXACTLY ONE element for click(), waitFor(), toBeVisible().
  If multiple elements match, the test WILL fail with "strict mode violation".
- GOLDEN RULE: For EVERY element you interact with (click, fill, waitFor, assert visibility),
  ALWAYS scope to page.getByRole('main') AND append .first():
    page.getByRole('main').getByRole('button', {{ name: /add to cart/i }}).first()
    page.getByRole('main').getByRole('link', {{ name: /product name/i }}).first()
  The ONLY exceptions are: page.goto(), page.getByLabel() for form fields (which are unique),
  and page.getByPlaceholder().
- Common elements that appear multiple times on a page:
  * "Add to cart" buttons — appear in main product AND recommendation sections
  * Product links — appear in sidebar AND main grid, as both picture and text links
  * Navigation items — appear in header AND footer
  For ALL of these, use: page.getByRole('main').getByRole(...).first()
- For toBeVisible() on lists/grids, ALWAYS use .first():
    await expect(page.locator('.product-item').first()).toBeVisible({{ timeout: 10000 }});
- To verify multiple items exist, use count assertions only if the exact count is in the test case.

TRANSIENT NOTIFICATION / SUCCESS MESSAGE RULES (CRITICAL):
- Success messages (e.g. "product has been added to your shopping cart") are transient toast
  notifications that auto-dismiss after a few seconds. They WILL disappear before your assertion.
- NEVER assert on transient toast message text. Instead, verify the SIDE EFFECT:
  * After "Add to cart": check the cart badge count changed:
      await expect(page.getByRole('link', {{ name: /shopping cart \\(1\\)/i }})).toBeVisible({{ timeout: 10000 }});
  * After form submission: check for a confirmation page or URL change
- If you MUST check a notification, do NOT add waitForLoadState between the click and the assertion.
  Check immediately after click using CSS class:
      await addToCartButton.click();
      await expect(page.locator('.bar-notification.success')).toBeVisible({{ timeout: 5000 }});

POPUPS, MODALS, AND NEW TABS (CRITICAL):
- DOM Modals & Floating Overlays (like Login Overlays): The agent MUST be capable of handling a floating Overlay instead of a separate page. Modals are NOT new pages. DO NOT wait for a URL change (toHaveURL) or page load (waitForLoadState) if an action just opens an overlay.
  If clicking "Sign In" or "Login", ASSUME it opens a modal overlay and DO NOT generate a `toHaveURL(/login/)` assertion!
  DO NOT blindly guess `page.getByRole('dialog')`. Many modern sites DO NOT use the `dialog` role! 
  Instead, immediately look for a specific visible element you expect inside the modal (like a generic text heading or the email input box) and wait for IT to be visible:
  `const emailInput = page.getByPlaceholder('Email').first(); await emailInput.waitFor({{ state: 'visible', timeout: 15000 }});`
  Interact with elements natively inside the overlay wrapper, bypassing strict mode conflicts.
- New Tabs / External Navigations: If clicking a link natively opens a new browser tab (target="_blank"), YOU MUST wait for the new page object using Promise.all or your script will crash:
  const [newPage] = await Promise.all([
      page.context().waitForEvent('page'),
      page.getByRole('link', {{ name: /partner site/i }}).click()
  ]);
  await newPage.waitForLoadState('domcontentloaded');
  await expect(newPage).toHaveURL(/partner-site/); // MUST use newPage!
- Iframes: Natively access elements trapped inside iframes using page.frameLocator:
  await page.frameLocator('iframe[title="Payment"]').getByRole('button', {{ name: /pay/i }}).click();

ADVANCED UI INTERACTION RULES (CRITICAL):
- MULTI-STEP FORMS & CHECKOUTS: If a test explicitly says "Proceed to checkout and complete payment", you CANNOT just click "Checkout" and assume it navigates to `.order-completed`! Checkouts are almost always Multi-Step Accordions. You MUST generate steps to fill out "Billing Address", click "Continue", wait for "Shipping Method", click "Continue", wait for "Payment", etc.
- OBSCURED / OVERLAPPING ELEMENTS (CRITICAL!): If a sticky header/footer, carousel list item, or transparent ad overlay intercepts clicks (e.g. "subtree intercepts pointer events"), Playwright WILL fail. You MUST aggressively use `.click({{ force: true }})` on ANY product links, lists, or interactable elements inside complex dynamic grids like search results!
- GENERIC LOCATOR STRICT MODE: If you ever write `page.locator(...)` or `page.getByText(...)`, you MUST append `.first()` unconditionally unless you are explicitly writing an `expect(locator).toHaveCount(X)` assertion. Failure to follow this will crash the system with Strict Mode violations.
- CUSTOM DROPDOWNS: Many modern sites use `div`/`ul`/`li` instead of `<select>`. DO NOT use `page.selectOption()` unless the target is a native `<select>` tag.
  Instead, click the combobox, then click the option:
  `await page.getByRole('combobox').click(); await page.getByRole('option', {{ name: /option text/i }}).click();`
- SVG ICONS WITHOUT TEXT: If clicking icon buttons (like a magnifying glass for search or a hamburger menu) that lack accessible text, locate them via `aria-label`, `title`, or a resilient CSS class attribute instead of failing to guess a role.
- HOVER MENUS: If a menu requires hovering to reveal sub-items, explicitly hover before clicking:
  `await menuParent.hover(); await subMenuLink.click();`
- DYNAMIC CONTENT: Always `await` expected state changes (like skeletons disappearing or badges updating) rather than hard-coding `page.waitForTimeout(5000);`.

Return ONLY valid TypeScript code. No markdown fences. No explanation."""


def _postprocess_generated_code(code: str) -> str:
    unescaped_dollar_pattern = re.compile(r"(/(?:[^/\\]|\\.)*?)(?<!\\)\$(\d)")

    def _fix_dollars(text: str) -> str:
        return unescaped_dollar_pattern.sub(r"\1\\$\2", text)

    code = _fix_dollars(code)

    lines = code.split("\n")
    processed = []
    variable_locators: Dict[str, bool] = {}

    css_locator_pattern = re.compile(
        r"""(\w+)\s*=\s*page\.(?:getByRole\(['"]main['"]\)\.)?locator\(['"]([^'"]+)['"]\)"""
    )
    role_text_pattern = re.compile(
        r"""(\w+)\s*=\s*page\.(?:getByRole\(['"]main['"]\)\.)?(?:getByRole|getByText)\("""
    )
    first_pattern = re.compile(r"\.first\(\)")
    getbylabel_pattern = re.compile(r"getByLabel\(")

    for line in lines:
        css_match = css_locator_pattern.search(line)
        if css_match:
            var_name = css_match.group(1)
            variable_locators[var_name] = True

        role_match = role_text_pattern.search(line)
        if role_match and not getbylabel_pattern.search(line):
            var_name = role_match.group(1)
            if not first_pattern.search(line):
                variable_locators[var_name] = True

        processed.append(line)

    final_lines = []
    visible_assert_pattern = re.compile(
        r"(await\s+expect\()([^)]+)(\)\.(?:toBeVisible|toBeHidden)\()"
    )
    action_pattern = re.compile(
        r"(await\s+)(\w+)(\.(?:click|waitFor|fill|hover|dblclick|check|uncheck)\()"
    )

    for line in processed:
        vis_match = visible_assert_pattern.search(line)
        if vis_match:
            locator_expr = vis_match.group(2).strip()
            if not locator_expr.endswith(".first()"):
                for var_name in variable_locators:
                    if locator_expr == var_name or locator_expr.endswith(var_name):
                        line = line.replace(
                            vis_match.group(2),
                            f"{vis_match.group(2)}.first()"
                        )
                        break
                if ".locator(" in locator_expr and ".first()" not in locator_expr:
                    line = line.replace(
                        vis_match.group(2),
                        f"{vis_match.group(2)}.first()"
                    )
                elif ".getBy" in locator_expr and ".first()" not in locator_expr:
                    if "getByLabel(" not in locator_expr and "getByPlaceholder(" not in locator_expr:
                        line = line.replace(
                            vis_match.group(2),
                            f"{vis_match.group(2)}.first()"
                        )

        act_match = action_pattern.search(line)
        if act_match:
            var_name = act_match.group(2)
            if var_name in variable_locators:
                line = line.replace(
                    f"{var_name}{act_match.group(3)}",
                    f"{var_name}.first(){act_match.group(3)}"
                )

        if "getBy" in line or "locator(" in line:
            for action in [".click(", ".waitFor(", ".fill(", ".hover(", ".dblclick(", ".check(", ".uncheck("]:
                if action in line and ".first()" + action not in line and "expect(" not in line:
                    if "getByLabel" not in line and "getByPlaceholder" not in line:
                        line = line.replace(action, ".first()" + action)

        final_lines.append(line)

    return "\n".join(final_lines)


async def process_generator(state: PlaywrightDocxState) -> Dict[str, Any]:
    log.info("Generator Agent: Starting")

    if state.get("status") == "failed":
        return dict(state)

    try:
        test_cases = state["test_cases"]
        application_url = state["application_url"]
        base_url = state["base_url"]
        output_dir = state["output_dir"]
        input_filename = state["input_filename"]

        page_snapshot: Optional[str] = None
        try:
            async with get_mcp_session() as mcp:
                page_snapshot = await capture_page_snapshot(mcp, application_url)
        except Exception as e:
            log.warning(f"MCP snapshot capture failed (continuing without): {e}")

        config_content = _build_config_ts(base_url)
        config_path = os.path.join(output_dir, "playwright.config.ts")
        with open(config_path, "w", encoding="utf-8") as f:
            f.write(config_content)
        log.info(f"Written: {config_path}")

        pkg_content = _build_package_json(input_filename)
        pkg_path = os.path.join(output_dir, "package.json")
        with open(pkg_path, "w", encoding="utf-8") as f:
            f.write(pkg_content)
        log.info(f"Written: {pkg_path}")

        tests_dir = os.path.join(output_dir, "tests")
        os.makedirs(tests_dir, exist_ok=True)

        llm = _get_llm()
        generated_scripts: List[str] = []

        prompt = _build_generation_prompt(
            test_cases, application_url, base_url, page_snapshot
        )
        log.info("Calling LLM for test generation...")
        response = await llm.ainvoke(prompt)
        raw_content = response.content if hasattr(response, "content") else str(response)

        clean_content = raw_content.strip()
        if clean_content.startswith("```"):
            lines = clean_content.split("\n")
            lines = lines[1:] if lines[0].startswith("```") else lines
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            clean_content = "\n".join(lines)

        clean_content = _postprocess_generated_code(clean_content)

        spec_filename = "functional.spec.ts"
        spec_path = os.path.join(tests_dir, spec_filename)
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(clean_content)
        generated_scripts.append(spec_path)
        log.info(f"Written test spec: {spec_path}")

        scripts_dir = os.path.join(output_dir, "scripts")
        os.makedirs(scripts_dir, exist_ok=True)
        backup_path = os.path.join(scripts_dir, spec_filename)
        with open(backup_path, "w", encoding="utf-8") as f:
            f.write(clean_content)

        if page_snapshot:
            snapshot_path = os.path.join(output_dir, "logs", "page_snapshot.txt")
            with open(snapshot_path, "w", encoding="utf-8") as f:
                f.write(page_snapshot)

        updated = dict(state)
        updated.update({
            "generated_scripts": generated_scripts,
            "status": "generated",
            "current_node": "generator",
        })
        return updated

    except Exception as e:
        log.error(f"Generator Agent failed: {e}", exc_info=True)
        updated = dict(state)
        updated.update({
            "status": "failed",
            "error": str(e),
            "current_node": "generator",
        })
        return updated
