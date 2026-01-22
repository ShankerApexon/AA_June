import re
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup
from logger import putlog

log = putlog("BeautifulSoupScraper")


class BeautifulSoupScraper:

    def __init__(self, url: str):
        self.url = url
        self.soup: Optional[BeautifulSoup] = None
        self.html_content: Optional[str] = None

    def initialize(self):
        try:
            response = requests.get(
                self.url,
                timeout=30,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
                },
            )
            response.raise_for_status()
            self.html_content = response.text
            self.soup = BeautifulSoup(self.html_content, "html.parser")
            log.info(f"Initialized BeautifulSoup scraper for {self.url}")
        except Exception as e:
            log.error(f"Error initializing BeautifulSoup scraper: {e}")
            raise

    def extract_locators(self) -> List[Dict[str, str]]:
        if not self.soup:
            self.initialize()
        locators = []
        try:
            for element in self.soup.find_all(True):
                try:
                    tag_name = element.name
                    element_id = element.get("id", "")
                    class_name = element.get("class", [])
                    class_name = (
                        " ".join(class_name)
                        if isinstance(class_name, list)
                        else str(class_name)
                    )
                    name_attr = element.get("name", "")
                    text_content = element.get_text(strip=True)[:100]
                    href = element.get("href", "")
                    data_testid = element.get("data-testid", "")
                    data_id = element.get("data-id", "")
                    locator_info = {
                        "tag": tag_name,
                        "id": element_id,
                        "class": class_name,
                        "name": name_attr,
                        "text": text_content,
                        "href": href,
                        "data-testid": data_testid,
                        "data-id": data_id,
                    }
                    if element_id:
                        locator_info["css_selector"] = f"#{element_id}"
                        locator_info["xpath"] = f"//*[@id='{element_id}']"
                    if class_name:
                        first_class = class_name.split()[0] if class_name else ""
                        if first_class:
                            locator_info["css_class_selector"] = f".{first_class}"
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

    def extract_labels(self) -> List[Dict[str, str]]:
        if not self.soup:
            self.initialize()
        labels = []
        try:
            label_elements = self.soup.find_all(
                ["label", "span"], class_=re.compile("label", re.I)
            )
            aria_labels = self.soup.find_all(attrs={"aria-label": True})
            all_labels = label_elements + aria_labels
            for element in all_labels:
                try:
                    text = element.get_text(strip=True)
                    aria_label = element.get("aria-label", "")
                    for_attr = element.get("for", "")
                    if text or aria_label:
                        labels.append(
                            {
                                "text": text or aria_label,
                                "for": for_attr,
                                "element": element.name,
                            }
                        )
                except Exception:
                    continue
        except Exception as e:
            log.error(f"Error extracting labels: {e}")
        return labels

    def extract_form_fields(self) -> List[Dict[str, str]]:
        if not self.soup:
            self.initialize()
        form_fields = []
        try:
            inputs = self.soup.find_all(["input", "textarea", "select"])
            for input_elem in inputs:
                try:
                    input_type = input_elem.get("type", "text")
                    name = input_elem.get("name", "")
                    element_id = input_elem.get("id", "")
                    placeholder = input_elem.get("placeholder", "")
                    required = input_elem.has_attr("required")
                    form_fields.append(
                        {
                            "type": input_type,
                            "name": name,
                            "id": element_id,
                            "placeholder": placeholder,
                            "required": required,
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

    def extract_navigation_elements(self) -> List[Dict[str, str]]:
        if not self.soup:
            self.initialize()
        nav_elements = []
        try:
            nav_containers = self.soup.find_all(
                ["nav", "header", "footer"], recursive=False
            )
            nav_links = []
            for container in nav_containers:
                nav_links.extend(container.find_all("a", href=True))
            if not nav_links:
                nav_links = self.soup.find_all("a", href=True, limit=50)
            for nav_elem in nav_links:
                try:
                    text = nav_elem.get_text(strip=True)
                    href = nav_elem.get("href", "")
                    element_id = nav_elem.get("id", "")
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

    def extract_api_endpoints(self) -> List[Dict[str, str]]:
        if not self.soup:
            self.initialize()
        api_endpoints = []
        try:
            scripts = self.soup.find_all("script")
            for script in scripts:
                script_content = script.string or ""
                api_patterns = [
                    "[\"\\']([^\"\\']*\\/api\\/[^\"\\']*)[\"\\']",
                    "[\"\\']([^\"\\']*\\/rest\\/[^\"\\']*)[\"\\']",
                    "[\"\\']([^\"\\']*\\/graphql[^\"\\']*)[\"\\']",
                    "url:\\s*[\"\\']([^\"\\']*)[\"\\']",
                    "endpoint:\\s*[\"\\']([^\"\\']*)[\"\\']",
                ]
                for pattern in api_patterns:
                    matches = re.findall(pattern, script_content, re.IGNORECASE)
                    for match in matches:
                        if any(
                            (
                                ext in match
                                for ext in ["/api/", "/rest/", "/graphql", ".json"]
                            )
                        ):
                            api_endpoints.append(
                                {"url": match, "method": "GET", "type": "api"}
                            )
        except Exception as e:
            log.error(f"Error extracting API endpoints: {e}")
        return api_endpoints

    def extract_all(self) -> Dict[str, any]:
        if not self.soup:
            self.initialize()
        try:
            page_title = self.soup.title.string if self.soup.title else ""
            locators = self.extract_locators()
            labels = self.extract_labels()
            form_fields = self.extract_form_fields()
            nav_elements = self.extract_navigation_elements()
            api_endpoints = self.extract_api_endpoints()
            return {
                "page_title": page_title,
                "page_url": self.url,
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
