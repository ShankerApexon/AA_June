import os
import sys
from typing import Dict, List, Optional
from urllib.parse import urlparse

import requests
from logger import putlog
from utilities.script_generation_utils import extract_information_from_document

os.environ["PYTHONUNBUFFERED"] = "1"
(
    sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stdout, "reconfigure")
    else None
)
log = putlog("Agent1UIReader")


async def process_agent1(
    document_buffer: bytes,
    file_name: str,
    application_url: Optional[str],
    email: str,
    auth_username: Optional[str] = None,
    auth_password: Optional[str] = None,
) -> Dict:
    print(f"   Reading document: {file_name}", flush=True)
    log.info("Agent 1: Document Reader & URL Validator started")
    try:
        file_extension = file_name.split(".")[-1].lower() if "." in file_name else ""
        supported_formats = ["doc", "docx", "xls", "xlsx", "json"]
        print(f"   File extension: {file_extension}", flush=True)
        log.info(f"Processing file: {file_name}, extension: {file_extension}")
        if file_extension not in supported_formats:
            error_msg = f"Unsupported file format: {file_extension}. Supported formats: {', '.join(supported_formats)}"
            print(f"   ERROR: {error_msg}", flush=True)
            raise ValueError(error_msg)
        print("   Extracting information from document...", flush=True)
        extracted = await extract_information_from_document(document_buffer, file_name)
        matches = extracted.get("matches", [])
        text = extracted.get("text", "")
        search_keyword = extracted.get("searchKeyword", [])
        print(
            f"   Found {len(matches)} matches, text length: {len(text)} characters",
            flush=True,
        )
        log.info(f"Extracted {len(matches)} matches, text length: {len(text)}")
        if not matches or len(matches) == 0:
            log.warning(f"No matches found in document. Text length: {len(text)}")
            if not text or len(text.strip()) < 50:
                error_msg = (
                    "Document does not contain valid test cases or user stories."
                )
                print(f"   ERROR: {error_msg}", flush=True)
                raise ValueError(error_msg)
            matches = [text]
            print(
                "   WARNING: No structured matches found, using full text", flush=True
            )
        if application_url:
            print(f"   Validating application URL: {application_url}", flush=True)
            validated_url = validate_application_url(application_url)
            if validated_url:
                print(f"   URL validated: {validated_url}", flush=True)
            else:
                print(
                    "   WARNING: URL validation failed or returned empty. Will attempt to extract from test cases.",
                    flush=True,
                )
                log.warning(f"URL validation returned empty for: {application_url}")
        else:
            print("   No application URL provided (optional field)", flush=True)
            validated_url = ""
        print("   Identifying frameworks...", flush=True)
        framework_options = identify_frameworks(text, matches)
        print(f"   Identified frameworks: {', '.join(framework_options)}", flush=True)
        output = {
            "document_content": {
                "matches": matches,
                "text": text,
                "searchKeyword": search_keyword,
                "match_count": len(matches),
            },
            "application_url": validated_url,
            "auth_credentials": (
                {"username": auth_username, "password": auth_password}
                if auth_username
                else None
            ),
            "framework_options": framework_options,
            "metadata": {
                "file_name": file_name,
                "file_type": file_extension,
                "email": email,
            },
        }
        print(
            f"   Agent 1 completed: {len(matches)} test cases, {len(framework_options)} frameworks",
            flush=True,
        )
        log.info(
            f"Agent 1 completed. Found {len(matches)} test cases, {len(framework_options)} framework options"
        )
        return output
    except Exception as e:
        print(f"   ERROR: Agent 1 error: {str(e)}", flush=True)
        log.error(f"Error in Agent 1: {e}")
        raise


def validate_application_url(url: Optional[str]) -> str:
    if not url or not url.strip():
        return ""
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        url = f"https://{url}"
    try:
        parsed = urlparse(url)
        if not parsed.netloc:
            log.warning(f"Invalid URL format (no netloc): {url}")
            return ""
        if not parsed.scheme or not parsed.netloc:
            log.warning(f"Invalid URL format: {url}")
            return ""
        try:
            response = requests.head(url, timeout=5, allow_redirects=True, verify=False)
            if response.status_code >= 400:
                log.warning(
                    f"URL returned status code {response.status_code}, but continuing..."
                )
        except requests.exceptions.Timeout:
            log.warning(f"URL validation timeout for {url}, but continuing...")
        except requests.exceptions.ConnectionError:
            log.warning(
                f"Could not connect to {url}, but continuing (may require auth or be behind firewall)..."
            )
        except requests.RequestException as e:
            log.warning(
                f"Could not verify URL accessibility: {e}. Continuing anyway..."
            )
        except Exception as e:
            log.warning(f"Unexpected error validating URL: {e}. Continuing anyway...")
        return url
    except Exception as e:
        log.warning(f"Error parsing URL {url}: {e}. Returning empty string.")
        return ""


def identify_frameworks(document_text: str, matches: List[str]) -> List[str]:
    frameworks = []
    text_lower = document_text.lower()
    framework_indicators = {
        "qaf": ["qaf", "qmetry", "bdd", "gherkin", "feature file", "step definition"],
        "selenium": ["selenium", "webdriver", "testng", "junit"],
        "cypress": ["cypress", "javascript", "js test"],
        "playwright": ["playwright", "typescript", "ts test"],
        "appium": ["appium", "mobile", "android", "ios"],
    }
    for framework, indicators in framework_indicators.items():
        for indicator in indicators:
            if indicator in text_lower:
                if framework not in frameworks:
                    frameworks.append(framework)
                break
    if not frameworks:
        frameworks = ["qaf", "selenium", "cypress", "playwright"]
    return frameworks
