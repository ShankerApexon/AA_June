import os
import subprocess
import sys
from typing import Dict, List, Optional

from logger import putlog

log = putlog("PlaywrightScraper")
try:
    from playwright.async_api import Browser, Page, async_playwright

    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False
    log.warning("Playwright not available")


class PlaywrightScraper:

    def __init__(self, url: str, auth_credentials: Optional[Dict] = None):
        if not PLAYWRIGHT_AVAILABLE:
            raise ImportError(
                "Playwright is not installed. Please install it with: pip install playwright"
            )
        self.url = url
        self.auth_credentials = auth_credentials
        self.browser: Optional[Browser] = None
        self.page: Optional[Page] = None

    async def initialize(self):
        log.info(f"PlaywrightScraper.initialize() called for {self.url}")
        import asyncio

        if sys.platform == "win32":
            if isinstance(asyncio.get_running_loop(), asyncio.ProactorEventLoop):
                log.info("Running on ProactorEventLoop (correct for Windows)")
            else:
                log.warning(
                    f"Running on {type(asyncio.get_running_loop())} (might be incorrect for Playwright on Windows)"
                )
        if not PLAYWRIGHT_AVAILABLE:
            raise ImportError("Playwright not available")
        playwright = await async_playwright().start()
        browser_args = [
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
            "--disable-web-security",
            "--no-sandbox",
            "--disable-setuid-sandbox",
            "--disable-dev-shm-usage",
            "--disable-accelerated-2d-canvas",
            "--no-first-run",
            "--no-zygote",
            "--disable-gpu",
        ]
        headless_env = os.environ.get("PLAYWRIGHT_HEADLESS", "true").lower()
        is_headless = headless_env != "false"
        log.info(f"Launching browser in {'headless' if is_headless else 'headed'} mode")
        try:
            self.browser = await playwright.chromium.launch(
                headless=is_headless, args=browser_args
            )
        except Exception as e:
            if "Executable doesn't exist" in str(e) or "browsers" in str(e).lower():
                log.warning(
                    f"Playwright browser not found: {e}. Attempting to install..."
                )
                try:
                    subprocess.check_call(
                        [sys.executable, "-m", "playwright", "install", "chromium"]
                    )
                    self.browser = await playwright.chromium.launch(
                        headless=is_headless, args=browser_args
                    )
                    log.info("Playwright browser installed and launched successfully")
                except Exception as install_error:
                    log.error(f"Failed to install Playwright browser: {install_error}")
                    raise e
            else:
                raise e
        context_options = {
            "user_agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            "viewport": {"width": 1920, "height": 1080},
            "ignore_https_errors": True,
            "java_script_enabled": True,
            "locale": "en-US",
            "timezone_id": "Asia/Kolkata",
            "extra_http_headers": {
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.9",
                "Accept-Encoding": "gzip, deflate, br",
                "Connection": "keep-alive",
                "Upgrade-Insecure-Requests": "1",
                "Sec-Fetch-Dest": "document",
                "Sec-Fetch-Mode": "navigate",
                "Sec-Fetch-Site": "none",
                "Sec-Fetch-User": "?1",
                "Cache-Control": "max-age=0",
            },
        }
        if (
            self.auth_credentials
            and self.auth_credentials.get("username")
            and self.auth_credentials.get("password")
        ):
            context_options["http_credentials"] = {
                "username": self.auth_credentials["username"],
                "password": self.auth_credentials["password"],
            }
            log.info("Using HTTP credentials for Playwright context")
        context = await self.browser.new_context(**context_options)
        self.page = await context.new_page()
        await self.page.add_init_script(
            "\n            // Override webdriver property\n            Object.defineProperty(navigator, 'webdriver', {\n                get: () => undefined,\n            });\n            \n            // Override plugins\n            Object.defineProperty(navigator, 'plugins', {\n                get: () => [1, 2, 3, 4, 5],\n            });\n            \n            // Override languages\n            Object.defineProperty(navigator, 'languages', {\n                get: () => ['en-US', 'en'],\n            });\n            \n            // Override chrome property\n            window.chrome = {\n                runtime: {},\n            };\n            \n            // Override permissions\n            const originalQuery = window.navigator.permissions.query;\n            window.navigator.permissions.query = (parameters) => (\n                parameters.name === 'notifications' ?\n                    Promise.resolve({ state: Notification.permission }) :\n                    originalQuery(parameters)\n            );\n        "
        )
        log.info(f"Initialized Playwright browser for {self.url}")

    async def navigate(self, url: Optional[str] = None):
        if not self.page:
            await self.initialize()
        target_url = url or self.url
        navigation_strategies = [
            {"wait_until": "commit", "timeout": 15000},
            {"wait_until": "domcontentloaded", "timeout": 30000},
            {"wait_until": "load", "timeout": 45000},
        ]
        navigation_successful = False
        for strategy in navigation_strategies:
            try:
                log.info(f"Attempting navigation with strategy: {strategy}")
                await self.page.goto(target_url, **strategy)
                navigation_successful = True
                log.info(f"Navigation successful with strategy: {strategy}")
                break
            except Exception as e:
                log.warning(f"Navigation failed with strategy {strategy}: {e}")
                continue
        if not navigation_successful:
            log.warning("All navigation strategies failed, attempting direct URL set")
            try:
                await self.page.evaluate(f"window.location.href = '{target_url}'")
                await self.page.wait_for_timeout(5000)
            except Exception as e:
                log.warning(f"Direct navigation also failed: {e}")
        try:
            await self.page.wait_for_timeout(3000)
        except:
            pass
        if (
            self.auth_credentials
            and self.auth_credentials.get("username")
            and self.auth_credentials.get("password")
        ):
            try:
                page_content = await self.page.content()
                if "login" in page_content.lower() or "sign in" in page_content.lower():
                    log.info("Attempting form-based login...")
                    await self.page.fill(
                        "input[type='text'], input[type='email'], input[name*='user'], input[id*='user']",
                        self.auth_credentials["username"],
                    )
                    await self.page.fill(
                        "input[type='password']", self.auth_credentials["password"]
                    )
                    await self.page.click(
                        "button[type='submit'], input[type='submit'], button:has-text('Login'), button:has-text('Sign In')"
                    )
                    await self.page.wait_for_load_state("networkidle")
                    log.info("Form-based login attempt completed")
            except Exception as e:
                log.warning(f"Form-based login attempt failed: {e}")
        log.info(f"Navigated to {target_url}")

    async def extract_locators(self) -> List[Dict[str, str]]:
        if not self.page:
            await self.navigate()
        locators = []
        try:
            elements = await self.page.query_selector_all("*")
            for element in elements:
                try:
                    tag_name = await element.evaluate("el => el.tagName.toLowerCase()")
                    element_id = await element.get_attribute("id")
                    class_name = await element.get_attribute("class")
                    name_attr = await element.get_attribute("name")
                    text_content = await element.inner_text()
                    href = await element.get_attribute("href")
                    data_testid = await element.get_attribute("data-testid")
                    data_id = await element.get_attribute("data-id")
                    locator_info = {
                        "tag": tag_name,
                        "id": element_id or "",
                        "class": class_name or "",
                        "name": name_attr or "",
                        "text": text_content[:100] if text_content else "",
                        "href": href or "",
                        "data-testid": data_testid or "",
                        "data-id": data_id or "",
                    }
                    if element_id:
                        locator_info["css_selector"] = f"#{element_id}"
                        locator_info["xpath"] = f"//*[@id='{element_id}']"
                    if class_name:
                        classes = class_name.split()
                        if classes:
                            locator_info["css_class_selector"] = f".{classes[0]}"
                    if name_attr:
                        locator_info["name_selector"] = f"[name='{name_attr}']"
                    if data_testid:
                        locator_info["testid_selector"] = (
                            f"[data-testid='{data_testid}']"
                        )
                    if text_content and len(text_content.strip()) > 0:
                        locator_info["text_xpath"] = (
                            f"//{tag_name}[text()='{text_content[:50]}']"
                        )
                    locators.append(locator_info)
                except Exception as e:
                    log.debug(f"Error extracting element info: {e}")
                    continue
        except Exception as e:
            log.error(f"Error extracting locators: {e}")
        return locators

    async def extract_labels(self) -> List[Dict[str, str]]:
        if not self.page:
            await self.navigate()
        labels = []
        try:
            label_elements = await self.page.query_selector_all(
                "label, span.label, .label, [aria-label]"
            )
            for element in label_elements:
                try:
                    text = await element.inner_text()
                    aria_label = await element.get_attribute("aria-label")
                    for_attr = await element.get_attribute("for")
                    if text or aria_label:
                        labels.append(
                            {
                                "text": text or aria_label,
                                "for": for_attr or "",
                                "element": await element.evaluate(
                                    "el => el.tagName.toLowerCase()"
                                ),
                            }
                        )
                except Exception:
                    continue
        except Exception as e:
            log.error(f"Error extracting labels: {e}")
        return labels

    async def extract_form_fields(self) -> List[Dict[str, str]]:
        if not self.page:
            await self.navigate()
        form_fields = []
        try:
            inputs = await self.page.query_selector_all("input, textarea, select")
            for input_elem in inputs:
                try:
                    input_type = await input_elem.get_attribute("type") or "text"
                    name = await input_elem.get_attribute("name") or ""
                    element_id = await input_elem.get_attribute("id") or ""
                    placeholder = await input_elem.get_attribute("placeholder") or ""
                    required = await input_elem.get_attribute("required")
                    form_fields.append(
                        {
                            "type": input_type,
                            "name": name,
                            "id": element_id,
                            "placeholder": placeholder,
                            "required": required is not None,
                            "selector": (
                                f"#{element_id}"
                                if element_id
                                else f"[name='{name}']" if name else ""
                            ),
                        }
                    )
                except Exception:
                    continue
        except Exception as e:
            log.error(f"Error extracting form fields: {e}")
        return form_fields

    async def extract_navigation_elements(self) -> List[Dict[str, str]]:
        if not self.page:
            await self.navigate()
        nav_elements = []
        try:
            nav_items = await self.page.query_selector_all(
                "nav a, .nav a, .navigation a, [role='navigation'] a, header a, footer a"
            )
            for nav_elem in nav_items:
                try:
                    text = await nav_elem.inner_text()
                    href = await nav_elem.get_attribute("href") or ""
                    element_id = await nav_elem.get_attribute("id") or ""
                    if text or href:
                        nav_elements.append(
                            {
                                "text": text,
                                "href": href,
                                "id": element_id,
                                "selector": (
                                    f"#{element_id}"
                                    if element_id
                                    else f"a[href='{href}']"
                                ),
                            }
                        )
                except Exception:
                    continue
        except Exception as e:
            log.error(f"Error extracting navigation elements: {e}")
        return nav_elements

    async def extract_api_endpoints(self) -> List[Dict[str, str]]:
        if not self.page:
            await self.navigate()
        api_endpoints = []
        network_requests = []
        try:

            async def handle_request(request):
                url = request.url
                method = request.method
                headers = await request.all_headers()
                if any(
                    (ext in url for ext in [".json", "/api/", "/rest/", "/graphql"])
                ):
                    network_requests.append(
                        {"url": url, "method": method, "headers": headers}
                    )

            self.page.on("request", handle_request)
            await self.page.wait_for_timeout(3000)
            for req in network_requests:
                api_endpoints.append(
                    {"url": req["url"], "method": req["method"], "type": "api"}
                )
        except Exception as e:
            log.error(f"Error extracting API endpoints: {e}")
        return api_endpoints

    async def extract_all(self) -> Dict[str, any]:
        if not self.page or self.page.url == "about:blank":
            await self.navigate()
        try:
            page_title = await self.page.title()
            page_url = self.page.url
            locators = await self.extract_locators()
            labels = await self.extract_labels()
            form_fields = await self.extract_form_fields()
            nav_elements = await self.extract_navigation_elements()
            api_endpoints = await self.extract_api_endpoints()
            return {
                "page_title": page_title,
                "page_url": page_url,
                "locators": locators,
                "labels": labels,
                "form_fields": form_fields,
                "navigation_elements": nav_elements,
                "api_endpoints": api_endpoints,
                "total_elements": len(locators),
            }
        except Exception as e:
            log.error(f"Error extracting all data: {e}")
            return {}

    async def close(self):
        if self.browser:
            await self.browser.close()
            log.info("Closed Playwright browser")
