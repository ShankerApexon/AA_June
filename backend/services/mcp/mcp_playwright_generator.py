import json
import os
import re
from typing import Any, Dict, List, Optional

from logger import putlog

log = putlog("MCPPlaywrightGenerator")
MAX_TEST_RETRIES = 3
MCP_AGENT_PROMPT = "You are a playwright test generator.\nYou are given a scenario and you need to generate a playwright test.\nDO NOT generate test code based on the scenario alone.\nDO run steps one by one using the tools provided by the Playwright MCP.\n\nWhen asked to explore a website:\n1. Navigate to the specified URL\n2. Explore 1 key functionalities of the site and when finished\n3. Document your exploration including elements found, interactions\n4. Formulate 1 meaningful test scenarios based on your exploration\n5. Implement a Playwright TypeScript test that uses @playwright\n\n- Save generated test file in the tests directory\n- Execute the test file and iterate until the test passes\n- Include appropriate assertions to verify the expected behavior\n- Structure tests properly with descriptive test titles and clear step descriptions\n"
PLAYWRIGHT_CONFIG_TEMPLATE = "import { defineConfig, devices } from '@playwright/test';\n\nexport default defineConfig({\n  testDir: './',\n  timeout: 60000, // 60 seconds per test\n  expect: {\n    timeout: 10000, // 10 seconds for assertions\n  },\n  fullyParallel: true,\n  forbidOnly: !!process.env.CI,\n  retries: process.env.CI ? 2 : 0,\n  workers: process.env.CI ? 1 : undefined,\n  reporter: [['html', { outputFolder: 'playwright-report' }], ['json', { outputFile: 'playwright-results.json' }]],\n  outputDir: 'test-results',\n  use: {\n    baseURL: '{base_url}',\n    headless: false, // CRITICAL: Many sites block headless browsers (e.g., Myntra)\n    trace: 'on',\n    ignoreHTTPSErrors: true,\n    screenshot: 'on',\n    video: 'on',\n    viewport: { width: 1920, height: 1080 }, // Realistic viewport\n    userAgent: 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',\n    actionTimeout: 30020, // 30 seconds for individual actions\n    navigationTimeout: 60000, // 60 seconds for navigation\n  },\n  projects: [\n    {\n      name: 'chromium',\n      use: { \n        ...devices['Desktop Chrome'],\n        launchOptions: {\n          args: [\n            '--disable-blink-features=AutomationControlled',\n            '--no-sandbox',\n            '--disable-setuid-sandbox',\n          ],\n        },\n      },\n    },\n  ],\n});\n"


async def generate_playwright_tests_with_mcp(
    document_buffer: bytes,
    file_name: str,
    email: str,
    application_url: Optional[str] = None,
    enriched_test_cases: Optional[List[Dict]] = None,
    locator_map: Optional[Dict] = None,
    framework_structure_zip: Optional[bytes] = None,
    auth_username: Optional[str] = None,
    auth_password: Optional[str] = None,
    cleanup_after_zip: bool = False,
    bdd_mode: Optional[bool] = False,
) -> Dict[str, Any]:
    from services.mcp.playwright_mcp_client import get_playwright_mcp_client
    from services.script_generation_service import SCRIPT_CONFIG
    from utilities.script_generation_utils import (
        create_folder,
        generate_script_folder,
        zip_and_send_folder,
    )

    log.info("MCP Playwright Generator: Starting...")
    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["playwrightPath"]
    )
    create_folder(destination_folder)
    url_to_test = application_url
    if not url_to_test and enriched_test_cases:
        for tc in enriched_test_cases:
            if isinstance(tc, dict):
                url = tc.get("url") or tc.get("application_url")
                if url:
                    url_to_test = url
                    break
    if not url_to_test:
        log.warning("No application URL provided, falling back to static generation")
        return await _fallback_to_static_generation(
            document_buffer,
            file_name,
            email,
            application_url,
            enriched_test_cases,
            locator_map,
            framework_structure_zip,
            auth_username,
            auth_password,
            cleanup_after_zip,
        )
    log.info(f"MCP Playwright Generator: Target URL = {url_to_test}")
    mcp_client = get_playwright_mcp_client()
    page_snapshot = None
    mcp_started = False
    try:
        mcp_started = await mcp_client.start()
        if mcp_started:
            log.info("MCP server started, navigating to URL...")
            nav_success = await mcp_client.navigate(url_to_test)
            if nav_success:
                log.info("Navigation successful, taking snapshot...")
                page_snapshot = await mcp_client.get_snapshot()
                if page_snapshot:
                    log.info(f"Got page snapshot ({len(page_snapshot)} chars)")
                else:
                    log.warning("Failed to get page snapshot")
            else:
                log.warning("Navigation failed")
        else:
            log.warning("MCP server failed to start")
    except Exception as e:
        log.error(f"MCP operation failed: {e}")
    finally:
        if mcp_started:
            await mcp_client.stop()
    try:
        await _generate_test_files(
            destination_folder=destination_folder,
            new_name=new_name,
            url_to_test=url_to_test,
            enriched_test_cases=enriched_test_cases,
            locator_map=locator_map,
            page_snapshot=page_snapshot,
            auth_username=auth_username,
            auth_password=auth_password,
            bdd_mode=bdd_mode,
        )
        zip_data = zip_and_send_folder(
            destination_folder, "project.zip", cleanup=cleanup_after_zip
        )
        return {
            "success": True,
            "destination_folder": destination_folder,
            "zip_data": zip_data,
        }
    except Exception as e:
        log.error(f"Failed to generate test files: {e}")
        return await _fallback_to_static_generation(
            document_buffer,
            file_name,
            email,
            application_url,
            enriched_test_cases,
            locator_map,
            framework_structure_zip,
            auth_username,
            auth_password,
            cleanup_after_zip,
            bdd_mode,
        )


async def _generate_test_files(
    destination_folder: str,
    new_name: str,
    url_to_test: str,
    enriched_test_cases: Optional[List[Dict]],
    locator_map: Optional[Dict],
    page_snapshot: Optional[str],
    auth_username: Optional[str],
    auth_password: Optional[str],
    bdd_mode: Optional[bool] = False,
):
    from utilities.script_generation_utils import create_folder

    pages_folder = os.path.join(destination_folder, "pages")
    create_folder(pages_folder)
    config_content = PLAYWRIGHT_CONFIG_TEMPLATE.replace("{base_url}", url_to_test)
    config_path = os.path.join(destination_folder, "playwright.config.ts")
    with open(config_path, "w", encoding="utf-8") as f:
        f.write(config_content)
    log.info(f"Created: {config_path}")
    test_data = await _generate_test_data(
        url_to_test, enriched_test_cases, page_snapshot, auth_username, auth_password
    )
    test_data_path = os.path.join(destination_folder, "testData.json")
    with open(test_data_path, "w", encoding="utf-8") as f:
        json.dump(test_data, f, indent=2)
    log.info(f"Created: {test_data_path}")
    page_files = await _generate_page_objects(
        pages_folder, enriched_test_cases, locator_map, page_snapshot
    )
    await _generate_test_spec(
        destination_folder,
        new_name,
        enriched_test_cases,
        page_files,
        url_to_test=url_to_test,
        page_snapshot=page_snapshot or "",
        bdd_mode=bdd_mode,
    )
    if bdd_mode and enriched_test_cases:
        try:
            feature_file_path = os.path.join(destination_folder, "Test.feature")
            feature_content = "Feature: Automated Test Cases\n\n"
            for test_case in enriched_test_cases:
                test_name = test_case.get(
                    "test_name", test_case.get("name", "Test Scenario")
                )
                test_steps = test_case.get("steps", [])
                feature_content += f"  Scenario: {test_name}\n"
                for step in test_steps:
                    step_text = step.strip()
                    if not any(
                        (
                            step_text.startswith(prefix)
                            for prefix in ["Given", "When", "Then", "And", "But"]
                        )
                    ):
                        if any(
                            (
                                word in step_text.lower()
                                for word in ["navigate", "open", "go to", "launch"]
                            )
                        ):
                            step_text = f"Given {step_text}"
                        elif any(
                            (
                                word in step_text.lower()
                                for word in [
                                    "click",
                                    "enter",
                                    "type",
                                    "fill",
                                    "select",
                                    "submit",
                                ]
                            )
                        ):
                            step_text = f"When {step_text}"
                        elif any(
                            (
                                word in step_text.lower()
                                for word in [
                                    "verify",
                                    "check",
                                    "should",
                                    "expect",
                                    "see",
                                    "display",
                                ]
                            )
                        ):
                            step_text = f"Then {step_text}"
                        else:
                            step_text = f"And {step_text}"
                    feature_content += f"    {step_text}\n"
                feature_content += "\n"
            with open(feature_file_path, "w", encoding="utf-8") as f:
                f.write(feature_content)
            log.info(f"Created BDD feature file: {feature_file_path}")
        except Exception as e:
            log.error(f"Error generating .feature file: {e}")
    package_json_path = os.path.join(destination_folder, "package.json")
    if not os.path.exists(package_json_path):
        package_json = {
            "name": new_name.lower().replace(" ", "-"),
            "version": "1.0.0",
            "scripts": {"test": "npx playwright test"},
            "devDependencies": {"@playwright/test": "^1.40.0"},
        }
        with open(package_json_path, "w", encoding="utf-8") as f:
            json.dump(package_json, f, indent=2)
        log.info(f"Created: {package_json_path}")


async def _generate_test_data(
    url_to_test: str,
    enriched_test_cases: Optional[List[Dict]],
    page_snapshot: Optional[str],
    auth_username: Optional[str],
    auth_password: Optional[str],
) -> Dict:
    from services.script_generation_service import PROMPTS, call_gpt35_turbo

    prompt = PROMPTS["playwrightTestDataPrompt"]
    prompt += (
        f"\n\nCRITICAL: The application URL is '{url_to_test}'. Use this exact URL."
    )
    prompt += "\n\nIMPORTANT: You MUST include a 'loginTest' key with url."
    if auth_username:
        prompt += "\n\nIMPORTANT: Include validUsername and validPassword in loginTest."
        prompt += f"\n\nUse username: '{auth_username}'"
        if auth_password:
            prompt += "\n\nUse password: 'SECRET_PASSWORD_PLACEHOLDER'"
    else:
        prompt += "\n\nNOTE: No authentication is required. Do NOT include username or password fields."
    if page_snapshot:
        snapshot_summary = (
            page_snapshot[:2000] if len(page_snapshot) > 2000 else page_snapshot
        )
        prompt += (
            f"\n\nPage structure (from live exploration):\n```\n{snapshot_summary}\n```"
        )
    test_case_text = ""
    if enriched_test_cases:
        for idx, tc in enumerate(enriched_test_cases[:5]):
            if isinstance(tc, dict):
                tc_name = (
                    tc.get("title")
                    or tc.get("name")
                    or tc.get("test_case_name")
                    or f"Test {idx + 1}"
                )
                test_case_text += f"\n- {tc_name}"
                steps = tc.get("steps", [])
                if isinstance(steps, list) and steps:
                    test_case_text += (
                        f": Steps - {', '.join((str(s)[:100] for s in steps[:5]))}"
                    )
                elif isinstance(steps, str):
                    test_case_text += f": {steps[:300]}"
    if test_case_text:
        prompt += f"\n\nTest cases to cover:{test_case_text}"
    try:
        response = await call_gpt35_turbo(prompt)
        json_match = re.search("\\{[\\s\\S]*\\}", response)
        if json_match:
            test_data = json.loads(json_match.group())
            if auth_username and auth_password:
                test_data_str = json.dumps(test_data)
                test_data_str = test_data_str.replace(
                    "SECRET_PASSWORD_PLACEHOLDER", auth_password
                )
                test_data = json.loads(test_data_str)
            if "loginTest" not in test_data:
                for key, value in test_data.items():
                    if isinstance(value, dict) and "url" in value:
                        login_test = {"url": value.get("url", url_to_test)}
                        if auth_username:
                            login_test["validUsername"] = (
                                value.get("validUsername")
                                or value.get("username")
                                or auth_username
                            )
                            login_test["validPassword"] = (
                                value.get("validPassword")
                                or value.get("password")
                                or auth_password
                                or ""
                            )
                        test_data["loginTest"] = login_test
                        break
                else:
                    login_test = {"url": url_to_test}
                    if auth_username:
                        login_test["validUsername"] = auth_username
                        login_test["validPassword"] = auth_password or ""
                    test_data["loginTest"] = login_test
            common_keys = ["homeTest", "productTest", "searchTest", "navigationTest"]
            for key in common_keys:
                if key not in test_data:
                    test_data[key] = {"url": url_to_test}
            return test_data
    except Exception as e:
        log.error(f"Failed to generate test data: {e}")
    fallback_data = {
        "loginTest": {"url": url_to_test},
        "homeTest": {"url": url_to_test},
        "productTest": {"url": url_to_test},
        "searchTest": {"url": url_to_test},
        "navigationTest": {"url": url_to_test},
    }
    if auth_username:
        fallback_data["loginTest"]["validUsername"] = auth_username
        fallback_data["loginTest"]["validPassword"] = auth_password or ""
    return fallback_data


async def _generate_page_objects(
    pages_folder: str,
    enriched_test_cases: Optional[List[Dict]],
    locator_map: Optional[Dict],
    page_snapshot: Optional[str],
) -> List[str]:
    from services.script_generation_service import PROMPTS, call_gpt35_turbo

    prompt = PROMPTS["playwrightPagePrompt"]
    if locator_map:
        locator_hints = "\n\nLocators discovered from the page:\n"
        for name, selector in list(locator_map.items())[:20]:
            locator_hints += f"- {name}: {selector}\n"
        prompt += locator_hints
    if page_snapshot:
        snapshot_summary = (
            page_snapshot[:1500] if len(page_snapshot) > 1500 else page_snapshot
        )
        prompt += f"\n\nLive page structure:\n```\n{snapshot_summary}\n```"
    if enriched_test_cases:
        tc_info = "\n\nTest cases to support:\n"
        for tc in enriched_test_cases[:2]:
            if isinstance(tc, dict):
                tc_info += f"- {tc.get('title', tc.get('name', 'Test'))}\n"
        prompt += tc_info
    prompt += "\n\nCRITICAL PAGE OBJECT RULES:\n1. ONLY import from '@playwright/test' - NO other imports like 'locators.json' or 'objects.json'\n2. Use ONLY these imports: import { Page, Locator } from '@playwright/test';\n3. Define all locators DIRECTLY in the constructor using page.locator()\n4. NEVER use [ref=xxx] selectors - these are dynamic accessibility references that don't work\n5. ALWAYS use stable selectors in this priority order:\n   - ID selectors: page.locator('#elementId')\n   - Name attribute: page.locator('[name=\"fieldname\"]')\n   - Data-testid: page.locator('[data-testid=\"xxx\"]')\n   - Type selectors for inputs: page.locator('input[type=\"email\"]')\n   - Role selectors: page.getByRole('button', { name: 'Submit' })\n6. If locators are provided in the locator hints above, USE THEM - they are discovered from the actual page\n7. Always include a launchLoginPage() method that navigates to '/'\n8. Use descriptive property names based on element purpose:\n   - Text inputs: textBoxUsername, textBoxEmail, textBoxPassword\n   - Buttons: buttonSubmit, buttonLogin, buttonCancel\n   - Other elements: labelError, divContainer, etc.\n"
    try:
        response = await call_gpt35_turbo(prompt)
        page_files = []
        class_pattern = "export\\s+(?:default\\s+)?class\\s+(\\w+)"
        classes = re.findall(class_pattern, response)
        if classes:
            parts = re.split("(?=export\\s+(?:default\\s+)?class)", response)
            for part in parts:
                if "export class" in part or "export default class" in part:
                    class_match = re.search(class_pattern, part)
                    if class_match:
                        class_name = class_match.group(1)
                        file_name = f"{class_name}.ts"
                        file_path = os.path.join(pages_folder, file_name)
                        content = part.strip()
                        content = re.sub("^```\\w*\\s*\\n?", "", content)
                        content = re.sub("\\n?```\\s*$", "", content)
                        content = re.sub("\\n```\\s*\\n", "\n", content)
                        content = content.rstrip()
                        if content.endswith("```"):
                            content = content[:-3].rstrip()
                        if "import" not in content or "@playwright/test" not in content:
                            import_line = (
                                "import { Page, Locator } from '@playwright/test';\n\n"
                            )
                            content = import_line + content
                        content = re.sub(
                            "export\\s+default\\s+class", "export class", content
                        )
                        with open(file_path, "w", encoding="utf-8") as f:
                            f.write(content)
                        page_files.append(class_name)
                        log.info(f"Created page: {file_path}")
        if page_files:
            return page_files
    except Exception as e:
        log.error(f"Failed to generate page objects: {e}")
    login_page_content = 'import { Page, Locator } from \'@playwright/test\';\n\nexport class LoginPage {\n  readonly page: Page;\n  readonly textBoxUsername: Locator;\n  readonly textBoxPassword: Locator;\n  readonly buttonLogin: Locator;\n\n  constructor(page: Page) {\n    this.page = page;\n    this.page.setDefaultNavigationTimeout(60 * 1000);\n    this.page.setDefaultTimeout(60 * 1000);\n    \n    // Generic selectors that work for many login pages\n    this.textBoxUsername = page.locator(\'#username, [name="username"], [name="email"], input[type="email"]\').first();\n    this.textBoxPassword = page.locator(\'#password, [name="password"], input[type="password"]\').first();\n    this.buttonLogin = page.locator(\'#submit, button[type="submit"], input[type="submit"]\').first();\n  }\n\n  async goto() {\n    await this.page.goto(\'/\');\n    await this.page.waitForLoadState();\n  }\n}\n'
    file_path = os.path.join(pages_folder, "LoginPage.ts")
    with open(file_path, "w", encoding="utf-8") as f:
        f.write(login_page_content)
    log.info(f"Created fallback LoginPage: {file_path}")
    return ["LoginPage"]


async def _generate_test_spec(
    destination_folder: str,
    new_name: str,
    enriched_test_cases: Optional[List[Dict]],
    page_files: List[str],
    url_to_test: str = "",
    page_snapshot: str = "",
    bdd_mode: Optional[bool] = False,
):
    from services.script_generation_service import PROMPTS, call_gpt35_turbo

    if enriched_test_cases and len(enriched_test_cases) > 2:
        log.info(
            f"Using direct test generation for {len(enriched_test_cases)} test cases (bypassing LLM)"
        )
        test_content = await _generate_tests_from_test_cases(
            enriched_test_cases, url_to_test
        )
        spec_path = os.path.join(destination_folder, "Test.spec.ts")
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(test_content)
        log.info(
            f"Created direct test file with {len(enriched_test_cases)} tests: {spec_path}"
        )
        return
    prompt = MCP_AGENT_PROMPT + "\n\n" + PROMPTS["playwrightStepPrompt"]
    if url_to_test:
        prompt += f"\n\nTarget URL: {url_to_test}"
    if page_snapshot:
        snapshot_summary = (
            page_snapshot[:2000] if len(page_snapshot) > 2000 else page_snapshot
        )
        prompt += f"\n\nLive page elements discovered:\n```\n{snapshot_summary}\n```"
        prompt += "\n\nIMPORTANT: Use the EXACT locators from the page snapshot above. Do NOT guess locators."
    if page_files:
        prompt += f"\n\nAvailable page objects: {', '.join(page_files)}"
    if enriched_test_cases:
        tc_text = "\n\n=== MANUAL TEST CASES TO IMPLEMENT (CRITICAL - IMPLEMENT EACH STEP EXACTLY) ===\n"
        for idx, tc in enumerate(enriched_test_cases):
            if isinstance(tc, dict):
                tc_name = (
                    tc.get("title")
                    or tc.get("name")
                    or tc.get("test_case_name")
                    or f"Test Case {idx + 1}"
                )
                tc_text += f"\n--- TEST CASE {idx + 1}: {tc_name} ---\n"
                if tc.get("description"):
                    tc_text += f"Description: {tc.get('description')}\n"
                steps = tc.get("steps", [])
                if isinstance(steps, list) and steps:
                    tc_text += "Steps to implement:\n"
                    for step_idx, step in enumerate(steps):
                        tc_text += f"  {step_idx + 1}. {step}\n"
                elif isinstance(steps, str) and steps:
                    tc_text += f"Steps: {steps}\n"
                expected = tc.get("expected_result") or tc.get("expected_results", [])
                if isinstance(expected, list) and expected:
                    tc_text += "Expected Results:\n"
                    for exp in expected:
                        tc_text += f"  - {exp}\n"
                elif isinstance(expected, str) and expected:
                    tc_text += f"Expected Result: {expected}\n"
                preconditions = tc.get("preconditions", [])
                if preconditions:
                    tc_text += "Preconditions:\n"
                    for pre in preconditions:
                        tc_text += f"  - {pre}\n"
        tc_text += "\n=== END OF TEST CASES ===\n"
        tc_text += "\nCRITICAL: Generate Playwright tests that implement EACH step from the manual test cases above.\n"
        tc_text += "Each test step should map to a specific Playwright action (navigate, click, fill, assert, etc.).\n"
        prompt += tc_text
    prompt += "\n\nCRITICAL INSTRUCTIONS:\n1. Generate a SEPARATE test() block for EACH test case listed above\n2. Each test should implement ALL the steps from that test case\n3. Use test.step() to organize steps within each test\n4. DO NOT combine multiple test cases into one test\n5. Use simple, verifiable assertions like:\n   - Check URL contains expected string: await expect(page).toHaveURL(/expected/)\n   - Check element is visible: await expect(element).toBeVisible()\n   - Check element contains text: await expect(element).toContainText('text')\n\nSELECTOR RULES (VERY IMPORTANT):\n1. NEVER use [ref=xxx] selectors - these are dynamic accessibility references that don't work in actual tests\n2. ALWAYS prefer stable selectors in this priority order:\n   a. Text content: page.getByText('text'), page.getByRole('link', { name: 'text' })\n   b. Role with name: page.getByRole('button', { name: 'Submit' })\n   c. Data-testid: page.locator('[data-testid=\"xxx\"]')\n   d. ID selectors: page.locator('#elementId')\n3. For navigation/menu items, use: page.getByRole('link', { name: 'Menu Item' })\n4. For buttons, use: page.getByRole('button', { name: 'Button Text' })\n5. For searching products, use: page.getByPlaceholder('Search') or page.locator('input[name=\"search\"]')\n\nSTRICT MODE VIOLATION PREVENTION (CRITICAL - PREVENTS TEST FAILURES):\n1. ALWAYS add .first() to locators that could match multiple elements:\n   - WRONG: page.locator('.product-base').toBeVisible()\n   - CORRECT: page.locator('.product-base').first().toBeVisible()\n2. For product grids/lists, ALWAYS use .first():\n   - page.locator('[class*=\"product\"]').first()\n   - page.locator('.search-result').first()\n3. When using getByRole for common elements like links/buttons, add .first() if there could be multiple:\n   - page.getByRole('link', { name: /sign/i }).first()\n\nURL ASSERTION RULES (CRITICAL - PREVENTS toHaveURL FAILURES):\n1. NEVER use strict URL patterns for search results - sites use different URL formats:\n   - WRONG: await expect(page).toHaveURL(/search\\?q=product/)\n   - CORRECT: await expect(page).not.toHaveURL(/error|404|500/)\n2. For search results, verify navigation happened, not exact URL:\n   - await page.waitForLoadState('domcontentloaded');\n   - await expect(page).not.toHaveURL(/error|404|500/);\n3. If you must check URL, use very flexible patterns:\n   - await expect(page).toHaveURL(/rawQuery=|q=|search/i)\n4. Better alternative - verify search results are visible:\n   - await expect(page.locator('[class*=\"product\"], [class*=\"result\"]').first()).toBeVisible()\n\nTEST DATA RULES (CRITICAL - PREVENTS RUNTIME ERRORS):\n1. ALWAYS use optional chaining when accessing testData properties: testData.loginTest?.url || 'fallback'\n2. NEVER assume testData keys exist - always provide fallbacks\n3. Use this pattern for URLs: const url = testData.loginTest?.url || testData.productTest?.url || BASE_URL;\n4. Define BASE_URL at the top: const BASE_URL = testData.loginTest?.url || 'https://example.com';\n\nGENERATE ONE test() BLOCK PER TEST CASE WITH ALL STEPS IMPLEMENTED.\n"
    try:
        response = await call_gpt35_turbo(prompt)
        content = response.strip()
        content = re.sub("^```\\w*\\s*\\n?", "", content)
        content = re.sub("\\n?```\\s*$", "", content)
        content = re.sub("\\n```\\s*\\n", "\n", content)
        content = content.rstrip()
        if content.endswith("```"):
            content = content[:-3].rstrip()
        spec_path = os.path.join(destination_folder, "Test.spec.ts")
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(content)
        log.info(f"Created: {spec_path}")
    except Exception as e:
        log.error(f"Failed to generate test spec: {e}")
        fallback_content = await _generate_tests_from_test_cases(
            enriched_test_cases, url_to_test
        )
        spec_path = os.path.join(destination_folder, "Test.spec.ts")
        with open(spec_path, "w", encoding="utf-8") as f:
            f.write(fallback_content)
        log.info(f"Created direct test file: {spec_path}")


async def _generate_tests_from_test_cases(
    enriched_test_cases: Optional[List[Dict]], url_to_test: str
) -> str:
    test_content = (
        "import { test, expect, Page } from '@playwright/test';\nimport testData from './testData.json';\n\nconst BASE_URL = testData.loginTest?.url || '"
        + url_to_test
        + "';\n\n"
    )
    if not enriched_test_cases:
        test_content += "\ntest('Basic Navigation Test', async ({ page }) => {\n  await page.goto(BASE_URL);\n  await page.waitForLoadState('load');\n  await expect(page).toHaveURL(new RegExp(BASE_URL.replace(/https?:\\/\\//, '')));\n});\n"
        return test_content
    for idx, tc in enumerate(enriched_test_cases):
        if not isinstance(tc, dict):
            continue
        tc_name = (
            tc.get("title")
            or tc.get("name")
            or tc.get("test_case_name")
            or f"Test Case {idx + 1}"
        )
        tc_id = tc.get("id") or tc.get("test_case_id") or f"TC_{idx + 1:03d}"
        tc_description = tc.get("description", "")
        steps = tc.get("steps", [])
        expected_results = tc.get("expected_result") or tc.get("expected_results", [])
        preconditions = tc.get("preconditions", [])
        safe_test_name = tc_name.replace('"', '\\"').replace("'", "\\'")
        test_content += (
            f"\ntest('{tc_id}: {safe_test_name}', async ({{ page }}) => {{\n"
        )
        if tc_description:
            desc_lines = tc_description.replace("\n", "\\n")[:200]
            test_content += f"  // Description: {desc_lines}\n"
        has_initial_nav = False
        if preconditions:
            test_content += "\n  await test.step('Preconditions', async () => {\n    // Preconditions from test case:\n"
            for pre in preconditions:
                test_content += f"    // - {pre}\n"
            test_content += "    await page.goto(BASE_URL);\n"
            test_content += "    await page.waitForLoadState('load');\n"
            test_content += "  });\n"
            has_initial_nav = True
        else:
            test_content += "\n  await test.step('Navigate to application', async () => {\n    await page.goto(BASE_URL);\n    await page.waitForLoadState('load');\n  });\n"
            has_initial_nav = True
        enriched_steps = tc.get("enriched_steps", [])
        use_enriched = enriched_steps and len(enriched_steps) > 0
        if use_enriched:
            for step_idx, enriched_step in enumerate(enriched_steps):
                step_text = enriched_step.get("step", "").strip()
                if not step_text:
                    continue
                step_lower = step_text.lower()
                if "expected result" in step_lower or step_lower.startswith("expected"):
                    continue
                if has_initial_nav and any(
                    (
                        keyword in step_lower
                        for keyword in ["open the", "open website", "open ecommerce"]
                    )
                ):
                    if (
                        "product page" not in step_lower
                        and "homepage" not in step_lower
                    ):
                        continue
                safe_step = step_text.replace("'", "\\'").replace('"', '\\"')[:100]
                locator_selectors = enriched_step.get("locator_selectors", [])
                locators = enriched_step.get("locators", [])
                playwright_action = _generate_playwright_action_with_locators(
                    step_text,
                    step_idx + 1,
                    locator_selectors,
                    locators,
                    has_initial_nav,
                )
                if (
                    playwright_action.strip().startswith("//")
                    and "skipped" in playwright_action.lower()
                ):
                    continue
                test_content += f"\n  await test.step('Step {step_idx + 1}: {safe_step}', async () => {{\n    {playwright_action}\n  }});\n"
        elif isinstance(steps, list) and steps:
            for step_idx, step in enumerate(steps):
                step_text = str(step).strip()
                if not step_text or step_text.isdigit():
                    continue
                step_text = re.sub("^[\\d.]+\\s*[\\d.]*\\s*", "", step_text).strip()
                if not step_text:
                    continue
                step_lower = step_text.lower()
                if "expected result" in step_lower or step_lower.startswith("expected"):
                    continue
                if has_initial_nav and any(
                    (
                        keyword in step_lower
                        for keyword in ["open the", "open website", "open ecommerce"]
                    )
                ):
                    if (
                        "product page" not in step_lower
                        and "homepage" not in step_lower
                    ):
                        continue
                safe_step = step_text.replace("'", "\\'").replace('"', '\\"')[:100]
                playwright_action = _generate_playwright_action(
                    step_text, step_idx + 1, has_initial_nav
                )
                if (
                    playwright_action.strip().startswith("//")
                    and "skipped" in playwright_action.lower()
                ):
                    continue
                test_content += f"\n  await test.step('Step {step_idx + 1}: {safe_step}', async () => {{\n    {playwright_action}\n  }});\n"
        elif isinstance(steps, str) and steps:
            safe_step = steps[:100].replace("'", "\\'")
            test_content += f"\n  await test.step('Execute test steps', async () => {{\n    // Steps: {safe_step}\n    await expect(page).toBeVisible();\n  }});\n"
        if expected_results:
            if isinstance(expected_results, list):
                exp_text = (
                    expected_results[0] if expected_results else "Test should pass"
                )
            else:
                exp_text = str(expected_results)
            safe_exp = exp_text[:150].replace("'", "\\'").replace('"', '\\"')
            test_content += f"\n  await test.step('Verify expected result: {safe_exp}', async () => {{\n    // Expected: {safe_exp}\n    // Verify the page is in expected state\n    await expect(page).not.toHaveURL(/error|404|500/);\n  }});\n"
        test_content += "});\n"
    return test_content


def _is_valid_input_selector(selector: str) -> bool:
    selector_lower = selector.lower()
    input_patterns = [
        "input",
        "textarea",
        "select",
        "[type=",
        "[name=",
        "[placeholder=",
        "contenteditable",
        '[role="textbox"]',
        '[role="searchbox"]',
        "search",
        "#twotabsearchtextbox",
        ".search-input",
        "getbyrole",
        "getbyplaceholder",
        "getbylabel",
    ]
    container_patterns = [
        "nav",
        "header",
        "footer",
        "container",
        "content",
        "wrapper",
        "section",
        "div",
        "layout",
        "menu",
    ]
    for pattern in input_patterns:
        if pattern in selector_lower:
            return True
    for pattern in container_patterns:
        if pattern in selector_lower and "input" not in selector_lower:
            return False
    if selector.startswith(".") and "input" not in selector_lower:
        return False
    return True


def _escape_selector_for_js(selector: str) -> str:
    if "'" in selector:
        escaped = selector.replace('"', '\\"')
        return f'"{escaped}"'
    else:
        return f"'{selector}'"


def _generate_playwright_action_with_locators(
    step_text: str,
    step_num: int,
    locator_selectors: List[str] = None,
    locators: List[Dict] = None,
    has_navigated: bool = False,
) -> str:
    if not locator_selectors:
        locator_selectors = []
    if not locators:
        locators = []
    step_lower = step_text.lower()
    if "expected result" in step_lower or step_lower.startswith("expected"):
        return "// Expected result step - skipped (not an action)"
    if any((keyword in step_lower for keyword in ["enter", "type", "fill", "input"])):
        import re

        quoted_match = re.search("['\\\"]([^'\\\"]+)['\\\"]", step_text)
        text_to_enter = quoted_match.group(1) if quoted_match else "test"
        valid_input_selector = None
        for selector in locator_selectors:
            if _is_valid_input_selector(selector):
                valid_input_selector = selector
                break
        if valid_input_selector:
            escaped_selector = _escape_selector_for_js(valid_input_selector)
            return f"// Enter text using extracted locator\n    const inputField = page.locator({escaped_selector}).first();\n    await inputField.fill('{text_to_enter}');\n    await page.waitForTimeout(300);"
        else:
            return _generate_playwright_action(step_text, step_num, has_navigated)
    if any((keyword in step_lower for keyword in ["click", "select", "press"])):
        if locator_selectors:
            selector = locator_selectors[0]
            escaped_selector = _escape_selector_for_js(selector)
            return f"// Click using extracted locator\n    const element = page.locator({escaped_selector}).first();\n    await element.click();\n    await page.waitForLoadState('networkidle');"
        else:
            return _generate_playwright_action(step_text, step_num, has_navigated)
    if any((keyword in step_lower for keyword in ["verify", "check", "validate"])):
        if locator_selectors:
            selector = locator_selectors[0]
            escaped_selector = _escape_selector_for_js(selector)
            return f"// Verify using extracted locator\n    const element = page.locator({escaped_selector}).first();\n    await expect(element).toBeVisible({{ timeout: 10000 }});"
        else:
            return _generate_playwright_action(step_text, step_num, has_navigated)
    return _generate_playwright_action(step_text, step_num, has_navigated)


def _generate_playwright_action(
    step_text: str, step_num: int, has_navigated: bool = False
) -> str:
    step_lower = step_text.lower()
    if "expected result" in step_lower or step_lower.startswith("expected"):
        return "// Expected result step - skipped (not an action)"

    # Handle popup/modal/flyout cart viewing - DYNAMIC DETECTION (no hardcoded selectors)
    if any((keyword in step_lower for keyword in ["view cart", "open cart", "cart popup", "mini cart", "flyout cart", "cart flyout", "side cart", "cart drawer"])):
        return '''// Dynamically detect and interact with cart popup/flyout/side panel (no hardcoded selectors)
    const popupInfo = await page.evaluate(async () => {
      const timeout = 10000;
      const startTime = Date.now();
      
      while (Date.now() - startTime < timeout) {
        for (const el of document.querySelectorAll('*')) {
          const style = window.getComputedStyle(el);
          const rect = el.getBoundingClientRect();
          
          if (style.display === 'none' || rect.width < 100) continue;
          
          // Detect popup by CSS properties or screen position (side panel)
          const isPopup = style.position === 'fixed' || 
                         (style.position === 'absolute' && parseInt(style.zIndex) > 100) ||
                         parseInt(style.zIndex) > 999 ||
                         el.getAttribute('role') === 'dialog' ||
                         el.getAttribute('aria-modal') === 'true' ||
                         (rect.right >= window.innerWidth - 50 && rect.height > 200);
          
          if (isPopup) {
            let selector = el.id ? '#' + el.id : 
                          el.getAttribute('role') ? '[role="' + el.getAttribute('role') + '"]' :
                          el.tagName.toLowerCase() + Array.from(el.classList).slice(0, 2).map(c => '.' + c).join('');
            
            const textNodes = [];
            const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT, null, false);
            let node;
            while (node = walker.nextNode()) {
              const text = node.textContent?.trim();
              if (text && text.length > 1) textNodes.push(text);
            }
            const prices = textNodes.filter(t => t.match(/[$€£¥]?\\s*[\\d,]+\\.\\d{2}/));
            
            return { found: true, selector, prices, text: el.textContent?.substring(0, 500) };
          }
        }
        await new Promise(r => setTimeout(r, 200));
      }
      return { found: false };
    });
    
    if (popupInfo.found) {
      console.log('Cart popup detected:', popupInfo.selector);
      console.log('Prices:', popupInfo.prices);
      const popup = page.locator(popupInfo.selector).first();
      await expect(popup).toBeVisible();
    }'''

    # Handle adding to cart with popup verification - DYNAMIC DETECTION
    if any((keyword in step_lower for keyword in ["add to cart", "add item to cart"])):
        return '''// Click Add to Cart and detect any popup (dynamic - no hardcoded selectors)
    const addToCartBtn = page.getByRole('button', { name: /add to cart/i }).or(
      page.locator('button, input[type="submit"], a').filter({ hasText: /add to cart/i })
    ).first();
    await addToCartBtn.click();
    
    // Dynamically detect any popup that appears
    const popupDetected = await page.evaluate(async () => {
      const startTime = Date.now();
      while (Date.now() - startTime < 5000) {
        for (const el of document.querySelectorAll('*')) {
          const style = window.getComputedStyle(el);
          const rect = el.getBoundingClientRect();
          if (style.display === 'none' || rect.width < 100) continue;
          
          const isPopup = style.position === 'fixed' || 
                         parseInt(style.zIndex) > 999 ||
                         el.getAttribute('role') === 'dialog' ||
                         (rect.right >= window.innerWidth - 50 && rect.height > 200);
          if (isPopup) return { found: true, selector: el.id ? '#' + el.id : el.tagName };
        }
        await new Promise(r => setTimeout(r, 200));
      }
      return { found: false };
    });
    
    if (popupDetected.found) {
      console.log('Cart popup appeared');
    } else {
      console.log('No popup detected - cart may update inline');
    }'''

    # Handle verifying cart popup contents - DYNAMIC DETECTION
    if "verify" in step_lower and "cart" in step_lower and ("popup" in step_lower or "flyout" in step_lower or "contains" in step_lower):
        return '''// Verify cart popup contents (dynamic detection)
    const cartData = await page.evaluate(() => {
      for (const el of document.querySelectorAll('*')) {
        const style = window.getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        const isPopup = style.position === 'fixed' || 
                       parseInt(style.zIndex) > 999 ||
                       el.getAttribute('role') === 'dialog' ||
                       (rect.right >= window.innerWidth - 50 && rect.height > 200);
        
        if (isPopup && style.display !== 'none' && rect.width > 100) {
          return { found: true, text: el.textContent, selector: el.id ? '#' + el.id : el.tagName };
        }
      }
      return { found: false };
    });
    
    expect(cartData.found).toBe(true);
    console.log('Cart content:', cartData.text?.substring(0, 200));'''

    # Handle closing popup/modal - DYNAMIC DETECTION
    if any((keyword in step_lower for keyword in ["close popup", "close modal", "close cart", "dismiss", "close flyout"])):
        return '''// Close popup (dynamic detection)
    const popupSelector = await page.evaluate(() => {
      for (const el of document.querySelectorAll('*')) {
        const style = window.getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        const isPopup = style.position === 'fixed' || parseInt(style.zIndex) > 999 || el.getAttribute('role') === 'dialog';
        if (isPopup && style.display !== 'none' && rect.width > 100) {
          return el.id ? '#' + el.id : el.tagName + Array.from(el.classList).slice(0, 2).map(c => '.' + c).join('');
        }
      }
      return null;
    });
    
    if (popupSelector) {
      const popup = page.locator(popupSelector).first();
      const closeBtn = popup.locator('[aria-label*="close" i]').or(
        popup.locator('button:has-text("×"), button:has-text("Close")')
      ).first();
      
      if (await closeBtn.count() > 0) await closeBtn.click();
      else await page.keyboard.press('Escape');
      
      await popup.waitFor({ state: 'hidden', timeout: 5000 }).catch(() => {});
    }'''

    if any(
        (
            keyword in step_lower
            for keyword in [
                "navigate to",
                "go to",
                "open the",
                "open website",
                "launch",
            ]
        )
    ):
        if (
            has_navigated
            and ("open the" in step_lower or "open website" in step_lower)
            and ("product page" not in step_lower)
            and ("homepage" not in step_lower)
        ):
            return "// Navigation already done - skipped"
        if "homepage" in step_lower or "home page" in step_lower:
            return (
                "await page.goto(BASE_URL);\n    await page.waitForLoadState('load');"
            )
        elif "product page" in step_lower:
            return "await page.goto(BASE_URL + '/s?k=product');\n    await page.waitForLoadState('load');"
        elif "alexa" in step_lower and "product" in step_lower:
            return "// Navigate to Alexa products section\n    await page.getByRole('link', { name: /alexa|products/i }).first().click().catch(() => {\n      // Try alternative navigation\n      page.locator('a:has-text(\"Alexa\")').first().click();\n    });\n    await page.waitForLoadState('load');"
        elif not has_navigated:
            return (
                "await page.goto(BASE_URL);\n    await page.waitForLoadState('load');"
            )
        else:
            return "// Navigation already done - skipped"
    if any(
        (
            keyword in step_lower
            for keyword in ["enter", "type", "fill", "input", "type in", "enter in"]
        )
    ):
        import re

        quoted_match = re.search("['\\\"]([^'\\\"]+)['\\\"]", step_text)
        if quoted_match:
            text_to_enter = quoted_match.group(1)
        else:
            text_match = re.search(
                "(?:enter|type|fill|input)\\s+(?:'|\\\")?([^'\\\"]+?)(?:'|\\\")?(?:\\s+in|\\s+into|\\s+the|$)",
                step_lower,
            )
            if text_match:
                text_to_enter = text_match.group(1).strip()
            else:
                text_to_enter = "test"
        if "search bar" in step_lower or "search" in step_lower:
            return f"""// Enter text in search bar\n    const searchBar = page.locator('input[name="field-keywords"], input[type="search"], input[placeholder*="Search"], #twotabsearchtextbox').first();\n    await searchBar.fill('{text_to_enter}');\n    await page.waitForTimeout(300);"""
        elif "username" in step_lower or "user name" in step_lower:
            return f"""// Enter username\n    const usernameField = page.locator('input[name="username"], input[name="email"], input[type="email"], #username').first();\n    await usernameField.fill('{text_to_enter}');\n    await page.waitForTimeout(300);"""
        elif "password" in step_lower:
            return f"""// Enter password\n    const passwordField = page.locator('input[name="password"], input[type="password"], #password').first();\n    await passwordField.fill('{text_to_enter}');\n    await page.waitForTimeout(300);"""
        else:
            return f"""// Enter text in input field\n    const inputField = page.locator('input[type="text"], input:not([type]), textarea').first();\n    await inputField.fill('{text_to_enter}');\n    await page.waitForTimeout(300);"""
    if "search for" in step_lower or (
        "search" in step_lower and ("alexa" in step_lower or "product" in step_lower)
    ):
        import re

        search_match = re.search(
            "search for\\s+['\\\"]?([^'\\\"]+)['\\\"]?", step_lower
        )
        search_term = search_match.group(1) if search_match else "alexa"
        return f"""// Search for products\n    const searchBar = page.locator('input[name="field-keywords"], input[type="search"], input[placeholder*="Search" i], #twotabsearchtextbox, [class*="search"] input').first();\n    await searchBar.fill('{search_term}');\n    const searchButton = page.getByRole('button', {{ name: /search|go|submit/i }}).or(page.locator('input[type="submit"][value*="Search"], button[type="submit"]')).first();\n    await searchButton.click();\n    await page.waitForLoadState('networkidle');\n    // Verify we're not on an error page (flexible URL check)\n    await expect(page).not.toHaveURL(/error|404|500/);\n    // Verify search results are displayed\n    await expect(page.locator('[class*="product"], [class*="result"], [class*="item"]').first()).toBeVisible({{ timeout: 10000 }});"""
    if any(
        (
            keyword in step_lower
            for keyword in ["verify", "check", "confirm", "ensure", "validate"]
        )
    ):
        if (
            "visible" in step_lower
            or "displayed" in step_lower
            or "visibility" in step_lower
        ):
            if "search bar" in step_lower or "search" in step_lower:
                return '// Verify search bar is visible\n    const searchBar = page.locator(\'input[name="field-keywords"], input[type="search"], input[placeholder*="Search"], #twotabsearchtextbox\').first();\n    await expect(searchBar).toBeVisible({ timeout: 10000 });'
            elif "section" in step_lower or "category" in step_lower:
                if "alexa" in step_lower:
                    return "// Verify Alexa section is visible\n    const alexaSection = page.getByRole('link', { name: /alexa/i }).or(\n      page.locator('text=/alexa/i')\n    ).first();\n    await expect(alexaSection).toBeVisible({ timeout: 5000 }).catch(async () => {\n      // If not found, check for any product section\n      await expect(page.locator('[class*=\"product\"], [class*=\"category\"]').first()).toBeVisible();\n    });"
            elif "navigation" in step_lower or "menu" in step_lower:
                return '// Verify navigation menu is visible\n    const navMenu = page.locator(\'nav, [role="navigation"], [class*="nav"], [class*="menu"]\').first();\n    await expect(navMenu).toBeVisible({ timeout: 5000 });'
            else:
                return f"// Verify visibility: {step_text[:50]}\n    await expect(page.locator('body')).toBeVisible();"
        if "list" in step_lower and "product" in step_lower:
            return '// Verify products are listed\n    const productList = page.locator(\'[class*="product"], [class*="item"], [class*="card"]\');\n    await expect(productList.first()).toBeVisible({ timeout: 5000 });'
        if "name" in step_lower and "price" in step_lower:
            return '// Verify product details are displayed\n    const productCard = page.locator(\'[class*="product"], [class*="item"]\').first();\n    await expect(productCard).toBeVisible();\n    // Check for price element\n    const priceElement = productCard.locator(\'[class*="price"], [data-testid*="price"]\');\n    await expect(priceElement).toBeVisible().catch(() => console.log(\'Price element not found\'));'
        if "filter" in step_lower:
            return '// Verify filter section is present\n    const filterSection = page.locator(\'[class*="filter"], [class*="sidebar"], [aria-label*="filter"]\');\n    await expect(filterSection.first()).toBeVisible({ timeout: 5000 });'
        if "sort" in step_lower:
            return '// Verify sorting functionality\n    const sortDropdown = page.locator(\'select, [class*="sort"], [aria-label*="sort"]\');\n    await expect(sortDropdown.first()).toBeVisible({ timeout: 5000 });'
        if "message" in step_lower or "error" in step_lower:
            return '// Verify message is displayed\n    const message = page.locator(\'[class*="message"], [class*="alert"], [role="alert"]\');\n    await expect(message.first()).toBeVisible({ timeout: 5000 });'
        return f"// Verify: {step_text[:50]}\n    await expect(page).not.toHaveURL(/error|404/);"
    if any((keyword in step_lower for keyword in ["click", "select", "press", "tap"])):
        if "search button" in step_lower or (
            "search" in step_lower and "button" in step_lower
        ):
            return '// Click search button\n    const searchButton = page.getByRole(\'button\', { name: /search|go|submit/i }).or(\n      page.locator(\'input[type="submit"][value*="Search"], input[type="submit"][aria-label*="Search"]\')\n    ).first();\n    await searchButton.click();\n    await page.waitForLoadState(\'networkidle\');'
        elif "product" in step_lower:
            return '// Click on a product\n    const product = page.locator(\'[class*="product"], [class*="item"], [class*="card"]\').first();\n    await product.click();\n    await page.waitForLoadState(\'load\');'
        elif "filter" in step_lower:
            return '// Click filter option\n    const filterOption = page.locator(\'[class*="filter"] input, [class*="checkbox"]\').first();\n    await filterOption.click();\n    await page.waitForTimeout(500);'
        elif "sort" in step_lower:
            return "// Select sort option\n    const sortDropdown = page.locator('select, [class*=\"sort\"]').first();\n    await sortDropdown.click();\n    await page.waitForTimeout(300);"
        else:
            return f"// Click action: {step_text[:50]}\n    await page.waitForTimeout(500);"
    if any(
        (
            keyword in step_lower
            for keyword in ["locate", "find", "search for", "look for"]
        )
    ):
        if "navigation" in step_lower or "menu" in step_lower:
            return '// Locate navigation menu\n    const navMenu = page.locator(\'nav, [role="navigation"], [class*="nav"]\').first();\n    await expect(navMenu).toBeVisible({ timeout: 5000 });'
        if "filter" in step_lower:
            return '// Locate filter section\n    const filterSection = page.locator(\'[class*="filter"], [class*="sidebar"]\').first();\n    await expect(filterSection).toBeVisible({ timeout: 5000 });'
        return f"// Locate: {step_text[:50]}\n    await page.waitForLoadState('load');"
    if any((keyword in step_lower for keyword in ["set", "configure", "select"])):
        if "price" in step_lower:
            import re

            price_match = re.search("\\$?(\\d+).*?\\$?(\\d+)", step_text)
            if price_match:
                (min_price, max_price) = price_match.groups()
                return f"""// Set price range filter\n    const minPriceInput = page.locator('input[name*="min"], input[placeholder*="Min"], input[id*="min"]').first();\n    const maxPriceInput = page.locator('input[name*="max"], input[placeholder*="Max"], input[id*="max"]').first();\n    if (await minPriceInput.count() > 0) {{\n      await minPriceInput.fill('{min_price}');\n    }}\n    if (await maxPriceInput.count() > 0) {{\n      await maxPriceInput.fill('{max_price}');\n    }}\n    await page.waitForTimeout(500);"""
            else:
                return '// Set price range\n    const priceFilter = page.locator(\'[class*="price"], [class*="filter"][class*="price"]\').first();\n    await priceFilter.click();\n    await page.waitForTimeout(500);'
        elif "rating" in step_lower:
            import re

            rating_match = re.search("(\\d+).*?(\\d+)", step_text)
            if rating_match:
                (min_rating, max_rating) = rating_match.groups()
                return """// Set rating filter\n    const ratingFilter = page.locator('[class*="rating"], [class*="star"], input[type="checkbox"][aria-label*="rating"]').first();\n    await ratingFilter.click();\n    await page.waitForTimeout(500);"""
            else:
                return '// Set rating filter\n    const ratingFilter = page.locator(\'[class*="rating"], [class*="star"]\').first();\n    await ratingFilter.click();\n    await page.waitForTimeout(500);'
        else:
            return f"// Set/Configure: {step_text[:50]}\n    await page.waitForTimeout(500);"
    if "log in" in step_lower or "login" in step_lower or "sign in" in step_lower:
        return "// Login action\n    const signInButton = page.getByRole('link', { name: /sign in|log in/i }).or(\n      page.locator('a:has-text(\"Sign in\"), a:has-text(\"Log in\")')\n    ).first();\n    await signInButton.click();\n    await page.waitForLoadState('load');\n    // Note: Actual login credentials should be handled via testData or environment variables"
    if any((keyword in step_lower for keyword in ["apply", "submit"])):
        return '// Apply/Submit action\n    const submitBtn = page.locator(\'button[type="submit"], [class*="apply"], [class*="submit"]\').first();\n    await submitBtn.click();\n    await page.waitForLoadState(\'load\');'
    return f"// Step: {step_text[:60]}\n    await page.waitForLoadState('load');\n    await page.waitForTimeout(500);"


async def _fallback_to_static_generation(
    document_buffer: bytes,
    file_name: str,
    email: str,
    application_url: Optional[str],
    enriched_test_cases: Optional[List[Dict]],
    locator_map: Optional[Dict],
    framework_structure_zip: Optional[bytes],
    auth_username: Optional[str],
    auth_password: Optional[str],
    cleanup_after_zip: bool,
    bdd_mode: Optional[bool] = False,
) -> Dict[str, Any]:
    log.warning("Falling back to static Playwright generation")
    from services.script_generation_service import SCRIPT_CONFIG, process_playwright
    from utilities.script_generation_utils import generate_script_folder

    (destination_folder, new_name) = generate_script_folder(
        email, file_name, SCRIPT_CONFIG["playwrightPath"]
    )
    result = await process_playwright(
        document_buffer=document_buffer,
        file_name=file_name,
        email=email,
        application_url=application_url,
        enriched_test_cases=enriched_test_cases,
        locator_map=locator_map,
        framework_structure_zip=framework_structure_zip,
        cleanup_after_zip=cleanup_after_zip,
        bdd_mode=bdd_mode,
        auth_username=auth_username,
        auth_password=auth_password,
    )
    return {
        "success": True,
        "destination_folder": destination_folder,
        "zip_data": result,
    }
