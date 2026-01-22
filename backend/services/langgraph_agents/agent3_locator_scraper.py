import asyncio
import os
import re
import sys
from typing import Dict, List, Optional

from logger import putlog
from services.web_scraper.scraper_factory import create_scraper

os.environ["PYTHONUNBUFFERED"] = "1"
(
    sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stdout, "reconfigure")
    else None
)
log = putlog("Agent3LocatorScraper")


def _run_scraper_async(url, auth_credentials):

    async def _async_logic():
        scraped_data = {}
        scraper = create_scraper(url, auth_credentials=auth_credentials)
        try:
            if hasattr(scraper, "initialize") and callable(
                getattr(scraper, "initialize", None)
            ):
                if asyncio.iscoroutinefunction(scraper.initialize):
                    await scraper.initialize()
                else:
                    scraper.initialize()
            if hasattr(scraper, "extract_all"):
                if callable(getattr(scraper, "extract_all", None)):
                    if asyncio.iscoroutinefunction(scraper.extract_all):
                        scraped_data = await scraper.extract_all()
                    else:
                        scraped_data = scraper.extract_all()
        finally:
            if scraper and hasattr(scraper, "close"):
                if callable(getattr(scraper, "close", None)):
                    if asyncio.iscoroutinefunction(scraper.close):
                        await scraper.close()
                    else:
                        scraper.close()
        return scraped_data

    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        return loop.run_until_complete(_async_logic())
    finally:
        loop.close()


async def process_agent3(agent2_output: Dict) -> Dict:
    print("   Agent 3: DOM Scanner + Locator Updater - Starting", flush=True)
    log.info("Agent 3: DOM Scanner + Locator Updater started")
    try:
        application_url = agent2_output.get("application_url", "")
        test_cases = agent2_output.get("test_cases", [])
        print(f"   Application URL: {application_url}", flush=True)
        print(f"   Test cases to enrich: {len(test_cases)}", flush=True)
        scraped_data = {}
        scraper = None
        if (
            not application_url
            or application_url.strip() == ""
            or application_url == "https://example.com"
        ):
            print(
                "   WARNING: No valid Application URL provided. Attempting to extract URL from test cases...",
                flush=True,
            )
            log.warning(
                "No valid Application URL provided. Attempting to extract from test cases."
            )
            extracted_url = extract_url_from_test_cases(test_cases)
            if extracted_url:
                application_url = extracted_url
                print(
                    f"   Extracted URL from test cases: {application_url}", flush=True
                )
                log.info(f"Extracted URL from test cases: {application_url}")
        if (
            application_url
            and application_url.strip()
            and (application_url != "https://example.com")
        ):
            try:
                is_windows_selector = False
                if sys.platform == "win32":
                    try:
                        current_loop = asyncio.get_running_loop()
                        if isinstance(current_loop, asyncio.SelectorEventLoop):
                            is_windows_selector = True
                            print(
                                "   Detected Windows SelectorEventLoop. Running Playwright in separate Proactor thread...",
                                flush=True,
                            )
                    except:
                        pass
                if is_windows_selector:
                    auth_credentials = agent2_output.get("auth_credentials")

                    def _safe_thread_runner():
                        result = {}
                        try:
                            asyncio.set_event_loop_policy(
                                asyncio.WindowsProactorEventLoopPolicy()
                            )
                            result = _run_scraper_async(
                                application_url, auth_credentials
                            )
                        except Exception as e:
                            print(
                                f"   Error in separate thread scraping: {e}", flush=True
                            )
                        return result

                    scraped_data = await asyncio.to_thread(_safe_thread_runner)
                else:
                    print("   Creating scraper instance...", flush=True)
                    auth_credentials = agent2_output.get("auth_credentials")
                    scraper = create_scraper(
                        application_url, auth_credentials=auth_credentials
                    )
                    print(f"   Scraper created: {type(scraper).__name__}", flush=True)
                    if hasattr(scraper, "initialize") and callable(
                        getattr(scraper, "initialize", None)
                    ):
                        print("   Initializing scraper...", flush=True)
                        if asyncio.iscoroutinefunction(scraper.initialize):
                            await scraper.initialize()
                        else:
                            scraper.initialize()
                        print("   Scraper initialized", flush=True)
                    print("   Extracting locators and UI elements...", flush=True)
                    if hasattr(scraper, "extract_all"):
                        if callable(getattr(scraper, "extract_all", None)):
                            if asyncio.iscoroutinefunction(scraper.extract_all):
                                scraped_data = await scraper.extract_all()
                            else:
                                scraped_data = scraper.extract_all()
                        else:
                            scraped_data = {}
                    else:
                        scraped_data = {}
                print(
                    f"   Scraped data: {len(scraped_data.get('locators', []))} locators found",
                    flush=True,
                )
            except Exception as scrape_error:
                import traceback

                error_trace = traceback.format_exc()
                print(
                    f"   WARNING: Failed to scrape DOM: {str(scrape_error)}. Continuing with placeholder replacement...",
                    flush=True,
                )
                print(f"   Traceback:\n{error_trace}", flush=True)
                log.warning(
                    f"Failed to scrape DOM: {repr(scrape_error)}. Traceback:\n{error_trace}"
                )
                scraped_data = {}
        else:
            print(
                "   WARNING: No valid URL available. Processing placeholders without DOM scraping...",
                flush=True,
            )
            log.warning(
                "No valid URL available. Processing placeholders without DOM scraping."
            )
            scraped_data = {}
        print("   Building locator map...", flush=True)
        locator_map = build_locator_map(scraped_data, test_cases)
        if scraped_data and scraped_data.get("locators"):
            print(
                "   Enriching test cases with locators and replacing placeholders...",
                flush=True,
            )
        else:
            print(
                "   No locators available from scraping. Placeholders will remain unchanged.",
                flush=True,
            )
        enriched_test_cases = enrich_test_cases_with_locators(test_cases, locator_map)
        replaced_count = 0
        total_placeholders = 0
        for tc in enriched_test_cases:
            for enriched_step in tc.get("enriched_steps", []):
                original_step = enriched_step.get("original_step", "")
                step = enriched_step.get("step", "")
                placeholders = re.findall("\\[LOCATOR:([^\\]]+)\\]", original_step)
                total_placeholders += len(placeholders)
                if step != original_step and enriched_step.get("locators"):
                    replaced_count += len(
                        [
                            loc
                            for loc in enriched_step.get("locators", [])
                            if loc.get("status") != "not_found"
                        ]
                    )
        total_steps = sum((len(tc.get("steps", [])) for tc in enriched_test_cases))
        print(
            f"   Replaced {replaced_count} out of {total_placeholders} placeholders across {total_steps} steps",
            flush=True,
        )
        if (
            scraper
            and hasattr(scraper, "close")
            and ("is_windows_selector" not in locals())
        ):
            if callable(getattr(scraper, "close", None)):
                if asyncio.iscoroutinefunction(scraper.close):
                    await scraper.close()
                else:
                    scraper.close()
        output = {
            "locator_map": locator_map,
            "enriched_test_cases": enriched_test_cases,
            "scraped_data": scraped_data,
            "application_url": application_url if application_url else "",
            "total_locators": len(locator_map.get("page", {}).get("locators", [])),
            "bdd_mode": agent2_output.get("bdd_mode", False),
        }
        print(
            f"   Agent 3 completed: {output['total_locators']} locators extracted, {replaced_count}/{total_steps} placeholders replaced",
            flush=True,
        )
        log.info(
            f"Agent 3 completed. Extracted {output['total_locators']} locators, {replaced_count}/{total_steps} placeholders replaced"
        )
        return output
    except Exception as e:
        print(f"   ERROR: Agent 3 error: {str(e)}", flush=True)
        log.error(f"Error in Agent 3: {e}")
        raise


def extract_url_from_test_cases(test_cases: List[Dict]) -> Optional[str]:
    url_pattern = re.compile(
        "https?://(?:[-\\w.])+(?:[:\\d]+)?(?:/(?:[\\w/_.])*(?:\\?(?:[\\w&=%.])*)?(?:#(?:[\\w.])*)?)?",
        re.IGNORECASE,
    )
    for test_case in test_cases:
        steps = test_case.get("steps", [])
        for step in steps:
            if isinstance(step, str):
                matches = url_pattern.findall(step)
                if matches:
                    return matches[0]
        name = test_case.get("name", "")
        if isinstance(name, str):
            matches = url_pattern.findall(name)
            if matches:
                return matches[0]
        description = test_case.get("description", "")
        if isinstance(description, str):
            matches = url_pattern.findall(description)
            if matches:
                return matches[0]
    return None


def build_locator_map(scraped_data: Dict, test_cases: List[Dict]) -> Dict:
    locator_map = {
        "page": {
            "url": scraped_data.get("page_url", ""),
            "title": scraped_data.get("page_title", ""),
            "locators": scraped_data.get("locators", []),
            "labels": scraped_data.get("labels", []),
            "form_fields": scraped_data.get("form_fields", []),
            "navigation_elements": scraped_data.get("navigation_elements", []),
            "apis": scraped_data.get("api_endpoints", []),
        }
    }
    return locator_map


def enrich_test_cases_with_locators(
    test_cases: List[Dict], locator_map: Dict
) -> List[Dict]:
    enriched = []
    page_locators = locator_map.get("page", {}).get("locators", [])
    page_labels = locator_map.get("page", {}).get("labels", [])
    form_fields = locator_map.get("page", {}).get("form_fields", [])
    for test_case in test_cases:
        enriched_case = test_case.copy()
        steps = test_case.get("steps", [])
        enriched_steps = []
        replaced_steps = []
        for step in steps:
            if not isinstance(step, str):
                step = str(step)
            step_lower = step.lower()
            matched_locators = []
            replaced_step = step
            placeholder_pattern = "\\[LOCATOR:([^\\]]+)\\]"
            placeholders = re.findall(placeholder_pattern, step)
            for placeholder_name in placeholders:
                placeholder_name_lower = placeholder_name.lower().strip()
                best_locator = find_best_locator_for_placeholder(
                    placeholder_name_lower, page_locators, page_labels, form_fields
                )
                if best_locator:
                    matched_locators.append(best_locator)
                    human_readable_replacement = get_human_readable_locator_name(
                        best_locator, placeholder_name
                    )
                    locator_selector = get_locator_selector(best_locator)
                    replaced_step = replaced_step.replace(
                        f"[LOCATOR:{placeholder_name}]", human_readable_replacement, 1
                    )
                    print(
                        f"   Replaced [LOCATOR:{placeholder_name}] with '{human_readable_replacement}' (selector: {locator_selector})",
                        flush=True,
                    )
                else:
                    fallback_text = (
                        placeholder_name.replace("Button", " button")
                        .replace("Link", " link")
                        .replace("Field", " field")
                    )
                    replaced_step = replaced_step.replace(
                        f"[LOCATOR:{placeholder_name}]", fallback_text, 1
                    )
                    matched_locators.append(
                        {
                            "type": "placeholder",
                            "name": placeholder_name,
                            "status": "not_found",
                            "selector": None,
                            "human_readable": fallback_text,
                        }
                    )
                    print(
                        f"   WARNING: Could not find locator for [LOCATOR:{placeholder_name}], using fallback: '{fallback_text}'",
                        flush=True,
                    )
            for locator in page_locators:
                locator_text = locator.get("text", "").lower()
                locator_id = locator.get("id", "").lower()
                locator_name = locator.get("name", "").lower()
                if (
                    locator_text
                    and locator_text in step_lower
                    or (locator_id and locator_id in step_lower)
                    or (locator_name and locator_name in step_lower)
                ) and locator not in matched_locators:
                    matched_locators.append(locator)
            for label in page_labels:
                label_text = label.get("text", "").lower()
                if label_text and label_text in step_lower:
                    label_locator = {
                        "type": "label",
                        "text": label.get("text"),
                        "for": label.get("for"),
                    }
                    if label_locator not in matched_locators:
                        matched_locators.append(label_locator)
            enriched_step = {
                "step": replaced_step,
                "original_step": step,
                "locators": matched_locators[:3],
                "locator_selectors": [
                    get_locator_selector(loc)
                    for loc in matched_locators[:3]
                    if get_locator_selector(loc)
                ],
            }
            enriched_steps.append(enriched_step)
            replaced_steps.append(replaced_step)
        enriched_case["enriched_steps"] = enriched_steps
        enriched_case["steps"] = replaced_steps
        enriched.append(enriched_case)
    return enriched


def find_best_locator_for_placeholder(
    placeholder_name: str,
    page_locators: List[Dict],
    page_labels: List[Dict],
    form_fields: List[Dict],
) -> Optional[Dict]:
    placeholder_name_clean = (
        placeholder_name.replace("button", "")
        .replace("link", "")
        .replace("field", "")
        .strip()
    )
    best_match = None
    best_score = 0
    all_elements = []
    all_elements.extend([(loc, "locator") for loc in page_locators])
    all_elements.extend([(label, "label") for label in page_labels])
    all_elements.extend([(field, "form_field") for field in form_fields])
    for element, element_type in all_elements:
        score = 0
        element_id = element.get("id", "").lower()
        element_name = element.get("name", "").lower()
        element_text = element.get("text", "").lower()
        element_type_attr = element.get("type", "").lower()
        element_placeholder = element.get("placeholder", "").lower()
        if placeholder_name_clean in element_id:
            score += 10
        if placeholder_name_clean in element_name:
            score += 8
        if placeholder_name_clean in element_text:
            score += 6
        if placeholder_name_clean in element_placeholder:
            score += 7
        if "button" in placeholder_name and element_type_attr == "button":
            score += 5
        if "field" in placeholder_name and element_type in ["form_field", "locator"]:
            score += 5
        if (
            "link" in placeholder_name
            and element_type == "locator"
            and (element.get("tag") == "a")
        ):
            score += 5
        if score > best_score:
            best_score = score
            best_match = element
    return best_match


def get_locator_selector(locator: Dict) -> Optional[str]:
    if not locator:
        return None
    locator_type = locator.get("type", "")
    if locator_type == "placeholder" and locator.get("status") == "not_found":
        return locator.get("selector")
    element_id = locator.get("id", "")
    element_name = locator.get("name", "")
    element_class = locator.get("class", "")
    element_tag = locator.get("tag", "")
    element_text = locator.get("text", "")
    element_selector = locator.get("selector", "")
    element_xpath = locator.get("xpath", "")
    element_css = locator.get("css", "")
    if element_id:
        return f"#{element_id}"
    if element_name:
        return f"[name='{element_name}']"
    if element_css:
        return element_css
    if element_xpath:
        return element_xpath
    if element_selector:
        return element_selector
    if element_class:
        classes = (
            element_class.split() if isinstance(element_class, str) else element_class
        )
        if classes:
            return f".{'.'.join(classes[:2])}"
    if element_tag and element_text:
        return f"{element_tag}:has-text('{element_text[:30]}')"
    if element_tag:
        return element_tag
    return None


def format_locator_for_playwright(selector: str, locator: Dict) -> str:
    if not selector:
        return selector
    element_text = locator.get("text", "")
    element_tag = locator.get("tag", "")
    if element_text and element_tag:
        return f"{element_tag}:has-text('{element_text[:50]}')"
    elif selector.startswith("#"):
        return selector
    elif selector.startswith("."):
        return selector
    elif selector.startswith("["):
        return selector
    elif selector.startswith("/") or "//" in selector:
        return selector
    else:
        return selector


def get_human_readable_locator_name(locator: Dict, placeholder_name: str) -> str:
    element_text = locator.get("text", "").strip()
    element_id = locator.get("id", "").strip()
    element_name = locator.get("name", "").strip()
    element_placeholder = locator.get("placeholder", "").strip()
    if element_text:
        return element_text
    elif element_placeholder:
        return element_placeholder
    elif element_id:
        readable_id = element_id.replace("_", " ").replace("-", " ")
        return readable_id
    elif element_name:
        readable_name = element_name.replace("_", " ").replace("-", " ")
        return readable_name
    else:
        readable = (
            placeholder_name.replace("Button", " button")
            .replace("Link", " link")
            .replace("Field", " field")
        )
        return readable.strip()
