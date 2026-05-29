import json
import os
import platform
import re
from typing import Any, Dict, List, Optional

from api.app_utils import load_config
from langchain_openai import AzureChatOpenAI
from utils.token_logging import TokenLoggingCallbackHandler
from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.mcp_client import (
    capture_page_snapshot,
    get_mcp_session,
)
from services.playwright_docx_flow.utils.page_objects_generator import (
    generate_page_objects_folder,
)
from services.playwright_docx_flow.utils.pw_logger import get_logger
from services.playwright_docx_flow.utils.snapshot_locator_utils import (
    build_search_example_snippet,
    build_snapshot_locator_hints,
    postprocess_generated_file,
    validate_generated_locators,
)

# Import Langfuse configuration (gracefully handles if not installed)
try:
    from utils.langfuse_config import log_llm_call, observe_agent
    LANGFUSE_AVAILABLE = True
except ImportError:
    LANGFUSE_AVAILABLE = False
    # Define no-op functions if Langfuse not available
    def observe_agent(name):
        def decorator(func):
            return func
        return decorator
    def log_llm_call(*args, **kwargs):
        pass

log = get_logger("GeneratorAgent")


def _get_llm() -> AzureChatOpenAI:
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0,
        callbacks=[TokenLoggingCallbackHandler("GeneratorAgent")],
    )


def _build_config_ts(base_url: str) -> str:
    linux_cloud = str(platform.system() == "Linux").lower()
    return f"""import {{ defineConfig, devices }} from '@playwright/test';

const _linuxCloud = {linux_cloud};

export default defineConfig({{
  testDir: './tests',
  timeout: _linuxCloud ? 180000 : process.env.CI ? 120000 : 60000,
  expect: {{ timeout: _linuxCloud ? 30000 : process.env.CI ? 30020 : 15000 }},
  fullyParallel: false,
  reporter: [
    ['html', {{ open: 'never', outputFolder: 'playwright-report' }}],
    ['json', {{ outputFile: 'playwright-results.json' }}]
  ],
  use: {{
    baseURL: '{base_url}',
    headless: true,
    ignoreHTTPSErrors: true,
    ...(_linuxCloud
      ? {{
          launchOptions: {{
            args: [
              '--no-sandbox',
              '--disable-setuid-sandbox',
              '--disable-dev-shm-usage',
              '--disable-blink-features=AutomationControlled',
            ],
          }},
        }}
      : {{
          launchOptions: {{
            args: ['--disable-blink-features=AutomationControlled'],
          }},
        }}),
    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
    navigationTimeout: _linuxCloud ? 90000 : 30020,
    actionTimeout: _linuxCloud ? 45000 : process.env.CI ? 30020 : 15000,
    trace: 'on-first-retry',
    screenshot: 'on',
    video: 'on',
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


def _parse_multi_file_response(content: str) -> Dict[str, str]:
    """
    Parse LLM response with FILE markers into a dictionary.
    Example: // FILE: page-objects/ProductPage.ts
    Returns: {"page-objects/ProductPage.ts": "file content..."}
    """
    files = {}
    file_pattern = re.compile(r'^//\s*FILE:\s*(.+?)\s*$', re.MULTILINE | re.IGNORECASE)
    
    matches = list(file_pattern.finditer(content))
    if not matches:
        # If no FILE markers found, treat entire content as test file
        return {"tests/functional.spec.ts": content}
    
    for i, match in enumerate(matches):
        file_path = match.group(1).strip()
        start_pos = match.end()
        end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        file_content = content[start_pos:end_pos].strip()
        files[file_path] = file_content
    
    return files


def _fix_bracket_balance(code: str) -> str:
    """
    Fix unbalanced brackets in TypeScript test files.
    This handles cases where LLM generates incomplete code.
    """
    # First, fix missing expect import if needed
    if 'expect(' in code and "import { Page, Locator }" in code and ", expect }" not in code:
        code = code.replace(
            "import { Page, Locator }",
            "import { Page, Locator, expect }"
        )
    
    # Only process files that have test.describe for bracket balancing
    if 'test.describe(' not in code:
        return code
    
    code = code.rstrip()
    
    # Simple and direct fix: if file has test.describe but doesn't end with });
    # then fix it
    if not code.endswith('});'):
        if code.endswith('}'):
            # Missing ); at the end
            code = code + ');'
        elif code.endswith('})'):
            # Missing ; at the end
            code = code + ';'
        elif code.endswith(';'):
            # Check if we need to add }); 
            # Count test.describe( vs }); to see if unbalanced
            describes = code.count('test.describe(')
            closures = code.count('});')
            if describes > closures:
                code = code + '\n});'
    
    # Ensure newline at end
    if not code.endswith('\n'):
        code = code + '\n'
    
    return code


def _build_generation_prompt(
    test_cases: List[Dict[str, Any]],
    application_url: str,
    base_url: str,
    page_snapshot: Optional[str] = None,
) -> str:
    test_cases_json = json.dumps(test_cases, indent=2)
    snapshot_section = ""
    snapshot_hints = build_snapshot_locator_hints(page_snapshot)
    if page_snapshot:
        truncated = page_snapshot[:8000]
        hints_block = f"\n{snapshot_hints}\n" if snapshot_hints else ""
        snapshot_section = f"""
Page Snapshot (DOM accessibility tree):
{truncated}
{hints_block}
"""

    return f"""You are an expert Playwright automation engineer.

Generate a complete, runnable Playwright test suite using the Page Object Model (POM) pattern.
You MUST generate BOTH page objects AND test spec files.

Application URL: {application_url}
Base URL (for config): {base_url}
{snapshot_section}

Manual Test Cases:
{test_cases_json}

CRITICAL TEST COUNT RULE:
There are exactly {len(test_cases)} test cases above. You MUST generate exactly {len(test_cases)} test() functions
in your tests/functional.spec.ts - one for EACH test case. Do NOT skip, merge, or omit any test case.
Every TC_XXX must appear as a separate test() function.

REQUIREMENTS:
1. Use TypeScript with @playwright/test
2. Import test and expect from @playwright/test
3. Use test.describe to group related tests
4. Use test.step for each manual step
5. Start each test by navigating to the full application URL: {application_url}
6. Each test must be independent and self-contained
7. Use meaningful test names based on test case titles

CRITICAL - SNAPSHOT-DRIVEN LOCATOR DISCOVERY (READ THIS FIRST):
- A Page Snapshot (DOM accessibility tree) is provided above. This is YOUR PRIMARY REFERENCE.
- ALWAYS derive locators from the snapshot - DO NOT hardcode site-specific CSS classes!
- The snapshot shows the EXACT structure of elements on this specific website.
- For ANY element you need to interact with:
  1. Find it in the snapshot by its text content or role
  2. Use the role/name shown in the snapshot
  3. If the snapshot shows `link "Shopping cart (0)"`, use: page.getByRole('link', {{ name: /shopping cart/i }})
  4. If the snapshot shows `textbox "Email:"`, use: page.getByLabel("Email:")
  5. If the snapshot shows `button "Add to cart"`, use: page.getByRole('button', {{ name: /add to cart/i }})
- For cart/basket elements: Find them in the HEADER section of the snapshot, not in product cards
- DO NOT guess or assume CSS classes - every site is different!

SNAPSHOT-DRIVEN ROLE SELECTION:
- DO NOT guess roles. Look up each element in the snapshot.
- Navigation menus often use 'button' or 'menuitem' roles, NOT 'link'. Check the snapshot.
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
- NEVER pass a raw variable into new RegExp() without escaping it first.
  Product names, prices and categories often contain $, ., (, ) which break regex.
    WRONG:   new RegExp(productName, 'i')  ← fails if productName = "$25 Gift"
    CORRECT: new RegExp(productName.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&'), 'i')
  OR prefer: page.getByText(productName)  (exact string match, no regex needed)
- For navigation items or menus that may have multiple matches, append .first():
    page.getByRole('button', {{ name: /gift cards/i }}).first()
- getByLabel and getByPlaceholder MUST use strings that appear in the PAGE SNAPSHOT above
- NEVER invent placeholders (e.g. 'Search Product') — use searchbox/textbox names from snapshot
- If snapshot shows searchbox "Search", use getByRole('searchbox', {{ name: /search/i }}), NOT getByPlaceholder

WAIT AND NAVIGATION RULES (CRITICAL):
- After EVERY click that triggers navigation, add:
    await page.waitForLoadState('domcontentloaded');
- Before clicking any element, add waitFor:
    await element.waitFor({{ state: 'visible' }}); 
    await element.click();
- After page.goto(), always add:
    await page.waitForLoadState('domcontentloaded');

FORM INPUT AND VALUE RULES (CRITICAL):
- When filling quantity fields or inputs, use `.fill()` without aggressively chaining extra asserts.
- DO NOT add a `.toHaveValue` assertion *after* filling the field if the manual test step demands changing it.
- LOOK AT THE PAGE SNAPSHOT to determine the correct form field locators:
  * If snapshot shows `textbox "Label Text:"` use: page.getByLabel("Label Text:")
  * If snapshot shows `textbox` with a placeholder, use: page.getByPlaceholder("placeholder text")
  * If snapshot shows an input with a specific ref, use the visible label or placeholder from snapshot
- Form fields that have unique labels (from snapshot) do NOT need .first()
- After filling form fields, do NOT add waitForLoadState unless a navigation actually occurs
- If a value is displayed as plain text (not an input), verify it with getByText(), NOT fill()

ASSERTION RULES (CRITICAL):
- URL assertions MUST use regex, NEVER exact strings:
    await expect(page).toHaveURL(/gift-cards/);
- NEVER assert hard-coded element counts (.toHaveCount(N)) unless the exact count is explicitly stated in the test case
- For visibility checks, use:
    await expect(element).toBeVisible();
- For text content checks, use regex:
    await expect(element).toContainText(/success/i);

STRICT MODE PREVENTION (CRITICAL — #1 cause of test failure):
- Playwright strict mode requires locators to resolve to EXACTLY ONE element for click(), waitFor(), toBeVisible().
  If multiple elements match, the test WILL fail with "strict mode violation".
- GOLDEN RULE: For EVERY element you interact with (click, fill, waitFor, assert visibility),
  ALWAYS append .first():
    page.getByRole('button', {{ name: /add to cart/i }}).first()
    page.getByRole('link', {{ name: /product name/i }}).first()
  The ONLY exceptions are: page.goto(), page.getByLabel() for form fields (which are unique),
  and page.getByPlaceholder().
- Common elements that appear multiple times on a page:
  * "Add to cart" buttons — appear in main product AND recommendation sections
  * Product links — appear in sidebar AND main grid, as both picture and text links
  * Navigation items — appear in header AND footer
  For ALL of these, use: page.getByRole(...).first()
- For toBeVisible() on lists/grids, ALWAYS use .first():
    await expect(page.locator('.product-item').first()).toBeVisible();
- To verify multiple items exist, use count assertions only if the exact count is in the test case.

TRANSIENT NOTIFICATION / SUCCESS MESSAGE RULES (CRITICAL):
- Success messages (e.g. "product has been added to cart") are transient notifications that auto-dismiss.
- NEVER assert on transient notification text. Instead, verify the SIDE EFFECT of the action:
  * After "Add to cart": Look at the PAGE SNAPSHOT to find the cart/bag element structure.
    - Find the cart link/badge in the snapshot (usually in header/navigation area)
    - Use the EXACT structure from snapshot to build your locator
    - Wait for AJAX update: await page.waitForTimeout(1000);
    - Then verify cart count changed using a locator derived from the snapshot
  * After form submission: check for a confirmation page, URL change, or success element from snapshot
- DO NOT hardcode CSS class selectors - derive them from the snapshot structure
- If a test case asks to verify a "confirmation message", verify the side effect instead (cart badge, 
  URL change, new element appearing) since notifications are unreliable for automation.

DEEP LINK AND NAVIGATION RULES (CRITICAL):
- If the APPLICATION_URL is a deep link (e.g., /category_products/6, /product/123), the PAGE SNAPSHOT
  shows the HOMEPAGE (/) because that's where global elements like search bars, headers, and navigation
  exist.
- If your test needs to interact with a HOMEPAGE element (search box, login link, main navigation):
  * You MUST navigate to the homepage FIRST: await page.goto('/');
  * THEN interact with the element
{build_search_example_snippet(page_snapshot)}
- If your test needs to interact with elements on a SPECIFIC PAGE (e.g., category page products):
  * The test will already start on that page (APPLICATION_URL)
  * Use the snapshot to find elements on THAT specific page
  * Don't navigate away unless the test explicitly requires it
- RULE OF THUMB: If the snapshot shows homepage elements but the test URL is a deep link, you MUST
  add explicit navigation to '/' before interacting with homepage-only elements.

PAGE CONTEXT AWARENESS (CRITICAL - COMMON MISTAKE TO AVOID):
- When a test navigates from one page to another (e.g., search results → product detail), 
  the LOCATORS CHANGE because the DOM is different on each page!
- Example: "Buy Here" link on SEARCH RESULTS vs "Add to Cart" button on PRODUCT DETAIL page
- DO NOT reuse the same locator after navigating to a different page type!
- If a test flow requires:
  1. Search for product on homepage/search results
  2. Click on product to go to detail page
  3. Add to cart
  Then you need TWO different locators:
    * Search results "Buy Here": page.getByRole('link', {{ name: /buy here/i }})
    * Product detail "Add to Cart": page.getByRole('button', {{ name: /add to cart/i }})
- IMPORTANT: If the test clicks on a product link/poster to navigate to its detail page,
  all subsequent actions happen on the PRODUCT DETAIL page, NOT the search results!
- The snapshot only shows ONE page (usually homepage). You must INFER what elements exist on
  other pages based on common e-commerce patterns:
    * Search/list pages: "Buy Here", "Quick Add", "View Details" links
    * Product detail pages: "Add to Cart", "Buy Now" buttons, quantity inputs
    * Cart pages: "Checkout", "Update", "Remove" buttons
- If the test navigates to product detail first, look for "Add to Cart" or similar, NOT "Buy Here"

POPUPS, MODALS, AND NEW TABS (CRITICAL):
- DOM Modals & Floating Overlays (like Login Overlays): The agent MUST be capable of handling a floating Overlay instead of a separate page. Modals are NOT new pages. DO NOT wait for a URL change (toHaveURL) or page load (waitForLoadState) if an action just opens an overlay.
  If clicking "Sign In" or "Login", ASSUME it opens a modal overlay and DO NOT generate a `toHaveURL(/login/)` assertion!
  DO NOT blindly guess `page.getByRole('dialog')`. Many modern sites DO NOT use the `dialog` role! 
  Instead, immediately look for a specific visible element you expect inside the modal (like a generic text heading or the email input box) and wait for IT to be visible:
  `const emailInput = page.getByPlaceholder('Email').first(); await emailInput.waitFor({{ state: 'visible' }});`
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

CART POPUP / SIDE PANEL / OFFCANVAS HANDLING (CRITICAL):
- Many e-commerce sites show a mini-cart popup, side panel, or offcanvas drawer after clicking "Add to Cart".
- This panel may contain: product list, cart total, "View Cart" button, "Checkout" button.
- DO NOT assume the cart elements are on the main page - they are often inside a popup container!
- CORRECT CartPage PATTERN for verifying cart updates:
  ```typescript
  // In page-objects/CartPage.ts
  async assertCartUpdated() {{
    // Wait for any cart popup/panel animation to complete
    await this.page.waitForTimeout(1000);
    
    // DYNAMIC DETECTION - find visible cart panel/offcanvas
    const cartPanelSelector = await this.page.evaluate(() => {{
      const candidates = [
        ...document.querySelectorAll('[class*="offcanvas"]'),
        ...document.querySelectorAll('[class*="drawer"]'),
        ...document.querySelectorAll('[class*="mini-cart"]'),
        ...document.querySelectorAll('[class*="cart-panel"]'),
        ...document.querySelectorAll('[id*="cart"]'),
      ];
      
      for (const el of candidates) {{
        const style = window.getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        if (style.display !== 'none' && rect.width > 100 && rect.height > 100) {{
          if (el.id) return '#' + el.id;
          const classes = Array.from(el.classList).slice(0, 2).map(c => '.' + c).join('');
          return el.tagName.toLowerCase() + classes;
        }}
      }}
      return null;
    }});
    
    if (cartPanelSelector) {{
      const cartPanel = this.page.locator(cartPanelSelector).first();
      await expect(cartPanel).toBeVisible();
      // Verify the panel has content (product was added)
      await expect(cartPanel).not.toBeEmpty();
    }} else {{
      // Fallback: verify cart badge/count in header changed
      const cartLink = this.page.getByRole('link', {{ name: /cart|bag|basket/i }}).first();
      await expect(cartLink).toBeVisible();
    }}
  }}
  ```
- NEVER use hardcoded CSS selectors like '.flyout-cart' or '.mini-cart' - different sites use different classes!
- NEVER use icon unicode characters (like \uf244) as locator names - these are font icons, not accessible text!
- The dynamic detection approach finds the popup at runtime regardless of the site's CSS class naming.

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
- DYNAMIC CONTENT: Always `await` expected state changes (like skeletons disappearing or badges updating) rather than hard-coding `page.waitForTimeout(10000);`.

PAGE OBJECT MODEL STRUCTURE (CRITICAL):
You MUST generate your output in the following format with clear file markers:

// FILE: page-objects/ProductPage.ts
[Page object code here]

// FILE: page-objects/CartPage.ts
[Page object code here]

// FILE: tests/functional.spec.ts
[Test spec code here]

PAGE OBJECT REQUIREMENTS:
1. Create ONE page object class for each unique page/component in your tests
2. Each page object should:
   - Import {{ Page, Locator, expect }} from '@playwright/test' (include expect if page object has assertion methods)
   - Have a constructor that accepts Page
   - Define locators as private/public properties
   - Provide action methods (e.g., fillRecipientName, clickAddToCart)
   - Provide assertion helper methods (e.g., assertRecipientNameVisible)
3. Use SNAPSHOT-DRIVEN locators in page objects (same rules as above)
4. For HomePage search fields, prefer getByRole('searchbox') or input[type="search"] — never hallucinated placeholders
5. A template HomePage.ts with resilient search locators already exists — extend it; do not replace search locators with invented placeholders
6. Apply .first() in page object locators where needed
7. Export the page object class

EXAMPLE PAGE OBJECT:
// FILE: page-objects/ProductPage.ts
import {{ Page, Locator, expect }} from '@playwright/test';

export class ProductPage {{
  readonly page: Page;
  readonly recipientNameInput: Locator;
  readonly addToCartButton: Locator;

  constructor(page: Page) {{
    this.page = page;
    this.recipientNameInput = page.getByLabel("Recipient's Name:");
    this.addToCartButton = page.getByRole('button', {{ name: /add to cart/i }}).first();
  }}

  async goto() {{
    await this.page.goto('{application_url}');
    await this.page.waitForLoadState('domcontentloaded');
  }}

  async fillRecipientName(name: string) {{
    await this.recipientNameInput.fill(name);
  }}

  async clickAddToCart() {{
    await this.addToCartButton.waitFor({{ state: 'visible' }});
    await this.addToCartButton.click();
    await this.page.waitForTimeout(1000);
  }}
}}

TEST SPEC REQUIREMENTS:
1. Import page objects: import {{ ProductPage }} from '../page-objects/ProductPage';
2. Create page object instances in test setup
3. Use page object methods instead of direct page interactions
4. Keep test.step structure for readability

EXAMPLE TEST SPEC:
// FILE: tests/functional.spec.ts
import {{ test, expect }} from '@playwright/test';
import {{ ProductPage }} from '../page-objects/ProductPage';

test.describe('Product Tests', () => {{
  test('TC_001: Test example', async ({{ page }}) => {{
    const productPage = new ProductPage(page);
    
    await test.step('Navigate to product page', async () => {{
      await productPage.goto();
    }});

    await test.step('Fill recipient details', async () => {{
      await productPage.fillRecipientName('John Doe');
    }});
  }});
}});

Return your output with FILE markers as shown above. No markdown code fences."""


def _parse_multi_file_response(content: str) -> Dict[str, str]:
    """
    Parse LLM response with FILE markers into a dictionary.
    Example: // FILE: page-objects/ProductPage.ts
    Returns: {"page-objects/ProductPage.ts": "file content..."}
    """
    files = {}
    file_pattern = re.compile(r'^//\s*FILE:\s*(.+?)\s*$', re.MULTILINE | re.IGNORECASE)
    
    matches = list(file_pattern.finditer(content))
    if not matches:
        # If no FILE markers found, treat entire content as test file
        return {"tests/functional.spec.ts": content}
    
    for i, match in enumerate(matches):
        file_path = match.group(1).strip()
        start_pos = match.end()
        end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        file_content = content[start_pos:end_pos].strip()
        files[file_path] = file_content
    
    return files


def _fix_bracket_balance(code: str) -> str:
    """
    Fix unbalanced brackets in TypeScript test files.
    This handles cases where LLM generates incomplete code.
    """
    # First, fix missing expect import if needed
    if 'expect(' in code and "import { Page, Locator }" in code and ", expect }" not in code:
        code = code.replace(
            "import { Page, Locator }",
            "import { Page, Locator, expect }"
        )
    
    # Only process files that have test.describe for bracket balancing
    if 'test.describe(' not in code:
        return code
    
    code = code.rstrip()
    
    # Simple and direct fix: if file has test.describe but doesn't end with });
    # then fix it
    if not code.endswith('});'):
        if code.endswith('}'):
            # Missing ); at the end
            code = code + ');'
        elif code.endswith('})'):
            # Missing ; at the end
            code = code + ';'
        elif code.endswith(';'):
            # Check if we need to add }); 
            # Count test.describe( vs }); to see if unbalanced
            describes = code.count('test.describe(')
            closures = code.count('});')
            if describes > closures:
                code = code + '\n});'
    
    # Ensure newline at end
    if not code.endswith('\n'):
        code = code + '\n'
    
    return code


def _postprocess_generated_code(code: str) -> str:
    unescaped_dollar_pattern = re.compile(r"(/(?:[^/\\]|\\.)*?)(?<!\\)\$(\d)")

    def _fix_dollars(text: str) -> str:
        return unescaped_dollar_pattern.sub(r"\1\\\$\2", text)

    code = _fix_dollars(code)

    new_regexp_pattern = re.compile(
        r"new\s+RegExp\s*\(\s*(\w+)\s*,\s*['\"]i['\"]\s*\)"
    )

    _ESCAPE_HELPER = (
        "function _escapeRegex(s: string): string {\n"
        "  return s.replace(/[.*+?^${}()|[\\]\\\\]/g, '\\\\$&');\n"
        "}\n\n"
    )

    def _fix_new_regexp(text: str) -> str:
        if not new_regexp_pattern.search(text):
            return text
        text = new_regexp_pattern.sub(
            lambda m: f"new RegExp(_escapeRegex({m.group(1)}), 'i')",
            text,
        )
        if "_escapeRegex" in text and "_ESCAPE_HELPER" not in text:
            import_end = 0
            for m in re.finditer(r"^import .+$", text, re.MULTILINE):
                import_end = m.end()
            if import_end > 0:
                text = text[:import_end] + "\n\n" + _ESCAPE_HELPER + text[import_end:]
            else:
                text = _ESCAPE_HELPER + text
        return text

    code = _fix_new_regexp(code)

    lines = code.split("\n")
    processed = []
    variable_locators: Dict[str, bool] = {}

    css_locator_pattern = re.compile(
        r"""(\w+)\s*=\s*page\.locator\(['"]([^'"]+)['"]\)"""
    )
    role_text_pattern = re.compile(
        r"""(\w+)\s*=\s*page\.(?:getByRole|getByText)\("""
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


@observe_agent("generator")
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
        
        # Create page-objects folder for page object models
        page_objects_dir = os.path.join(output_dir, "page-objects")
        os.makedirs(page_objects_dir, exist_ok=True)
        log.info(f"Created page-objects folder: {page_objects_dir}")
        generate_page_objects_folder(output_dir, base_url)

        llm = _get_llm()
        generated_scripts: List[str] = []

        prompt = _build_generation_prompt(
            test_cases, application_url, base_url, page_snapshot
        )
        log.info("Calling LLM for test generation...")
        response = await llm.ainvoke(prompt)

        # Log to Langfuse
        log_llm_call(
            "generator",
            prompt,
            response,
            metadata={"agent": "generator", "test_count": len(test_cases)}
        )

        raw_content = response.content if hasattr(response, "content") else str(response)

        clean_content = raw_content.strip()
        if clean_content.startswith("```"):
            lines = clean_content.split("\n")
            lines = lines[1:] if lines[0].startswith("```") else lines
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            clean_content = "\n".join(lines)

        # Parse multi-file response (page objects + tests)
        files = _parse_multi_file_response(clean_content)
        log.info(f"Parsed {len(files)} file(s) from LLM response")
        log.info(f"File names: {list(files.keys())}")
        if "page-objects/" not in str(files.keys()):
            log.warning("WARNING: No page-objects files found! LLM response may not include FILE markers.")

        locator_warnings = validate_generated_locators(files, page_snapshot)
        for warning in locator_warnings:
            log.warning(warning)

        for file_path, file_content in files.items():
            processed_content = _postprocess_generated_code(file_content)
            processed_content = _fix_bracket_balance(processed_content)
            processed_content = postprocess_generated_file(
                file_path, processed_content, page_snapshot
            )

            full_path = os.path.join(output_dir, file_path)

            file_dir = os.path.dirname(full_path)
            os.makedirs(file_dir, exist_ok=True)

            with open(full_path, "w", encoding="utf-8") as f:
                f.write(processed_content)

            log.info(f"Written {file_path}: {full_path}")
            generated_scripts.append(full_path)

        expected_count = len(test_cases)
        spec_files = [f for f in files if f.startswith("tests/") and f.endswith(".spec.ts")]
        actual_count = 0
        for sf in spec_files:
            actual_count += files[sf].count("test(")
        if actual_count < expected_count:
            log.warning(
                f"Test count mismatch: expected {expected_count} tests from input, "
                f"but LLM generated {actual_count} test() functions"
            )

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
