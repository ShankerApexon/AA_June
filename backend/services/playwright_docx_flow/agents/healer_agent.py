import asyncio
import json
import os
import platform
import re
import time
from typing import Any, Dict, List, Optional

from api.app_utils import load_config
from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langchain_openai import AzureChatOpenAI
from utils.token_logging import TokenLoggingCallbackHandler
from services.playwright_docx_flow.graph.playwright_docx_state import PlaywrightDocxState
from services.playwright_docx_flow.services.executor import run_single_test
from services.playwright_docx_flow.services.mcp_client import (
    build_healer_toolkit,
    capture_page_snapshot,
    get_mcp_session,
)
from services.playwright_docx_flow.utils.pw_logger import get_logger
from services.playwright_docx_flow.utils.snapshot_locator_utils import (
    build_snapshot_locator_hints,
    load_snapshot_from_output,
    postprocess_generated_file,
)
from services.playwright_docx_flow.utils.prompt_loader import get_official_prompt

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

log = get_logger("HealerAgent")

MAX_RETRIES = 3
MAX_TOOL_ITERATIONS = 3
_HEAL_TOOL_TIMEOUT = int(os.environ.get("HEAL_TOOL_TIMEOUT_SEC", "180" if platform.system() == "Linux" else "90"))
_HEAL_LLM_TIMEOUT = float(os.environ.get("HEALER_LLM_TIMEOUT_SEC", "120"))
_HEALER_WALL_BUDGET_SEC = float(os.environ.get("HEALER_WALL_BUDGET_SEC", "1800" if platform.system() == "Linux" else "720"))
_TOOL_INVOKE_TIMEOUT = 45.0


def _get_llm() -> AzureChatOpenAI:
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0,
        callbacks=[TokenLoggingCallbackHandler("HealerAgent")],
    )


def _build_heal_prompt(
    test_code: str,
    error_message: str,
    test_name: str,
    page_snapshot: Optional[str] = None,
    full_file_context: Optional[str] = None,
    page_objects_context: Optional[Dict[str, str]] = None,
) -> str:
    snapshot_section = page_snapshot[:6000] if page_snapshot else "No page snapshot available."
    snapshot_hints = build_snapshot_locator_hints(page_snapshot)
    hints_block = f"\n{snapshot_hints}\n" if snapshot_hints else ""
    context_section = full_file_context if full_file_context else "No full file context available."

    po_section = ""
    if page_objects_context:
        po_parts = []
        for rel_path, content in page_objects_context.items():
            po_parts.append(f"--- FILE: {rel_path} ---\n{content}\n--- END FILE ---")
        po_section = "\n\nPage Object Files (read these — errors may originate here, not in the spec):\n" + "\n\n".join(po_parts)

    official_prompt = get_official_prompt("healer")
    return f"""{official_prompt}

Healing Context:
- test_name: {test_name}
- error_message: {error_message}

Current Page Snapshot (live DOM — authoritative selector source):
{snapshot_section}
{hints_block}

CRITICAL SELECTOR RULES — MUST FOLLOW EXACTLY:
1. The snapshot above is the ONLY authoritative source for selectors.

1a. PLACEHOLDER RULES (CRITICAL):
   - getByPlaceholder() and [placeholder="..."] MUST match text in the snapshot.
   - NEVER use getByPlaceholder('Search Product') unless that exact string appears in the snapshot.
   - If snapshot shows searchbox "Search", use getByRole('searchbox', {{ name: /search/i }}).first()
   - Prefer template HomePage search locators: getByRole('searchbox') or input[type="search"].

2. FORBIDDEN LOCATOR SYNTAX:
   NEVER use [ref="..."] or any pattern like [ref=eXX] — these are MCP internal references that
   DO NOT EXIST in the real browser DOM.

3. SEMANTIC LOCATORS ARE PREFERRED (most robust):
   - page.getByRole('button', {{ name: 'Add to cart' }})
   - page.getByLabel('Email address')
   - page.getByText('Product Name')
   - page.getByPlaceholder('Enter your name')

4. If error says "element not found" for a toast/notification message like
   "Product has been added to the shopping cart": that message auto-dismisses in milliseconds.
   Replace the assertion with a STABLE side-effect check:
   - Navigate to the cart page and verify the product row exists there, OR
   - Check that the cart badge/counter in the header updated.

5. CART POPUP / SIDE PANEL / OFFCANVAS DETECTION (CRITICAL):
   Many sites show cart contents in a popup/drawer/offcanvas after "Add to Cart".
   If the test fails looking for cart elements, check if they're in a side panel:
   - DO NOT use hardcoded selectors like '.flyout-cart' or '.mini-cart'!
   - DO NOT use icon unicode characters (like \\uf244) as locator names!
   - USE DYNAMIC DETECTION to find the cart panel:
     ```typescript
     const cartPanelSelector = await this.page.evaluate(() => {{
       const candidates = [
         ...document.querySelectorAll('[class*="offcanvas"]'),
         ...document.querySelectorAll('[class*="drawer"]'),
         ...document.querySelectorAll('[class*="mini-cart"]'),
         ...document.querySelectorAll('[class*="cart"]'),
       ];
       for (const el of candidates) {{
         const style = window.getComputedStyle(el);
         const rect = el.getBoundingClientRect();
         if (style.display !== 'none' && rect.width > 100 && rect.height > 100) {{
           if (el.id) return '#' + el.id;
           return el.tagName.toLowerCase() + Array.from(el.classList).slice(0, 2).map(c => '.' + c).join('');
         }}
       }}
       return null;
     }});
     if (cartPanelSelector) {{
       const cartPanel = this.page.locator(cartPanelSelector).first();
       await expect(cartPanel).toBeVisible();
     }}
     ```

5a. CART BADGE LOCATOR FIX (VERY COMMON BUG):
    If error mentions icon unicode characters (\\uf244, \\ue8cc, etc.) in locators:
    - WRONG: page.getByRole('button', {{ name: /\\uf244/i }})
    - WRONG: page.getByRole('button', {{ name: //i }})  // Empty regex!
    The cart icon button should use an ID or ARIA selector, NOT icon text:
    - CORRECT: page.locator('#header-cart-overview') or page.locator('[data-bs-toggle="offcanvas"][title*="Cart"]')
    - CORRECT: page.locator('[class*="cart"]').first()
    To verify cart updated, check the offcanvas/drawer that opens, not the header icon text!

6. CRITICAL: If the test is looking for an element (e.g., search box) that exists in the snapshot
   but NOT on the test's starting URL (e.g., a deep link like /category_products/6):
   - The test MUST navigate to the page where the element exists FIRST (usually the homepage '/').
   - Example fix: Add await page.goto('/') or await homePage.open() BEFORE trying to interact
     with the search box.
   - Check the snapshot — it shows the homepage DOM. If the test URL is a deep link category page,
     the search box won't be there unless you navigate to '/' first.

7. If using new RegExp(variable, 'i') and variable contains $, ., (, ), [:
   escape it first: new RegExp(variable.replace(/[.*+?^${{}}()|[\\]\\\\]/g, '\\\\$&'), 'i')

8. PAGE CONTEXT AWARENESS (VERY COMMON FAILURE PATTERN):
   - If a test NAVIGATES from one page to another (e.g., clicking a product to go from search results
     to product detail page), the locators for the SECOND page are DIFFERENT!
   - EXAMPLE ERROR: "waiting for getByRole('link', {{ name: /buy here/i }}) to be visible" TIMEOUT
     after the test clicked on a product link.
   - ROOT CAUSE: The test clicked on a product → navigated to PRODUCT DETAIL page → but then tried
     to use "Buy Here" locator which only exists on SEARCH RESULTS page.
   - FIX: On product detail pages, use "Add to Cart" button locator instead:
     page.getByRole('button', {{ name: /add to cart/i }}).first()
   - PATTERN TO RECOGNIZE: If test calls clickProductLink() or clickPoster() BEFORE calling
     clickBuyNow(), the test is on PRODUCT DETAIL page, not search results!
   - LOCATORS BY PAGE TYPE:
     * SEARCH RESULTS: "Buy Here" links, "Quick Add", product cards
     * PRODUCT DETAIL: "Add to Cart" buttons, quantity inputs, product images

ERROR SOURCE IDENTIFICATION:
- Read the error stack trace carefully. The error may originate in a Page Object file.
- Example: "at ProductPage.assertConfirmationMessage (page-objects/ProductPage.ts:57)" means the
  bug is in ProductPage.ts line 57, NOT in the spec file.
- You MUST fix the file where the error actually occurs.{po_section}

9. FONT ICON SEARCH BUTTONS (NO ACCESSIBLE TEXT):
    If the error is waiting for getByRole('button', {{ name: /search/i }}) or
    locator('button:has-text("\u00ef\u0094\u00aa")') — the search button uses a font icon with NO text.
    NEVER use getByRole or has-text for icon-only buttons.
    Instead, submit the search by pressing Enter on the input field:
      await searchInput.press('Enter');
    Or use a structural CSS selector:
      page.locator('button[type="submit"]').first()
      page.locator('form button').first()
    Check the snapshot — if the button has no accessible name, use press('Enter').

10. SEARCH RESULTS PAGE — "BUY HERE" LINK LOCATOR:
    After performing a search, the page navigates to a SEARCH RESULTS page whose DOM is
    DIFFERENT from the homepage snapshot. The "Buy Here" link is a standalone anchor tag
    in each product card — it is NOT a sibling or child of the product heading.
    NEVER use parent traversal like: getByRole('heading', {{ name: /product/i }}).locator('..').getByRole('link', ...)
    CORRECT approach — use the link text directly:
      page.getByRole('link', {{ name: /buy here/i }}).first()
    If multiple "Buy Here" links exist, filter by product name using filter():
      page.getByRole('link', {{ name: /buy here/i }}).first()
    Always add waitForLoadState('domcontentloaded') after the search before looking for results.

11. HEALER OUTPUT CONTRACT — ALWAYS RETURN A test() BLOCK:
    When healing a spec file test, you MUST always return a valid test() function block.
    NEVER return a page object class, explanation text, or imports-only code as the fix.
    If the fix requires changing a page object AND the spec, use HEAL_FILE markers for both.
    If you only fix the page object, you MUST still include the original test() block
    unchanged under a HEAL_FILE marker for the spec file so the output is valid.

Full Spec File Context:
{context_section}

Failing Test Block:
{test_code}

Output Contract:
- If the fix is ONLY in the spec file: return just the fixed test() function block (raw TypeScript,
  no markdown fences, no imports, no describe wrapper).
- If the fix is in a PAGE OBJECT file (or BOTH): return ALL fixed files using this format:
    // HEAL_FILE: page-objects/ProductPage.ts
    <complete fixed TypeScript file content>
    // HEAL_FILE: tests/functional.spec.ts
    <complete fixed test function block only>
  Include HEAL_FILE markers for every file that needs changes.
- The test function must keep the same name as the original.
"""


def _strip_markdown_fences(text: str) -> str:
    # Try to extract typed code blocks (typescript, javascript, ts)
    typed_match = re.search(
        r"```(?:typescript|javascript|ts)\s*\n([\s\S]*?)\n```",
        text,
        re.IGNORECASE,
    )
    if typed_match:
        return typed_match.group(1).strip()
    
    # Try to extract any code block
    any_match = re.search(r"```[^\n]*\n([\s\S]*?)\n```", text)
    if any_match:
        return any_match.group(1).strip()
    
    # Fallback: remove leading/trailing fences
    t = text.strip()
    lines = t.split("\n")
    
    # Remove leading fence
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    
    # Remove trailing fence
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]
    
    result = "\n".join(lines).strip()
    
    # Additional check: if the result starts with plain text before imports,
    # try to find and extract just the code portion
    if result and not result.startswith("import ") and "import { test" in result:
        # Find the first import statement
        import_index = result.find("import ")
        if import_index > 0:
            # Extract everything from the first import onwards
            result = result[import_index:].strip()
    # Also check if result has "import " at start but contains explanatory text after it
    elif result.startswith("import "):
        # Check if there's explanatory text in the middle
        lines = result.split("\n")
        filtered_lines = []
        in_code_block = False
        
        for line in lines:
            stripped = line.strip()
            
            # Keep import statements and mark that we're in code
            if stripped.startswith("import "):
                filtered_lines.append(line)
                in_code_block = True
                continue
            
            # Keep empty lines if we're in code
            if not stripped:
                if in_code_block:
                    filtered_lines.append(line)
                continue
            
            # Once we see test.describe or other code patterns, we're definitely in code
            code_indicators = ["test.", "describe", "async ", "await ", "const ", "let ", "var ", 
                             "function ", "export ", "{", "}", "(", ")", "[", "]", "//", "*/"]
            if any(indicator in stripped for indicator in code_indicators):
                filtered_lines.append(line)
                in_code_block = True
                continue
            
            # Skip lines that look like plain English explanations
            # (sentences with spaces, no code syntax)
            if in_code_block and not any(char in line for char in ["(", ")", "{", "}", "=", ";"]):
                # This might be an explanation, skip it
                continue
            
            # Default: keep the line if we're in a code block
            if in_code_block:
                filtered_lines.append(line)
        
        result = "\n".join(filtered_lines).strip()
    
    return result


def _read_project_source_files(output_dir: str) -> Dict[str, str]:
    source_files: Dict[str, str] = {}
    for sub in ("page-objects", "tests"):
        folder = os.path.join(output_dir, sub)
        if not os.path.isdir(folder):
            continue
        for fname in os.listdir(folder):
            if not fname.endswith(".ts"):
                continue
            rel = f"{sub}/{fname}"
            try:
                with open(os.path.join(folder, fname), "r", encoding="utf-8") as fh:
                    source_files[rel] = fh.read()
            except Exception as exc:
                log.warning(f"Could not read {rel}: {exc}")
    return source_files


def _identify_error_source_file(error_message: str, output_dir: str) -> Optional[str]:
    """
    Identify the source file where the error originated from the stack trace.
    Supports both page-objects/*.ts and tests/*.spec.ts files.
    """
    # Pattern to extract file paths from stack traces
    # Handles both Windows (C:\path\to\file.ts) and Unix (/path/to/file.ts) paths
    pattern = re.compile(
        r"at\s+[\w.]+\s+\(([^)]+\.ts):[\d]+:[\d]+\)"
    )
    matches = pattern.findall(error_message)

    # Also try alternative stack trace format (without parentheses)
    if not matches:
        alt_pattern = re.compile(r"([^\s]+\.ts):(\d+):(\d+)")
        matches = alt_pattern.findall(error_message)
        if matches:
            matches = [m[0] for m in matches]  # Extract just the path

    # Try to find class.method mentions that imply page object files
    if not matches:
        # Pattern like "CartPage.assertCartUpdated" or "at CartPage."
        class_pattern = re.compile(r"(?:at\s+)?(\w+Page)\.\w+")
        class_matches = class_pattern.findall(error_message)
        for class_name in class_matches:
            # Check if a corresponding page object file exists
            candidate_file = f"{class_name}.ts"
            candidate_path = os.path.join(output_dir, "page-objects", candidate_file)
            if os.path.exists(candidate_path):
                return f"page-objects/{candidate_file}"

    if not matches:
        return None
    
    for full_path in matches:
        # Normalize path separators
        normalized_path = full_path.replace("\\", "/")
        
        # Check if path contains page-objects or tests directory
        if "page-objects/" in normalized_path or "page-objects\\" in full_path:
            # Extract the page-objects/FileName.ts part
            parts = normalized_path.split("page-objects/")
            if len(parts) < 2:
                parts = full_path.replace("\\", "/").split("page-objects/")
            if len(parts) > 1:
                filename = parts[-1].split("/")[0]  # Get just the filename
                rel_path = f"page-objects/{filename}"
                candidate = os.path.join(output_dir, "page-objects", filename)
                if os.path.exists(candidate):
                    return rel_path
        elif "tests/" in normalized_path or "\\tests\\" in full_path:
            # Extract the tests/FileName.spec.ts part
            parts = normalized_path.split("tests/")
            if len(parts) < 2:
                parts = full_path.replace("\\", "/").split("tests/")
            if len(parts) > 1:
                filename = parts[-1].split("/")[0]  # Get just the filename
                rel_path = f"tests/{filename}"
                candidate = os.path.join(output_dir, "tests", filename)
                if os.path.exists(candidate):
                    return rel_path
    
    return None


def _parse_healed_multi_file_response(content: str) -> Dict[str, str]:
    heal_pattern = re.compile(r"^//\s*HEAL_FILE:\s*(.+?)\s*$", re.MULTILINE)
    matches = list(heal_pattern.finditer(content))
    if not matches:
        return {}
    files: Dict[str, str] = {}
    for i, match in enumerate(matches):
        rel_path = match.group(1).strip()
        start_pos = match.end()
        end_pos = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        files[rel_path] = content[start_pos:end_pos].strip()
    return files


async def _tool_calling_heal(
    llm: AzureChatOpenAI,
    application_url: str,
    mcp,
    test_name: str,
    error_msg: str,
    test_block: str,
    full_file_code: str,
    send_full_file: bool,
    previous_attempts_context: Optional[List[Dict[str, Any]]] = None,
    evaluator_mcp_notes: Optional[str] = None,
    page_objects_context: Optional[Dict[str, str]] = None,
) -> Optional[str]:
    tools = build_healer_toolkit(mcp)
    tool_llm = llm.bind_tools(tools)

    page_snapshot: Optional[str] = None
    try:
        # Determine the correct starting URL for the snapshot
        # Most tests start from the homepage, not deep links
        # Extract base URL and navigate to root path
        from urllib.parse import urlparse, urlunparse
        parsed = urlparse(application_url)
        
        # Detect if application_url is a deep link
        path = parsed.path or "/"
        path_parts = [p for p in path.split("/") if p]
        
        # Common homepage indicators
        homepage_indicators = {"", "index", "home", "index.html", "index.php", "default"}
        
        # Check if this is a deep link (multiple path segments and last segment isn't a homepage indicator)
        is_deep_link = len(path_parts) > 1 and path_parts[-1].lower() not in homepage_indicators
        
        if is_deep_link:
            # Navigate to homepage - keep first path segment (often locale like en-US) if it looks like locale
            # Otherwise navigate to root
            if path_parts and len(path_parts[0]) <= 5 and "-" in path_parts[0]:
                # Looks like locale pattern (e.g., en-US, fr-FR)
                homepage_path = "/" + path_parts[0] + "/"
            else:
                # Navigate to absolute root
                homepage_path = "/"
            
            snapshot_url = urlunparse((parsed.scheme, parsed.netloc, homepage_path, "", "", ""))
            log.info(f"Detected deep link {application_url}, using homepage {snapshot_url} for snapshot")
        else:
            snapshot_url = application_url
        
        page_snapshot = await capture_page_snapshot(mcp, snapshot_url)
    except Exception as e:
        log.warning(f"MCP snapshot capture failed: {e}")

    system_prompt = (
        f"{get_official_prompt('healer')}\n\n"
        "Follow this role prompt strictly and return only fixed test function code."
    )

    user_prompt = f"Application URL: {application_url}\n\n" + _build_heal_prompt(
        test_block,
        error_msg,
        test_name,
        page_snapshot,
        full_file_context=full_file_code if not send_full_file else None,
        page_objects_context=page_objects_context,
    )
    if evaluator_mcp_notes:
        user_prompt += f"\n\nEVALUATOR MCP NOTES:\n{evaluator_mcp_notes}\n"
    if previous_attempts_context:
        user_prompt += (
            "\n\nPREVIOUS FAILED HEALING ATTEMPTS (DO NOT repeat the same approach):\n"
        )
        for prev in previous_attempts_context:
            user_prompt += (
                f"\n--- Attempt {prev['attempt']} ---\n"
                f"Error after fix: {prev['error'][:500]}\n"
            )
        user_prompt += (
            "\nYou MUST try a FUNDAMENTALLY DIFFERENT approach than the above."
        )

    messages: List[Any] = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]

    for _ in range(MAX_TOOL_ITERATIONS):
        try:
            response = await asyncio.wait_for(
                tool_llm.ainvoke(messages),
                timeout=_TOOL_INVOKE_TIMEOUT,
            )
        except asyncio.TimeoutError:
            log.warning(
                "Healer tool-calling LLM step timed out after %.0fs for test '%s'",
                _TOOL_INVOKE_TIMEOUT,
                test_name,
            )
            return None

        # Log to Langfuse
        log_llm_call("healer_tool_calling", messages, response, metadata={"agent": "healer", "test_name": test_name})

        tool_calls = getattr(response, "tool_calls", None) or []
        content = getattr(response, "content", None)
        if tool_calls:
            messages.append(response)
            for tc in tool_calls:
                name = tc.get("name")
                args = tc.get("args") or {}
                if "arguments" in args and isinstance(args.get("arguments"), dict) and len(args) == 1:
                    args = args["arguments"]
                tc_id = tc.get("id") or ""
                try:
                    result = await mcp.call_tool(name, args)
                except Exception as e:
                    result = {"error": str(e)}
                tool_content = json.dumps(result)[:20000]
                messages.append(ToolMessage(content=tool_content, tool_call_id=tc_id))
            continue
        if content:
            return _strip_markdown_fences(str(content))
    return None


def _extract_test_block(file_content: str, test_name: str):
    pattern = re.compile(r"(\btest\s*\()")

    best_start = -1
    normalized_name = test_name.replace("\\", "")
    for m in pattern.finditer(file_content):
        line_start = file_content.rfind("\n", 0, m.start()) + 1
        remaining = file_content[line_start:]
        chunk = remaining[:500].replace("\\", "")
        if normalized_name in chunk:
            best_start = line_start
            break

    if best_start == -1:
        return None, -1, -1

    arrow_pos = file_content.find("=>", best_start)
    if arrow_pos == -1:
        return None, -1, -1

    body_brace = file_content.find("{", arrow_pos)
    if body_brace == -1:
        return None, -1, -1

    brace_depth = 0
    end = body_brace
    for pos in range(body_brace, len(file_content)):
        ch = file_content[pos]
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth -= 1
            if brace_depth == 0:
                scan = pos + 1
                while scan < len(file_content) and file_content[scan] in " \t\r\n":
                    scan += 1
                if scan < len(file_content) and file_content[scan] == ")":
                    scan += 1
                if scan < len(file_content) and file_content[scan] == ";":
                    scan += 1
                end = scan
                break

    test_block = file_content[best_start:end].strip()
    return test_block, best_start, end


def _replace_test_block(file_content: str, start: int, end: int, new_block: str) -> str:
    return file_content[:start] + new_block + file_content[end:]


def _deduplicate_tests(file_content: str) -> str:
    lines = file_content.splitlines(keepends=True)
    title_pattern = re.compile(r"^\s*test\s*\(['\"](.+?)['\"]")

    test_ranges: list[tuple[str, int, int]] = []
    i = 0
    while i < len(lines):
        m = title_pattern.match(lines[i])
        if m:
            title = m.group(1)
            brace_depth = 0
            found_open = False
            j = i
            while j < len(lines):
                for ch in lines[j]:
                    if ch == "{":
                        brace_depth += 1
                        found_open = True
                    elif ch == "}":
                        brace_depth -= 1
                if found_open and brace_depth == 0:
                    test_ranges.append((title, i, j))
                    i = j + 1
                    break
                j += 1
            else:
                i += 1
        else:
            i += 1

    # Keep LAST occurrence of each test (preserves most recent healed version)
    seen: dict[str, int] = {}
    for idx, (title, start_ln, end_ln) in enumerate(test_ranges):
        seen[title] = idx  # This will keep overwriting, so last one wins

    keep_indices = set(seen.values())
    remove_line_ranges: set[int] = set()
    removed_tests = []
    for idx, (title, start_ln, end_ln) in enumerate(test_ranges):
        if idx not in keep_indices:
            removed_tests.append(f"{title} (duplicate at lines {start_ln}-{end_ln})")
            for ln in range(start_ln, end_ln + 1):
                remove_line_ranges.add(ln)

    if removed_tests:
        log.info(f"Deduplication removed {len(removed_tests)} older version(s), keeping latest healed version")

    if not remove_line_ranges:
        return file_content

    cleaned = [line for ln_num, line in enumerate(lines) if ln_num not in remove_line_ranges]
    result = "".join(cleaned)
    
    # Verify we didn't lose tests incorrectly - count test( occurrences
    original_test_count = file_content.count("test(")
    cleaned_test_count = result.count("test(")
    if cleaned_test_count < original_test_count:
        log.info(f"Deduplication: {original_test_count} tests → {cleaned_test_count} tests (removed {original_test_count - cleaned_test_count} duplicates)")
    
    return result


def _extract_first_test_function(content: str) -> Optional[str]:
    match = re.search(r"\btest\s*\(", content)
    if not match:
        return None

    start = match.start()
    arrow_pos = content.find("=>", start)
    if arrow_pos == -1:
        return None

    body_brace = content.find("{", arrow_pos)
    if body_brace == -1:
        return None

    brace_depth = 0
    end = -1
    for pos in range(body_brace, len(content)):
        ch = content[pos]
        if ch == "{":
            brace_depth += 1
        elif ch == "}":
            brace_depth -= 1
            if brace_depth == 0:
                scan = pos + 1
                while scan < len(content) and content[scan] in " \t\r\n":
                    scan += 1
                if scan < len(content) and content[scan] == ")":
                    scan += 1
                if scan < len(content) and content[scan] == ";":
                    scan += 1
                end = scan
                break

    if end == -1:
        return None

    block = content[start:end].strip()
    if not block.startswith("test(") and not block.startswith("test ("):
        return None
    return block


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


def _postprocess_generated_code(code: str, base_url: str = "") -> str:
    """
    Post-process generated test code to:
    1. Replace hardcoded URLs with relative paths
    2. Escape unescaped dollar signs in regex
    3. Add missing imports
    4. Add .first() to ambiguous selectors to avoid strict mode violations
    """
    # STEP 1: Replace hardcoded URLs with relative paths
    if base_url:
        # Pattern: page.goto('http://localhost:8080/path') -> page.goto('/path')
        # This handles both single and double quotes
        import re as regex_re
        
        # Escape special regex characters in base_url
        escaped_base_url = regex_re.escape(base_url)
        
        # Replace full URLs with relative paths in page.goto()
        # Matches: page.goto('http://localhost:8080/en-US/') -> page.goto('/en-US/')
        pattern = rf"(page\.goto\s*\(\s*)(['\"])({escaped_base_url})([^'\"]*?)(\2)"
        replacement = r"\1\2\4\5"
        code = regex_re.sub(pattern, replacement, code)
        
        # Also handle cases where URL doesn't have trailing path
        # Matches: page.goto('http://localhost:8080') -> page.goto('/')
        pattern_no_path = rf"(page\.goto\s*\(\s*)(['\"])({escaped_base_url})(\2)"
        replacement_no_path = r"\1\2/\4"
        code = regex_re.sub(pattern_no_path, replacement_no_path, code)
        
        log.info(f"Healer: Replaced hardcoded base URL '{base_url}' with relative paths")
    
    # STEP 2: Fix unescaped dollar signs
    unescaped_dollar_pattern = re.compile(r"(/(?:[^/\\]|\\.)*?)(?<!\\)\$(\d)")

    def _fix_dollars(text: str) -> str:
        return unescaped_dollar_pattern.sub(r"\1\\$\2", text)

    code = _fix_dollars(code)

    new_regexp_pattern = re.compile(
        r'new\s+RegExp\s*\(\s*(\w+)\s*,\s*[\'"]i[\'"]\s*\)'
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
        if "_escapeRegex" in text and "function _escapeRegex" not in text:
            import_end = 0
            for m in re.finditer(r"^import .+$", text, re.MULTILINE):
                import_end = m.end()
            if import_end > 0:
                text = text[:import_end] + "\n\n" + _ESCAPE_HELPER + text[import_end:]
            else:
                text = _ESCAPE_HELPER + text
        return text

    code = _fix_new_regexp(code)

    if "import { test, expect }" not in code and "import { test" not in code and "import {" not in code and "import(" not in code:
        code = "import { test, expect } from '@playwright/test';\n\n" + code

    # STEP 4: Add .first() to ambiguous selectors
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

    # Track if we've seen the first import to filter out pre-import text
    seen_import = False
    
    for line in lines:
        # Filter out obvious non-code lines before the first import
        if not seen_import:
            if line.strip().startswith("import ") or line.strip().startswith("//") or line.strip().startswith("/*") or line.strip().startswith("*"):
                seen_import = True
            elif line.strip() and not line.strip().startswith("import "):
                # Skip lines that are clearly plain text (no code-like syntax)
                if not any(char in line for char in ["(", ")", "{", "}", "[", "]", "=", ";", ":"]):
                    # This looks like plain text, skip it
                    continue
        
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
        healer_deadline = time.monotonic() + _HEALER_WALL_BUDGET_SEC

        for test_idx, test_info in enumerate(failed_tests):
            if time.monotonic() >= healer_deadline:
                log.warning(
                    "Healer wall budget (%.0fs) exceeded — marking %d remaining tests as permanent",
                    _HEALER_WALL_BUDGET_SEC,
                    len(failed_tests) - test_idx,
                )
                healed_names = {h.get("name") for h in healed_tests}
                perm_names = {p.get("name") for p in permanent_failures}
                for ft in failed_tests[test_idx:]:
                    nm = ft.get("name")
                    if not nm or nm in healed_names or nm in perm_names:
                        continue
                    q = dict(ft)
                    q["total_attempts"] = retry_tracker.get(nm, 0)
                    permanent_failures.append(q)
                    perm_names.add(nm)
                break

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
            previous_attempts_context = []
            mcp_context = None

            project_source_files = _read_project_source_files(output_dir)
            po_files = {k: v for k, v in project_source_files.items() if k.startswith("page-objects/")}
            error_source = _identify_error_source_file(
                test_info.get("error", ""), output_dir
            )
            if error_source:
                log.info(f"Error for '{test_name}' originates in: {error_source}")
            else:
                log.info(f"Error source file not detected from stack trace, using spec-only healing")

            try:
                mcp_context = get_mcp_session()
                mcp = await mcp_context.__aenter__()
            except Exception as e:
                log.warning(f"Could not start MCP session for '{test_name}': {e}")
                mcp = None
                mcp_context = None

            try:
                while current_attempts < MAX_RETRIES and not healed:
                    # Check budget before each attempt, not just between tests
                    if time.monotonic() >= healer_deadline:
                        log.warning(
                            "Healer wall budget exceeded mid-test '%s' — stopping attempts",
                            test_name,
                        )
                        break
                    current_attempts += 1
                    retry_tracker[test_name] = current_attempts
                    log.info(
                        f"Healing attempt {current_attempts}/{MAX_RETRIES} for '{test_name}'"
                    )

                    with open(spec_file, "r", encoding="utf-8") as f:
                        full_file_code = f.read()

                    test_block, block_start, block_end = _extract_test_block(full_file_code, test_name)
                    if test_block is None:
                        log.warning(f"Could not extract test block for '{test_name}', sending full file")
                        test_block = full_file_code
                        block_start = 0
                        block_end = len(full_file_code)
                        send_full_file = True
                    else:
                        send_full_file = False

                    error_msg = test_info.get("error", "Unknown error")
                    fixed_code: Optional[str] = None
                    if mcp is not None:
                        try:
                            fixed_code = await asyncio.wait_for(
                                _tool_calling_heal(
                                    llm=llm,
                                    application_url=application_url,
                                    mcp=mcp,
                                    test_name=test_name,
                                    error_msg=error_msg,
                                    test_block=test_block,
                                    full_file_code=full_file_code,
                                    send_full_file=send_full_file,
                                    previous_attempts_context=previous_attempts_context,
                                    evaluator_mcp_notes=state.get("evaluator_mcp_notes"),
                                    page_objects_context=po_files if po_files else None,
                                ),
                                timeout=_HEAL_TOOL_TIMEOUT,
                            )
                        except asyncio.TimeoutError:
                            log.warning(f"_tool_calling_heal timed out for '{test_name}' attempt {current_attempts}")
                        except Exception as e:
                            log.warning(f"MCP tool-calling heal failed: {e}")

                    heal_snapshot = load_snapshot_from_output(output_dir)
                    prompt = _build_heal_prompt(
                        test_block,
                        error_msg,
                        test_name,
                        heal_snapshot,
                        full_file_context=full_file_code if not send_full_file else None,
                        page_objects_context=po_files if po_files else None,
                    )

                    if previous_attempts_context:
                        prompt += "\n\nPREVIOUS FAILED HEALING ATTEMPTS (DO NOT repeat the same approach):\n"
                        for prev in previous_attempts_context:
                            prompt += f"\n--- Attempt {prev['attempt']} ---\nError after fix: {prev['error'][:500]}\n"
                        prompt += "\nYou MUST try a FUNDAMENTALLY DIFFERENT approach than the above."

                    try:
                        if fixed_code is None:
                            response = await asyncio.wait_for(
                                llm.ainvoke(prompt),
                                timeout=_HEAL_LLM_TIMEOUT,
                            )

                            # Log to Langfuse
                            log_llm_call(
                                "healer",
                                prompt,
                                response,
                                metadata={"agent": "healer", "test_name": test_name, "attempt": current_attempts}
                            )

                            fixed_code = response.content if hasattr(response, "content") else str(response)
                    except asyncio.TimeoutError:
                        log.warning(
                            "Healer LLM invoke timed out after %.0fs for '%s' attempt %s",
                            _HEAL_LLM_TIMEOUT,
                            test_name,
                            current_attempts,
                        )
                        previous_attempts_context.append(
                            {
                                "attempt": current_attempts,
                                "error": "LLM call timed out; use a smaller, more targeted change.",
                            }
                        )
                        continue
                    except Exception as e:
                        log.error(f"LLM healing call failed: {e}")
                        continue

                    fixed_code = _strip_markdown_fences(str(fixed_code))

                    # VALIDATION: Check for invalid [ref=...] locators BEFORE processing
                    invalid_ref_pattern = re.compile(r"\[ref=['\"]?e\d+['\"]?\]")
                    if invalid_ref_pattern.search(fixed_code):
                        matches = invalid_ref_pattern.findall(fixed_code)
                        log.error(f"⚠️ INVALID LOCATORS DETECTED in healed code: {matches}")
                        log.error("These [ref=...] locators DO NOT exist in the real DOM!")
                        log.error("Rejecting this healing attempt - LLM must use semantic locators")
                        previous_attempts_context.append({
                            "attempt": current_attempts,
                            "error": f"Healed code contained invalid MCP ref locators: {matches}. You MUST use semantic locators like getByRole(), getByText(), or CSS selectors based on real DOM attributes.",
                        })
                        continue

                    base_url = state.get("base_url", "")
                    page_object_only_fix = False  # Track if we only fixed a page object (no spec change)

                    # Check for multi-file response FIRST (before test function validation)
                    # This handles cases where the fix is in a page object file
                    healed_file_map = _parse_healed_multi_file_response(str(fixed_code))

                    if healed_file_map:
                        # Multi-file response - process separately
                        log.info(f"LLM returned multi-file heal response covering: {list(healed_file_map.keys())}")
                        page_object_fixed = False

                        for rel_path, file_content in healed_file_map.items():
                            target_path = os.path.join(output_dir, rel_path.replace("/", os.sep))

                            if rel_path.startswith("page-objects/"):
                                # Page object file fix
                                if not os.path.exists(target_path):
                                    log.info(f"Skipping new page object file from healer: {rel_path}")
                                    continue
                                file_content = _strip_markdown_fences(file_content)
                                file_content = _postprocess_generated_code(file_content, base_url)
                                file_content = postprocess_generated_file(
                                    rel_path, file_content, heal_snapshot
                                )
                                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                                with open(target_path, "w", encoding="utf-8") as wf:
                                    wf.write(file_content)
                                log.info(f"Healer wrote fixed page object: {target_path}")
                                page_object_fixed = True

                            elif rel_path.startswith("tests/") and rel_path.endswith(".spec.ts"):
                                if target_path != spec_file and os.path.normpath(target_path) != os.path.normpath(spec_file):
                                    log.info(f"Redirecting LLM spec '{rel_path}' → original spec file")
                                    target_path = spec_file
                                healed_fn = _strip_markdown_fences(file_content)
                                sanitized_fn = None
                                test_name_escaped = re.escape(test_name)
                                named_match = re.search(
                                    r"\btest\s*\(\s*['\"]" + test_name_escaped,
                                    healed_fn
                                )
                                if named_match:
                                    named_block = _extract_first_test_function(
                                        healed_fn[named_match.start():]
                                    )
                                    if named_block:
                                        sanitized_fn = named_block
                                if not sanitized_fn:
                                    sanitized_fn = _extract_first_test_function(healed_fn)
                                if sanitized_fn and not send_full_file:
                                    file_content = _replace_test_block(
                                        full_file_code, block_start, block_end,
                                        "  " + sanitized_fn.strip()
                                    )
                                    log.info(f"Spec file splice: replaced test block for '{test_name}'")
                                elif sanitized_fn and send_full_file:
                                    file_content = sanitized_fn
                                else:
                                    file_content = healed_fn

                                file_content = _deduplicate_tests(
                                    _postprocess_generated_code(file_content, base_url)
                                )
                                file_content = postprocess_generated_file(
                                    rel_path, file_content, heal_snapshot
                                )
                                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                                with open(target_path, "w", encoding="utf-8") as wf:
                                    wf.write(file_content)
                                log.info(f"Healer wrote fixed spec file: {target_path}")
                            else:
                                if not os.path.exists(target_path):
                                    log.info(f"Skipping new file from healer: {rel_path}")
                                    continue
                                file_content = _postprocess_generated_code(file_content, base_url)
                                file_content = postprocess_generated_file(
                                    rel_path, file_content, heal_snapshot
                                )
                                os.makedirs(os.path.dirname(target_path), exist_ok=True)
                                with open(target_path, "w", encoding="utf-8") as wf:
                                    wf.write(file_content)
                                log.info(f"Healer wrote fixed file: {target_path}")

                        with open(spec_file, "r", encoding="utf-8") as rf:
                            final_code = rf.read()

                        # If we fixed a page object but no spec change was provided, that's OK
                        if page_object_fixed:
                            log.info(f"Page object fix applied for '{test_name}'")
                    else:
                        # Single-file response - validate test function
                        sanitized_test_fn = _extract_first_test_function(fixed_code)
                        if not sanitized_test_fn:
                            # Check if response contains a class definition (page object fix)
                            if re.search(r"export\s+class\s+\w+", fixed_code) or re.search(r"class\s+\w+Page", fixed_code):
                                log.info(f"Healer returned a page object class for '{test_name}' - checking if it matches error source")
                                if error_source and error_source.startswith("page-objects/"):
                                    target_path = os.path.join(output_dir, error_source.replace("/", os.sep))
                                    if os.path.exists(target_path):
                                        file_content = _postprocess_generated_code(fixed_code, base_url)
                                        file_content = postprocess_generated_file(
                                            error_source, file_content, heal_snapshot
                                        )
                                        with open(target_path, "w", encoding="utf-8") as wf:
                                            wf.write(file_content)
                                        log.info(f"Healer wrote fixed page object (inferred): {target_path}")
                                        # Read spec file as final_code for validation
                                        with open(spec_file, "r", encoding="utf-8") as rf:
                                            final_code = rf.read()
                                        page_object_only_fix = True  # Don't rewrite spec file
                                    else:
                                        log.warning(f"Page object file not found: {target_path}")
                                        previous_attempts_context.append({
                                            "attempt": current_attempts,
                                            "error": f"Model returned page object code but target file not found: {error_source}",
                                        })
                                        continue
                                else:
                                    log.warning(
                                        f"Healer produced page object code but error source unknown for '{test_name}' on attempt {current_attempts}"
                                    )
                                    previous_attempts_context.append({
                                        "attempt": current_attempts,
                                        "error": "Model output was a page object class but error source file is unknown",
                                    })
                                    continue
                            else:
                                log.warning(
                                    f"Healer produced non-test output for '{test_name}' on attempt {current_attempts}"
                                )
                                previous_attempts_context.append({
                                    "attempt": current_attempts,
                                    "error": (
                                        "Model output was not a valid test(...) function. "
                                        "You MUST return a test() block. "
                                        "Do NOT return explanations, imports-only, or page object classes without HEAL_FILE markers. "
                                        "If you need to fix a page object, use HEAL_FILE markers for BOTH the page object AND the spec file."
                                    ),
                                })
                                continue
                        else:
                            if send_full_file:
                                final_code = sanitized_test_fn
                            else:
                                final_code = _replace_test_block(
                                    full_file_code,
                                    block_start,
                                    block_end,
                                    "  " + sanitized_test_fn.strip(),
                                )

                            final_code = _postprocess_generated_code(final_code, base_url)
                            final_code = postprocess_generated_file(
                                os.path.relpath(spec_file, output_dir),
                                final_code,
                                heal_snapshot,
                            )
                            log.info("Applied post-processing to healed code (added .first() and fixed URLs)")
                            final_code = _deduplicate_tests(final_code)

                    # Write final_code to spec file (if not already written by multi-file handling or page object-only fix)
                    if not healed_file_map and not page_object_only_fix:
                        original_test_count = full_file_code.count("test(")
                        final_test_count = final_code.count("test(")
                        if final_test_count != original_test_count:
                            log.info(
                                f"Test count changed from {original_test_count} to {final_test_count} "
                                f"after deduplication (keeping latest healed versions)"
                            )

                        with open(spec_file, "w", encoding="utf-8") as wf:
                            wf.write(final_code)

                    final_test_count = final_code.count("test(")
                    log.info(f"Written healed code to {spec_file} ({final_test_count} tests preserved)")

                    healed_scripts_dir = os.path.join(output_dir, "scripts")
                    os.makedirs(healed_scripts_dir, exist_ok=True)
                    healed_backup = os.path.join(
                        healed_scripts_dir,
                        f"{os.path.basename(spec_file)}.healed_attempt_{current_attempts}",
                    )
                    with open(healed_backup, "w", encoding="utf-8") as f:
                        f.write(final_code)

                    test_file_relative = os.path.relpath(spec_file, output_dir)
                    rerun_result = await run_single_test(
                        output_dir, test_file_relative, test_name=test_name, headed=False
                    )

                    if rerun_result["success"]:
                        log.info(f"Test '{test_name}' healed on attempt {current_attempts}")
                        test_info["healed_on_attempt"] = current_attempts
                        test_info["status"] = "healed"
                        healed_tests.append(test_info)

                        exec_results = list(state.get("execution_results", []))
                        for index, t in enumerate(exec_results):
                            # Match only by test name, NOT by file (all tests may share the same spec file)
                            if t.get("name") == test_name:
                                new_t = dict(t)
                                new_t["status"] = "passed"
                                new_t["error"] = ""
                                exec_results[index] = new_t
                                break  # Only update the specific healed test
                        state["execution_results"] = exec_results
                        healed = True
                    else:
                        log.info(f"Test '{test_name}' still failing after attempt {current_attempts}")
                        output_str = rerun_result.get("stdout", "")
                        stderr_str = rerun_result.get("stderr", "")
                        new_err = None
                        try:
                            json_start = output_str.find("{")
                            if json_start != -1:
                                parsed = json.loads(output_str[json_start:])

                                def find_error(suites):
                                    for suite in suites:
                                        for spec in suite.get("specs", []):
                                            for t in spec.get("tests", []):
                                                for res in t.get("results", []):
                                                    if res.get("status") in ("failed", "timedOut", "unexpected"):
                                                        err = res.get("error", {})
                                                        if isinstance(err, dict):
                                                            msg = err.get("message", "")
                                                            stack = err.get("stack", "")
                                                            combined = msg
                                                            if stack and stack != msg:
                                                                combined = f"{msg}\n\nStack trace:\n{stack}"
                                                            return combined or str(err)
                                                        return str(err)
                                        if "suites" in suite:
                                            found = find_error(suite["suites"])
                                            if found:
                                                return found
                                    return None

                                new_err = find_error(parsed.get("suites", []))

                                if not new_err:
                                    top_errors = parsed.get("errors", [])
                                    if top_errors:
                                        parts = []
                                        for te in top_errors:
                                            if isinstance(te, dict):
                                                msg = te.get("message", "")
                                                stack = te.get("stack", "")
                                                if stack and stack != msg:
                                                    parts.append(f"{msg}\n\nStack trace:\n{stack}")
                                                else:
                                                    parts.append(msg or str(te))
                                            else:
                                                parts.append(str(te))
                                        new_err = "\n".join(parts)

                                if new_err:
                                    log.info(f"Playwright error for '{test_name}':\n{new_err[:1500]}")
                                    test_info["error"] = new_err
                                    
                                    # Re-detect error source from the updated stack trace
                                    updated_error_source = _identify_error_source_file(new_err, output_dir)
                                    if updated_error_source and updated_error_source != error_source:
                                        log.info(f"Updated error source detected: {updated_error_source}")
                                        error_source = updated_error_source
                            elif stderr_str:
                                new_err = stderr_str[:2000]
                                log.info(f"Playwright stderr for '{test_name}':\n{new_err[:1500]}")
                                test_info["error"] = new_err
                        except Exception as e:
                            log.warning(f"Could not parse updated error for {test_name}: {e}")

                        previous_attempts_context.append({
                            "attempt": current_attempts,
                            "error": new_err or test_info.get("error", "Unknown error"),
                        })


            finally:
                if mcp_context is not None:
                    try:
                        await mcp_context.__aexit__(None, None, None)
                    except Exception as e:
                        log.warning(f"Error closing MCP session for '{test_name}': {e}")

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
            "execution_results": state.get("execution_results", []),
            "status": f"healed_{len(healed_tests)}_failed_{len(permanent_failures)}",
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
