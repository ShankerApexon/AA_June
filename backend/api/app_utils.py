import base64
import json
import os
import re
import sys
import time
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path

_project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if _project_root not in sys.path:
    sys.path.insert(0, _project_root)

import fitz
import numpy as np
import openai
import pandas as pd
import requests
from azure.core.credentials import AzureKeyCredential
from azure.search.documents import SearchClient
from connectors.claude_connector import get_claude_connector
from docx import Document
from fastapi import HTTPException
from logger import putlog
from openai import AzureOpenAI
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from utilities.jsonHelper import *
from utilities.prompts import *
from postgresDB.fetch_config import APP_CONFIG, SYSTEM_SETTINGS

try:
    import pytesseract

    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False
    pytesseract = None
log = putlog(__file__)


def readFile(filename):
    content = ""
    try:
        with open(filename, "r") as fileContent:
            content = fileContent.read()
    except Exception as Err:
        log.error("{}".format(Err))
    return content


def readJson(filename):
    content = {}
    try:
        content = json.loads(readFile(filename))
    except Exception as Err:
        log.error("{}".format(Err), exc_info=True)
    return content


def writeFile(filename, content):
    os.makedirs(os.path.dirname(filename), exist_ok=True)
    status = "success"
    try:
        with open(filename, "w") as fileSource:
            fileSource.write(content)
    except Exception as Err:
        log.error("{}".format(Err))
        status = "failed"
    return status


def writeJson(filename, content):
    status = "Success"
    try:
        contentDump = json.dumps(content, indent=4, sort_keys=True)
        writeFile(filename, contentDump)
    except Exception as Err:
        log.error("{}".format(Err))
        status = "Failed"
    return status


configuration = APP_CONFIG

def _cfg(*key_paths):
    for path in key_paths:
        keys = path.split(".")
        v = configuration
        for k in keys:
            v = v.get(k) if isinstance(v, dict) else None
            if v is None:
                break
        if v is not None:
            return v
    return None


def _get_openai_engine():
    return os.getenv("AZURE_OPENAI_ENGINE", "gpt-4-32k")


def _get_azure_credentials():
    api_key = os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
    api_base = (os.getenv("AZURE_OPENAI_API_BASE") or os.getenv("AZURE_OPENAI_ENDPOINT") or "").rstrip("/")
    api_version = os.getenv("AZURE_OPENAI_API_VERSION", "2023-07-01-preview")
    return api_key, api_base, api_version


def _get_azure_search_config():
    endpoint = os.getenv("AZURE_SEARCH_ENDPOINT", "").rstrip("/")
    service_name = ""
    if endpoint and ".search.windows.net" in endpoint:
        try:
            from urllib.parse import urlparse
            host = urlparse(endpoint).netloc
            service_name = host.split(".search.windows.net")[0] if host else ""
        except Exception:
            service_name = os.getenv("AZURE_SEARCH_SERVICE", "")
    else:
        service_name = os.getenv("AZURE_SEARCH_SERVICE", "")
    return {
        "endpoint": endpoint,
        "service_name": service_name,
        "admin_key": os.getenv("AZURE_SEARCH_ADMIN_KEY", ""),
        "index_name": os.getenv("AZURE_SEARCH_INDEX", "test_jira"),
    }


openai.api_type = os.getenv("OPENAI_API_TYPE", "azure")
openai.api_base = os.getenv("AZURE_OPENAI_API_BASE") or os.getenv("AZURE_OPENAI_ENDPOINT") or ""
openai.api_key = (os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY") or "")
if openai.api_key:
    openai.api_key = str(openai.api_key).strip()
AZURE_API_KEY = os.getenv("AZURE_API_KEY") or openai.api_key
AZURE_ENDPOINT = os.getenv("AZURE_ENDPOINT") or os.getenv("AZURE_OPENAI_ENDPOINT") or os.getenv("AZURE_OPENAI_API_BASE") or ""
EMBEDDING_MODEL = os.getenv("AZURE_EMBEDDING_MODEL", "text-embedding-ada-002")
_azure_search = _get_azure_search_config()
SEARCH_SERVICE_NAME = _azure_search["service_name"]
SEARCH_ADMIN_KEY = _azure_search["admin_key"]
INDEX_NAME = _azure_search["index_name"]


def process_context_urls(context_text: str) -> str:
    if not context_text or not context_text.strip():
        return context_text
    url_pattern = 'https?://[^\\s<>"{}|\\\\^`\\[\\]]+'
    urls = re.findall(url_pattern, context_text)
    if not urls:
        return context_text
    log.info(f"Found {len(urls)} URL(s) in context, attempting to scrape...")
    scraped_content = []
    for url in urls[:3]:
        try:
            log.info(f"Scraping URL: {url}")
            headers = {
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
                "Accept-Language": "en-US,en;q=0.5",
            }
            response = requests.get(url, headers=headers, timeout=15, verify=True)
            response.raise_for_status()
            content_type = response.headers.get("Content-Type", "")
            if "text/html" in content_type:
                try:
                    from bs4 import BeautifulSoup

                    soup = BeautifulSoup(response.text, "html.parser")
                    for script in soup(["script", "style", "nav", "footer", "header"]):
                        script.decompose()
                    text = soup.get_text(separator="\n", strip=True)
                    lines = [line.strip() for line in text.splitlines() if line.strip()]
                    text = "\n".join(lines)
                    if len(text) > 5000:
                        text = text[:5000] + "... [content truncated]"
                    scraped_content.append(f"\n\n--- Content from {url} ---\n{text}")
                    log.info(f"Successfully scraped {len(text)} characters from {url}")
                except ImportError:
                    text = response.text[:5000]
                    scraped_content.append(
                        f"\n\n--- Raw content from {url} ---\n{text}"
                    )
                    log.warning("BeautifulSoup not available, using raw HTML content")
            elif "application/json" in content_type:
                text = json.dumps(response.json(), indent=2)
                if len(text) > 5000:
                    text = text[:5000] + "... [content truncated]"
                scraped_content.append(f"\n\n--- JSON from {url} ---\n{text}")
                log.info(f"Successfully scraped JSON from {url}")
            elif "text/plain" in content_type:
                text = response.text[:5000]
                scraped_content.append(f"\n\n--- Content from {url} ---\n{text}")
                log.info(f"Successfully scraped plain text from {url}")
            else:
                log.warning(f"Unsupported content type for {url}: {content_type}")
        except requests.exceptions.Timeout:
            log.warning(f"Timeout while scraping URL: {url}")
        except requests.exceptions.RequestException as e:
            log.warning(f"Failed to scrape URL {url}: {str(e)}")
        except Exception as e:
            log.error(f"Error processing URL {url}: {str(e)}")
    if scraped_content:
        return context_text + "\n\n" + "".join(scraped_content)
    return context_text


def fetch_user_story_id(user_stories_data):
    if user_stories_data.get("user_stories"):
        return user_stories_data["user_stories"][0].get("user_story_id", None)
    return None


def Fetch_User_Story(user_story_id: str):
    try:
        file_path = f"jsonfiles/final_test_cases_jsons/{user_story_id}_final_testcases_output.json"
        if os.path.exists(file_path):
            with open(file_path, "r", encoding="utf-8") as file:
                data = json.load(file)
            return (data, "User story fetched successfully from JSON file")
        log.info(
            f"JSON file not found for {user_story_id}, checking vector database..."
        )
        try:
            import requests

            search_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/react_index/docs/search?api-version=2024-07-01"
            headers = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
            search_payload = {
                "search": "*",
                "filter": f"user_story_id eq '{user_story_id}'",
                "top": 100,
            }
            response = requests.post(search_url, headers=headers, json=search_payload)
            if response.status_code == 200:
                results = response.json().get("value", [])
                if results:
                    log.info(
                        f"Found {len(results)} test cases in vector database for {user_story_id}"
                    )
                    first_result = results[0]
                    user_story_title = first_result.get("user_story_title", "")
                    test_cases = []
                    for doc in results:
                        preconditions = []
                        preconditions_text = doc.get("preconditions_text", "")
                        if preconditions_text:
                            try:
                                preconditions = json.loads(preconditions_text)
                                if not isinstance(preconditions, list):
                                    preconditions = [str(preconditions)]
                            except (json.JSONDecodeError, TypeError):
                                preconditions = [
                                    p.strip()
                                    for p in preconditions_text.strip("[]")
                                    .replace('"', "")
                                    .split(",")
                                    if p.strip()
                                ]
                        test_steps_plain = doc.get("test_steps_plain_english", [])
                        if isinstance(test_steps_plain, str):
                            test_steps_plain = [
                                s.strip()
                                for s in test_steps_plain.split("\n")
                                if s.strip()
                            ]
                        test_case = {
                            "test_case_id": doc.get("test_case_id", ""),
                            "test_case_title": doc.get("test_case_title", ""),
                            "test_case_description": doc.get(
                                "test_case_description", ""
                            ),
                            "expected_result": doc.get("expected_result", ""),
                            "preconditions": preconditions,
                            "test_steps": {
                                "plain_english": test_steps_plain,
                                "bdd": [],
                            },
                            "user_story_id": user_story_id,
                            "test_priority": doc.get("test_priority", "Medium"),
                            "test_type": doc.get("test_type", "Functional"),
                            "sub_type": doc.get("sub_type", "positive"),
                            "test_tag": doc.get("test_tag", "functional"),
                            "test_data": {},
                            "actual_result": "",
                            "status": doc.get("status", "Pending"),
                        }
                        test_cases.append(test_case)
                    data = {
                        "user_stories": [
                            {
                                "user_story_id": user_story_id,
                                "title": user_story_title,
                                "description": "",
                                "acceptance_criteria": [],
                                "test_cases": test_cases,
                            }
                        ]
                    }
                    return (
                        data,
                        f"User story fetched from vector database ({len(test_cases)} test cases)",
                    )
                else:
                    log.info(
                        f"No test cases found in vector database for {user_story_id}"
                    )
            else:
                log.warning(f"Vector database search failed: {response.status_code}")
        except Exception as vec_err:
            log.error(f"Error fetching from vector database: {str(vec_err)}")
        return (None, f"User story file not found for ID: {user_story_id}")
    except json.JSONDecodeError as e:
        log.error(f"Error parsing JSON for user story {user_story_id}: {str(e)}")
        return (None, f"Error parsing user story JSON: {str(e)}")
    except Exception as e:
        log.error(f"Error fetching user story {user_story_id}: {str(e)}")
        return (None, f"Error fetching user story: {str(e)}")


def Save_JSON_And_Update_Vector(json_data, user_story_id: str, context: str = None):
    try:
        os.makedirs("jsonfiles/user_stories_jsons", exist_ok=True)
        os.makedirs("./jsonfiles/final_test_cases_jsons", exist_ok=True)
        user_story_path = (
            f"jsonfiles/user_stories_jsons/{user_story_id}_user_story.json"
        )
        validate_and_save_json(json_data, output_file=user_story_path)
        test_case_path = f"./jsonfiles/final_test_cases_jsons/{user_story_id}_final_testcases_output.json"
        validate_and_save_json(json_data, output_file=test_case_path)
        create_vector_azure_ada(user_story_id, context_content=context)
        sheets = export(test_case_path)
        return (user_story_path, sheets)
    except Exception as e:
        log.error(
            f"Error saving JSON and updating vector for {user_story_id}: {str(e)}"
        )
        return (None, None)


def update_user_story_ids(json_input):
    current_timestamp = datetime.now().strftime("%Y%m%d%H%M%S")
    for index, story in enumerate(json_input.get("user_stories", []), start=1):
        story["user_story_id"] = f"US_{current_timestamp}{index}"
        if "acceptance_criteria" not in story or not story.get("acceptance_criteria"):
            log.warning(
                f"User story {story.get('user_story_id', 'unknown')} missing acceptance_criteria, adding default"
            )
            if not story.get("acceptance_criteria"):
                story["acceptance_criteria"] = [
                    "The feature should work as expected",
                    "All validations should pass",
                    "User should be able to complete the workflow successfully",
                ]
        print(story["user_story_id"], "story")
    return json_input


def load_json_as_text(file_path):
    log.info("Started: load_json_as_text")
    try:
        if not os.path.isabs(file_path):
            backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            file_path = os.path.join(backend_dir, file_path)
        if not os.path.exists(file_path):
            log.error(f"Error: File not found: {file_path}")
            raise FileNotFoundError(f"Template file not found: {file_path}")
        with open(file_path, "r", encoding="utf-8") as file:
            data = json.load(file)
            json_as_text = json.dumps(data, indent=4)
            log.info("Completed: load_json_as_text")
            return json_as_text
    except FileNotFoundError as e:
        log.error(f"Error: File not found: {e}")
        raise
    except json.JSONDecodeError as e:
        log.error(f"Error: Failed to decode JSON: {e}")
        raise
    except Exception as e:
        log.error(f"Unexpected error: {e}")
        raise


def format_user_stories(json_data):

    def parse_user_stories(user_stories):
        text = ""
        for story in user_stories:
            text += f"Title: {story.get('title', 'No title provided')}\n"
            text += (
                f"Description: {story.get('description', 'No description provided')}\n"
            )
            text += "Acceptance Criteria:\n"
            for criterion in story.get("acceptance_criteria", []):
                text += f"  - {criterion}\n"
            if not story.get("acceptance_criteria"):
                text += "  - No acceptance criteria provided\n"
            text += "\n"
        return text.strip()

    if isinstance(json_data, str):
        try:
            json_data = json.loads(json_data)
        except json.JSONDecodeError:
            return "Error: Invalid JSON string provided"
    if not isinstance(json_data, dict) or "user_stories" not in json_data:
        return "Error: Invalid data structure. Expected a dictionary with a 'user_stories' key."
    return parse_user_stories(json_data["user_stories"])


def export(file):
    print("Input JSON file:", file)
    sheets = {}
    try:
        with open(file, "r") as file:
            data = json.load(file)
    except FileNotFoundError:
        log.error(f"JSON file not found: {file}")
        return sheets
    except json.JSONDecodeError as e:
        log.error(f"Invalid JSON in file {file}: {e}")
        return sheets
    if not isinstance(data, dict) or "user_stories" not in data:
        log.error(f"Invalid JSON structure in {file}: Missing 'user_stories' key")
        return sheets
    user_story_overview = []
    for user_story in data["user_stories"]:
        if not isinstance(user_story, dict):
            log.warning(f"Skipping invalid user story in {file}: {user_story}")
            continue
        user_story_overview.append(
            {
                "User Story ID": user_story.get("user_story_id", "N/A"),
                "Title": user_story.get("title", "N/A"),
                "Description": user_story.get("description", "N/A"),
                "Acceptance Criteria": user_story.get("acceptance_criteria", []),
            }
        )
        test_cases = flatten_test_cases(user_story)
        if test_cases:
            sheet_name = f"{user_story.get('user_story_id', 'Unknown')} - {user_story.get('title', 'Unknown')[:20]}"
            df = pd.DataFrame(test_cases)
            if not df.empty:
                sheets[sheet_name] = df
            else:
                log.warning(
                    f"Empty test case DataFrame for user story {user_story.get('user_story_id', 'Unknown')} in {file}"
                )
        else:
            log.info(
                f"No test cases found for user story {user_story.get('user_story_id', 'Unknown')} in {file}"
            )
    if user_story_overview:
        overview_df = pd.DataFrame(user_story_overview)
        if not overview_df.empty:
            sheets["User Stories Overview"] = overview_df
        else:
            log.warning(f"Empty user story overview DataFrame in {file}")
    else:
        log.info(f"No user stories found in {file}")
    print("Generated sheets:", {k: v.shape for (k, v) in sheets.items()})
    if not sheets:
        log.error(f"No valid sheets generated for {file}")
    return sheets


def flatten_test_cases(user_story):
    rows = []
    for test_case in user_story.get("test_cases", []):
        row = {
            "User Story ID": user_story["user_story_id"],
            "User Story Title": user_story["title"],
            "Test Case ID": test_case["test_case_id"],
            "Test Case Title": test_case["test_case_title"],
            "Test Case Description": test_case["test_case_description"],
            "Test Priority": test_case["test_priority"],
            "Test Type": test_case["test_type"],
            "Sub Type": test_case["sub_type"],
            "Preconditions": "; ".join(test_case.get("preconditions", [])),
            "Test Data": json.dumps(test_case.get("test_data", {})),
            "plain_steps": test_case.get("test_steps", {}).get("plain_english", []),
            "bdd_steps": test_case.get("test_steps", {}).get("bdd", []),
            "Expected Result": test_case["expected_result"],
            "Actual Result": test_case["actual_result"],
            "Status": test_case["status"],
        }
        rows.append(row)
    return rows


def format_test_cases_only(json_data):

    def parse_test_cases(user_stories):
        text = ""
        for story in user_stories:
            test_cases = story.get("test_cases", [])
            if not test_cases:
                text += f"No test cases found for user story: {story.get('title', 'Unknown')}  \n\n"
                continue
            for test_case in test_cases:
                try:
                    text += f"**Description:** {test_case.get('test_case_description', 'N/A')}  \n"
                    text += f"**Priority:** {test_case.get('test_priority', 'N/A')}  \n"
                    text += f"**Type:** {test_case.get('test_type', 'N/A')}  \n"
                    text += f"**Sub-Type:** {test_case.get('sub_type', 'N/A')}  \n"
                    text += "**Preconditions:**  \n"
                    preconditions = test_case.get("preconditions", [])
                    if isinstance(preconditions, list):
                        for precondition in preconditions:
                            text += f"- {precondition}  \n"
                    else:
                        text += f"- {preconditions}  \n"
                    text += (
                        f"**Test Data:**  \n{test_case.get('test_data', 'None')}  \n"
                    )
                    text += "**Test Steps:**  \n"
                    test_steps = test_case.get("test_steps", {})
                    if isinstance(test_steps, dict):
                        if "plain_english" in test_steps:
                            text += "**Plain English Steps:**  \n"
                            for i, step in enumerate(
                                test_steps["plain_english"], start=1
                            ):
                                text += f"{i}. {step}  \n"
                        if "bdd" in test_steps:
                            text += "**BDD Steps:**  \n"
                            for step in test_steps["bdd"]:
                                text += f"• {step}  \n"
                    elif isinstance(test_steps, list):
                        for i, step in enumerate(test_steps, start=1):
                            text += f"{i}. {step}  \n"
                    else:
                        text += f"{test_steps}  \n"
                    text += f"**Expected Result:**  \n{test_case.get('expected_result', 'N/A')}  \n"
                    text += f"**Actual Result:**  \n{test_case.get('actual_result', '(Pending)')}  \n"
                    text += f"**Status:**  \n{test_case.get('status', 'N/A')}  \n\n"
                except Exception as e:
                    text += f"Error formatting test case: {e}  \n\n"
        return text.strip()

    if isinstance(json_data, str):
        try:
            json_data = json.loads(json_data)
        except json.JSONDecodeError:
            return "Error: Invalid JSON string provided"
    if not isinstance(json_data, dict) or "user_stories" not in json_data:
        return "Error: Invalid data structure. Expected a dictionary with a 'user_stories' key."
    return parse_test_cases(json_data["user_stories"])


def extract_data_from_json(json_data, keys):
    json_data = json_data["user_stories"][0]
    "\n    Extracts data from a JSON object based on a list of keys.\n\n    Args:\n        json_data (dict): The JSON object to extract data from.\n        keys (list): A list of keys specifying the data to extract.\n\n    Returns:\n        dict: A dictionary containing the extracted data.\n    "
    if not isinstance(json_data, dict):
        raise ValueError("json_data must be a dictionary.")
    if not isinstance(keys, list):
        raise ValueError("keys must be a list.")
    extracted_data = {}
    for key in keys:
        extracted_data[key] = json_data.get(key, None)
    return extracted_data


def parse_unstructured_text(
    input_text: str, context_content: str, domain: str = None, sub_domain: str = None, consolidate_stories: bool = True
):
    if not input_text.strip():
        return {"error": "Input text is blank or null."}
    log.info("Started: parse_unstructured_text")
    if context_content:
        context_content = process_context_urls(context_content)
    user_story_format = load_json_as_text("templates/user_story_template.json")
    prompt = get_user_story_prompt(
        input_text, context_content, user_story_format, domain, sub_domain
    )
    log.info("="*80)
    log.info("[PROMPT LOGGING] Complete User Story prompt being sent to OpenAI:")
    log.info("="*80)
    try:
        from logger import _log_file_path
        if _log_file_path:
            with open(_log_file_path, "a", encoding="utf-8") as f:
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                f.write(f"[{timestamp}] [backend] [USER_STORY_PROMPT_CONTENT]\n")
                f.write(prompt)
                f.write("\n[END_USER_STORY_PROMPT_CONTENT]\n")
    except Exception as e:
        log.warning(f"Could not write user story prompt to log file: {e}")
    log.info("="*80)
    log.info(f"[PROMPT LOGGING] User Story prompt length: {len(prompt)} characters")
    log.info(f"[PROMPT LOGGING] Domain: {domain or 'None'}, Sub-Domain: {sub_domain or 'None'}")
    log.info("="*80)
    try:
        if openai.api_type == "azure":
            api_key, api_base, api_version = _get_azure_credentials()
            try:
                client = openai.AzureOpenAI(
                    api_key=api_key,
                    api_version=api_version,
                    azure_endpoint=api_base,
                )
                response = client.chat.completions.create(
                    model=_get_openai_engine(),
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
            except AttributeError:
                log.warning(
                    "AzureOpenAI not available, using legacy OpenAI configuration"
                )
                response = openai.ChatCompletion.create(
                    engine=_get_openai_engine(),
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
        else:
            try:
                client = openai.OpenAI(api_key=openai.api_key)
                response = client.chat.completions.create(
                    model="gpt-4-32k",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
            except AttributeError:
                log.warning(
                    "OpenAI client not available, using legacy OpenAI configuration"
                )
                response = openai.ChatCompletion.create(
                    model="gpt-4-32k",
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
        log.info("Completed: parse_unstructured_text")
        if hasattr(response, "choices"):
            content = response.choices[0].message.content.strip()
        else:
            content = response["choices"][0]["message"]["content"].strip()
        result = extract_json_from_text(content)
        if isinstance(result, dict) and "user_stories" in result:
            user_stories = result.get("user_stories", [])
            if consolidate_stories and len(user_stories) > 1:
                log.warning(
                    f"AI returned {len(user_stories)} user stories from single input. Consolidating into one user story."
                )
                primary_story = user_stories[0]
                all_acceptance_criteria = list(primary_story.get("acceptance_criteria", []))
                for additional_story in user_stories[1:]:
                    additional_criteria = additional_story.get("acceptance_criteria", [])
                    for criterion in additional_criteria:
                        if criterion not in all_acceptance_criteria:
                            all_acceptance_criteria.append(criterion)
                    additional_desc = additional_story.get("description", "")
                    if additional_desc and additional_desc not in primary_story.get("description", ""):
                        primary_story["description"] = f"{primary_story.get('description', '')} Additionally: {additional_desc}"
                primary_story["acceptance_criteria"] = all_acceptance_criteria
                result["user_stories"] = [primary_story]
                log.info(
                    f"Consolidated into 1 user story with {len(all_acceptance_criteria)} acceptance criteria"
                )
            elif not consolidate_stories and len(user_stories) > 1:
                log.info(
                    f"Keeping {len(user_stories)} separate user stories as requested (document upload mode)"
                )
            for story in result.get("user_stories", []):
                if "acceptance_criteria" not in story or not story.get(
                    "acceptance_criteria"
                ):
                    log.warning(
                        f"User story {story.get('user_story_id', story.get('title', 'unknown'))} missing acceptance_criteria after parsing"
                    )
                    if not story.get("acceptance_criteria"):
                        description = story.get("description", "")
                        if description and len(description) > 50:
                            story["acceptance_criteria"] = [
                                "The feature should work as expected based on the description",
                                "All validations should pass",
                                "User should be able to complete the workflow successfully",
                            ]
                        else:
                            story["acceptance_criteria"] = [
                                "The feature should work as expected",
                                "All validations should pass",
                                "User should be able to complete the workflow successfully",
                            ]
        return result
    except Exception as e:
        log.error(f"Error parsing text: {e}")
        return {"error": str(e)}


def generate_test_case_from_user_story(
    user_story_json,
    context_content,
    domain=None,
    sub_domain=None,
    test_config=None,
    apply_preset_per_story=False,
):
    log.info("Started: generate_test_case_from_user_story")
    user_stories = user_story_json.get("user_stories", [])
    if not user_stories:
        return user_story_json
    num_user_stories = len(user_stories)
    if apply_preset_per_story:
        log.info(
            f"Applying preset configuration separately to each of {num_user_stories} user stories"
        )
        total_num_test_cases = None
        test_cases_per_story = None
    elif test_config:
        total_num_test_cases = test_config.get("num_test_cases", 10)
        test_cases_per_story = (
            max(1, total_num_test_cases // num_user_stories)
            if num_user_stories > 0
            else total_num_test_cases
        )
        log.info(
            f"Distributing {total_num_test_cases} total test cases across {num_user_stories} user stories ({test_cases_per_story} per story)"
        )
    else:
        total_num_test_cases = 10
        test_cases_per_story = None
    total_generated = 0
    for story_idx, story in enumerate(user_stories):
        if (
            not apply_preset_per_story
            and test_config
            and (total_generated >= total_num_test_cases)
        ):
            log.info(
                f"Reached total test case limit of {total_num_test_cases}, stopping generation"
            )
            story["test_cases"] = []
            continue
        story["test_cases"] = []
        user_story_id = story.get("user_story_id")
        user_story_desc = story.get("description")
        acceptance_criteria = story.get("acceptance_criteria")
        if apply_preset_per_story:
            story_test_config = test_config
            log.info(
                f"Applying full preset config to user story {user_story_id}: {story_test_config}"
            )
        elif test_config and test_cases_per_story:
            remaining_needed = total_num_test_cases - total_generated
            remaining_stories = len(user_stories) - story_idx
            test_cases_for_this_story = min(
                test_cases_per_story,
                (
                    max(1, remaining_needed // remaining_stories)
                    if remaining_stories > 0
                    else remaining_needed
                ),
            )
            story_test_config = test_config.copy()
            story_test_config["num_test_cases"] = test_cases_for_this_story
        else:
            story_test_config = test_config
        log.info(f"Generating test cases for user story: {user_story_id}")
        comprehensive_test_cases = generate_comprehensive_test_cases_enhanced(
            user_story_id,
            user_story_desc,
            acceptance_criteria,
            context_content,
            domain,
            sub_domain,
            story_test_config,
        )
        log.info(
            f"Debug: comprehensive_test_cases type = {type(comprehensive_test_cases)}"
        )
        log.info(
            f"Debug: comprehensive_test_cases keys = {(list(comprehensive_test_cases.keys()) if isinstance(comprehensive_test_cases, dict) else 'Not a dict')}"
        )
        if not isinstance(comprehensive_test_cases, dict):
            log.error(
                "Error: Comprehensive test cases response is not a valid dictionary."
            )
            continue
        if "user_stories" in comprehensive_test_cases and isinstance(
            comprehensive_test_cases["user_stories"], list
        ):
            if (
                len(comprehensive_test_cases["user_stories"]) > 0
                and "test_cases" in comprehensive_test_cases["user_stories"][0]
            ):
                story_test_cases = comprehensive_test_cases["user_stories"][0][
                    "test_cases"
                ]
                if not apply_preset_per_story and (
                    test_config
                    and total_generated + len(story_test_cases) > total_num_test_cases
                ):
                    remaining = total_num_test_cases - total_generated
                    if remaining > 0:
                        story_test_cases = story_test_cases[:remaining]
                    else:
                        story_test_cases = []
                story["test_cases"] = story_test_cases
                total_generated += len(story_test_cases)
                if apply_preset_per_story:
                    log.info(
                        f"Generated {len(story_test_cases)} test cases for User Story ID {user_story_id} (Preset applied separately)"
                    )
                else:
                    log.info(
                        f"Generated {len(story_test_cases)} comprehensive test cases for User Story ID {user_story_id} (Total: {total_generated}/{(total_num_test_cases if test_config else 'N/A')})"
                    )
            else:
                log.warning(
                    f"Missing 'test_cases' key in response for User Story ID {user_story_id}"
                )
                log.info(f"Trying fallback test case generation for {user_story_id}")
                log.warning(
                    f"Failed to generate test cases for {user_story_id} and fallback is unavailable"
                )
                fallback_result = None
                if fallback_result and "user_stories" in fallback_result:
                    for fallback_story in fallback_result["user_stories"]:
                        if fallback_story.get("user_story_id") == user_story_id:
                            story["test_cases"] = fallback_story.get("test_cases", [])
                            log.info(
                                f"Fallback generated {len(story['test_cases'])} test cases for User Story ID {user_story_id}"
                            )
                            break
        else:
            log.warning(
                f"Missing 'user_stories' key in response for User Story ID {user_story_id}"
            )
            log.info(f"Trying fallback test case generation for {user_story_id}")
            log.warning(
                f"Failed to generate test cases for {user_story_id} and fallback is unavailable"
            )
            fallback_result = None
            if fallback_result and "user_stories" in fallback_result:
                for fallback_story in fallback_result["user_stories"]:
                    if fallback_story.get("user_story_id") == user_story_id:
                        story["test_cases"] = fallback_story.get("test_cases", [])
                        log.info(
                            f"Fallback generated {len(story['test_cases'])} test cases for User Story ID {user_story_id}"
                        )
                        break
    if not apply_preset_per_story and test_config:
        total_all_stories = sum(
            (len(story.get("test_cases", [])) for story in user_stories)
        )
        if total_all_stories > total_num_test_cases:
            log.warning(
                f"Total test cases ({total_all_stories}) exceeds limit ({total_num_test_cases}), truncating"
            )
            remaining = total_num_test_cases
            for story in user_stories:
                story_test_cases = story.get("test_cases", [])
                if remaining <= 0:
                    story["test_cases"] = []
                elif len(story_test_cases) > remaining:
                    story["test_cases"] = story_test_cases[:remaining]
                    remaining = 0
                else:
                    remaining -= len(story_test_cases)
        final_total = sum((len(story.get("test_cases", [])) for story in user_stories))
        log.info(
            f"Final total: {final_total} test cases generated (target was {total_num_test_cases})"
        )
    elif apply_preset_per_story:
        final_total = sum((len(story.get("test_cases", [])) for story in user_stories))
        log.info(
            f"Final total: {final_total} test cases generated with preset applied to each story separately"
        )
    total_test_cases = 0
    for story in user_story_json.get("user_stories", []):
        total_test_cases += len(story.get("test_cases", []))
    if total_test_cases == 0:
        log.warning(
            "No test cases generated with main method, trying minimal test case generation"
        )
        for story in user_story_json.get("user_stories", []):
            user_story_id = story.get("user_story_id")
            user_story_desc = story.get("description")
            acceptance_criteria = story.get("acceptance_criteria")
            if user_story_desc:
                minimal_test_cases = generate_minimal_test_cases(
                    user_story_id, user_story_desc, acceptance_criteria
                )
                if minimal_test_cases and "test_cases" in minimal_test_cases:
                    story["test_cases"] = minimal_test_cases["test_cases"]
                    log.info(
                        f"Generated {len(story['test_cases'])} minimal test cases for User Story ID {user_story_id}"
                    )
    return user_story_json


def generate_comprehensive_test_cases_enhanced(
    user_story_id,
    user_story_desc,
    acceptance_criteria,
    context_content,
    domain=None,
    sub_domain=None,
    test_config=None,
):
    log.info(f"Generating comprehensive test cases for user story: {user_story_id}")
    from utilities.prompts import get_domain_context

    domain_context = get_domain_context(domain, sub_domain)
    if domain:
        log.info(
            f"STRICT ENFORCEMENT: Domain '{domain}' will be strictly enforced in all test cases"
        )
        if sub_domain:
            log.info(
                f"STRICT ENFORCEMENT: Sub-domain '{sub_domain}' will be strictly enforced in all test cases"
            )
    else:
        log.info(
            "GENERIC MODE: No domain selected - will generate generic, domain-agnostic test cases"
        )
    if not isinstance(user_story_desc, str):
        user_story_desc = str(user_story_desc) if user_story_desc is not None else ""
    if not isinstance(acceptance_criteria, list):
        acceptance_criteria = [str(acceptance_criteria)] if acceptance_criteria else []
    all_test_cases = []
    if not test_config:
        test_config = {
            "num_test_cases": 10,
            "types": ["Functional", "UI/UX"],
            "sub_types": ["Positive", "Negative", "Edge Case"],
            "distribution": {
                "positive": 40,
                "negative": 30,
                "edge_case": 20,
                "boundary": 10,
            },
            "priority": {"high": 30, "medium": 50, "low": 20},
        }
    try:
        num_test_cases = test_config.get("num_test_cases", 10)
        log.info(f"STRICT ENFORCEMENT: Target test cases: {num_test_cases}")
        types_value = test_config.get("types", ["Functional"])
        if isinstance(types_value, str):
            selected_types = [t.strip() for t in types_value.split(",") if t.strip()]
        else:
            selected_types = (
                types_value if isinstance(types_value, list) else ["Functional"]
            )
        log.info(f"STRICT ENFORCEMENT: Allowed test types: {selected_types}")
        sub_types_value = test_config.get("sub_types", ["Positive", "Negative"])
        if isinstance(sub_types_value, str):
            selected_sub_types = [
                t.strip() for t in sub_types_value.split(",") if t.strip()
            ]
        else:
            selected_sub_types = (
                sub_types_value
                if isinstance(sub_types_value, list)
                else ["Positive", "Negative"]
            )
        log.info(f"STRICT ENFORCEMENT: Allowed sub types: {selected_sub_types}")
        distribution = test_config.get(
            "distribution",
            {"positive": 40, "negative": 30, "edge_case": 20, "boundary": 10},
        )
        priority_dist = test_config.get(
            "priority", {"high": 30, "medium": 50, "low": 20}
        )
        if acceptance_criteria and len(acceptance_criteria) > 0:
            test_cases_per_criterion = max(
                1, num_test_cases // len(acceptance_criteria)
            )
        else:
            test_cases_per_criterion = num_test_cases
            log.info(
                f"No acceptance criteria provided, will generate all {num_test_cases} test cases from user story description"
            )
            try:
                from utilities.prompts import get_parameterized_test_case_prompt

                test_case_template = load_json_as_text(
                    "templates/test_case_temp_new.json"
                )
                full_test_config = {
                    "num_test_cases": num_test_cases,
                    "types": selected_types,
                    "sub_types": selected_sub_types,
                    "distribution": distribution,
                    "priority": priority_dist,
                }
                prompt = get_parameterized_test_case_prompt(
                    user_story_desc=f"User Story ID: {user_story_id}\nUser Story Description: {user_story_desc}",
                    acceptance_criteria=[
                        "General functionality based on user story description"
                    ],
                    context_content=(
                        context_content
                        if context_content
                        else "No additional context provided"
                    ),
                    domain_context=(
                        domain_context
                        if domain_context
                        else "No specific domain selected"
                    ),
                    test_config=full_test_config,
                    test_case_template=test_case_template,
                )
                response = call_openai_with_retry(prompt)
                if response and hasattr(response, "choices") and response.choices:
                    content = response.choices[0].message.content
                    json_match = re.search("\\{.*\\}", content, re.DOTALL)
                    if json_match:
                        result = json.loads(json_match.group())
                        test_cases = result.get("test_cases", [])
                        for j, tc in enumerate(test_cases):
                            tc["test_case_id"] = f"TC_{user_story_id}_{j + 1:02d}"
                            tc["user_story_id"] = user_story_id
                            tc["status"] = "Pending"
                            tc["actual_result"] = ""
                            if tc.get("test_type") not in selected_types:
                                tc["test_type"] = selected_types[
                                    j % len(selected_types)
                                ]
                            if tc.get("sub_type") not in selected_sub_types:
                                tc["sub_type"] = selected_sub_types[
                                    j % len(selected_sub_types)
                                ]
                        all_test_cases.extend(test_cases)
                        log.info(
                            f"Generated {len(test_cases)} test cases from user story description"
                        )
            except Exception as e:
                log.error(
                    f"Error generating test cases without acceptance criteria: {e}"
                )
        
        MAX_CHUNK_SIZE = 5
        
        remaining_test_cases = num_test_cases - len(all_test_cases)
        
        if remaining_test_cases > 0 and acceptance_criteria and len(acceptance_criteria) > 0:
            log.info(f"CHUNKING: Starting chunked generation for {remaining_test_cases} test cases across {len(acceptance_criteria)} criteria")
            
            test_cases_per_criterion = max(1, remaining_test_cases // len(acceptance_criteria))
            
            for i, criterion in enumerate(acceptance_criteria):
                if len(all_test_cases) >= num_test_cases:
                    log.info(f"CHUNKING: Reached target of {num_test_cases} test cases, stopping generation")
                    break
                
                criterion_str = str(criterion) if criterion else ""
                from utilities.prompts import get_parameterized_test_case_prompt
                
                test_case_template = load_json_as_text("templates/test_case_temp_new.json")
                
                remaining_needed = num_test_cases - len(all_test_cases)
                remaining_criteria = len(acceptance_criteria) - i
                test_cases_for_this_criterion = min(
                    test_cases_per_criterion,
                    max(1, remaining_needed // remaining_criteria) if remaining_criteria > 0 else remaining_needed
                )
                
                chunks_for_criterion = []
                remaining_for_criterion = test_cases_for_this_criterion
                chunk_number = 1
                
                while remaining_for_criterion > 0:
                    chunk_size = min(MAX_CHUNK_SIZE, remaining_for_criterion)
                    chunks_for_criterion.append(chunk_size)
                    remaining_for_criterion -= chunk_size
                    chunk_number += 1
                
                log.info(f"CHUNKING: Criterion {i + 1} - generating {test_cases_for_this_criterion} test cases in {len(chunks_for_criterion)} chunk(s): {chunks_for_criterion}")
                
                criterion_test_cases = []
                
                for chunk_idx, chunk_size in enumerate(chunks_for_criterion):
                    if len(all_test_cases) + len(criterion_test_cases) >= num_test_cases:
                        log.info(f"CHUNKING: Reached target during chunk generation, stopping")
                        break
                    
                    chunk_test_config = {
                        "num_test_cases": chunk_size,
                        "types": selected_types,
                        "sub_types": selected_sub_types,
                        "distribution": distribution,
                        "priority": priority_dist,
                    }
                    
                    chunk_context = ""
                    if chunk_idx > 0 and criterion_test_cases:
                        existing_titles = [tc.get("test_case_title", "") for tc in criterion_test_cases[-5:]]  # Last 5 titles
                        chunk_context = f"\n\n[NOTE: Generate different test cases from these already created ones: {existing_titles}]"
                    
                    prompt = get_parameterized_test_case_prompt(
                        user_story_desc=f"User Story ID: {user_story_id}\nUser Story Description: {user_story_desc}\nAcceptance Criterion: {criterion_str}{chunk_context}",
                        acceptance_criteria=[criterion_str],
                        context_content=(
                            context_content
                            if context_content
                            else "No additional context provided"
                        ),
                        domain_context=(
                            domain_context if domain_context else "No specific domain selected"
                        ),
                        test_config=chunk_test_config,
                        test_case_template=test_case_template,
                    )
                    
                    log.info(f"CHUNKING: Generating chunk {chunk_idx + 1}/{len(chunks_for_criterion)} ({chunk_size} test cases) for criterion {i + 1}")
                    response = call_openai_with_retry(prompt)
                    
                    if response and hasattr(response, "choices") and response.choices:
                        content = response.choices[0].message.content
                        
                        from utilities.jsonHelper import extract_json_from_text as robust_extract_json
                        
                        try:
                            result = robust_extract_json(content)
                            chunk_test_cases = result.get("test_cases", [])
                            
                            if chunk_test_cases:
                                log.info(f"CHUNKING: Chunk {chunk_idx + 1} - parsed {len(chunk_test_cases)} test cases")
                            
                            if len(chunk_test_cases) > chunk_size:
                                chunk_test_cases = chunk_test_cases[:chunk_size]
                                log.warning(f"CHUNKING: Limiting chunk {chunk_idx + 1} to {chunk_size} test cases")
                            
                            for j, tc in enumerate(chunk_test_cases):
                                tc_type = tc.get("test_type", "").strip()
                                tc_sub_type = tc.get("sub_type", "").strip()
                                
                                matched_type = normalize_and_match_test_type(tc_type, selected_types)
                                if matched_type:
                                    tc["test_type"] = matched_type
                                elif selected_types:
                                    tc["test_type"] = selected_types[0]
                                
                                tc_sub_type_normalized = tc_sub_type.lower().replace(" ", "").replace("_", "").replace("-", "")
                                sub_type_matched = False
                                for allowed_sub_type in selected_sub_types:
                                    allowed_normalized = allowed_sub_type.lower().replace(" ", "").replace("_", "").replace("-", "")
                                    if (allowed_normalized in tc_sub_type_normalized or 
                                        tc_sub_type_normalized in allowed_normalized or
                                        (allowed_normalized == "edgecase" and tc_sub_type_normalized in ["edge", "edgecases"])):
                                        sub_type_mapping = {
                                            "positive": "Positive",
                                            "negative": "Negative",
                                            "edgecase": "Edge Case",
                                            "edgecases": "Edge Case",
                                            "boundary": "Boundary",
                                        }
                                        tc["sub_type"] = sub_type_mapping.get(allowed_normalized, allowed_sub_type)
                                        sub_type_matched = True
                                        break
                                if not sub_type_matched and selected_sub_types:
                                    tc["sub_type"] = selected_sub_types[j % len(selected_sub_types)]
                                
                                total_idx = len(criterion_test_cases) + j + 1
                                tc["test_case_id"] = f"TC_{user_story_id}_{i + 1}_{total_idx:02d}"
                                tc["user_story_id"] = user_story_id
                                tc["status"] = "Pending"
                                tc["actual_result"] = ""
                            
                            criterion_test_cases.extend(chunk_test_cases)
                            log.info(f"CHUNKING: Criterion {i + 1} progress: {len(criterion_test_cases)}/{test_cases_for_this_criterion} test cases")
                            
                        except (json.JSONDecodeError, ValueError) as e:
                            log.error(f"CHUNKING: Error parsing JSON for chunk {chunk_idx + 1} of criterion {i + 1}: {e}")
                            continue
                    else:
                        log.warning(f"CHUNKING: No response from API for chunk {chunk_idx + 1} of criterion {i + 1}")
                        continue
                
                if criterion_test_cases:
                    all_test_cases.extend(criterion_test_cases)
                    log.info(f"CHUNKING: Completed criterion {i + 1} - added {len(criterion_test_cases)} test cases (Total: {len(all_test_cases)}/{num_test_cases})")
                else:
                    log.warning(f"CHUNKING: No test cases generated for criterion {i + 1}")
        
        remaining_after_chunking = num_test_cases - len(all_test_cases)
        if remaining_after_chunking > 0:
            log.info(f"CHUNKING: After processing all criteria, still need {remaining_after_chunking} more test cases to reach target of {num_test_cases}")
            from utilities.prompts import get_parameterized_test_case_prompt
            test_case_template = load_json_as_text("templates/test_case_temp_new.json")
            
            while len(all_test_cases) < num_test_cases:
                remaining_needed = num_test_cases - len(all_test_cases)
                chunk_size = min(MAX_CHUNK_SIZE, remaining_needed)
                
                if chunk_size <= 0:
                    break
                
                chunk_test_config = {
                    "num_test_cases": chunk_size,
                    "types": selected_types,
                    "sub_types": selected_sub_types,
                    "distribution": distribution,
                    "priority": priority_dist,
                }
                
                existing_titles = [tc.get("test_case_title", "") for tc in all_test_cases[-10:]]
                chunk_context = f"\n\n[NOTE: Generate different test cases from these already created ones: {existing_titles}]" if existing_titles else ""
                
                all_criteria_str = "\n".join([f"- {str(c)}" for c in acceptance_criteria]) if acceptance_criteria else "General functionality based on user story description"
                
                prompt = get_parameterized_test_case_prompt(
                    user_story_desc=f"User Story ID: {user_story_id}\nUser Story Description: {user_story_desc}\nAcceptance Criteria:\n{all_criteria_str}{chunk_context}",
                    acceptance_criteria=acceptance_criteria if acceptance_criteria else ["General functionality based on user story description"],
                    context_content=(
                        context_content
                        if context_content
                        else "No additional context provided"
                    ),
                    domain_context=(
                        domain_context if domain_context else "No specific domain selected"
                    ),
                    test_config=chunk_test_config,
                    test_case_template=test_case_template,
                )
                
                log.info(f"CHUNKING: Generating additional {chunk_size} test cases to reach target (Current: {len(all_test_cases)}/{num_test_cases})")
                response = call_openai_with_retry(prompt)
                
                if response and hasattr(response, "choices") and response.choices:
                    content = response.choices[0].message.content
                    from utilities.jsonHelper import extract_json_from_text as robust_extract_json
                    
                    try:
                        result = robust_extract_json(content)
                        chunk_test_cases = result.get("test_cases", [])
                        
                        if chunk_test_cases:
                            if len(chunk_test_cases) > chunk_size:
                                chunk_test_cases = chunk_test_cases[:chunk_size]
                            
                            for j, tc in enumerate(chunk_test_cases):
                                tc_type = tc.get("test_type", "").strip()
                                tc_sub_type = tc.get("sub_type", "").strip()
                                
                                matched_type = normalize_and_match_test_type(tc_type, selected_types)
                                if matched_type:
                                    tc["test_type"] = matched_type
                                elif selected_types:
                                    tc["test_type"] = selected_types[0]
                                
                                tc_sub_type_normalized = tc_sub_type.lower().replace(" ", "").replace("_", "").replace("-", "")
                                sub_type_matched = False
                                for allowed_sub_type in selected_sub_types:
                                    allowed_normalized = allowed_sub_type.lower().replace(" ", "").replace("_", "").replace("-", "")
                                    if (allowed_normalized in tc_sub_type_normalized or 
                                        tc_sub_type_normalized in allowed_normalized or
                                        (allowed_normalized == "edgecase" and tc_sub_type_normalized in ["edge", "edgecases"])):
                                        sub_type_mapping = {
                                            "positive": "Positive",
                                            "negative": "Negative",
                                            "edgecase": "Edge Case",
                                            "edgecases": "Edge Case",
                                            "boundary": "Boundary",
                                        }
                                        tc["sub_type"] = sub_type_mapping.get(allowed_normalized, allowed_sub_type)
                                        sub_type_matched = True
                                        break
                                if not sub_type_matched and selected_sub_types:
                                    tc["sub_type"] = selected_sub_types[j % len(selected_sub_types)]
                                
                                total_idx = len(all_test_cases) + j + 1
                                tc["test_case_id"] = f"TC_{user_story_id}_{total_idx:02d}"
                                tc["user_story_id"] = user_story_id
                                tc["status"] = "Pending"
                                tc["actual_result"] = ""
                            
                            all_test_cases.extend(chunk_test_cases)
                            log.info(f"CHUNKING: Generated {len(chunk_test_cases)} additional test cases (Total: {len(all_test_cases)}/{num_test_cases})")
                        else:
                            log.warning(f"CHUNKING: No test cases returned in additional generation attempt")
                            break
                    except (json.JSONDecodeError, ValueError) as e:
                        log.error(f"CHUNKING: Error parsing JSON for additional test cases: {e}")
                        break
                else:
                    log.warning(f"CHUNKING: No response from API for additional test case generation")
                    break
        
        if len(all_test_cases) > num_test_cases:
            log.warning(
                f"Total test cases ({len(all_test_cases)}) exceeds limit ({num_test_cases}), truncating to {num_test_cases}"
            )
            all_test_cases = all_test_cases[:num_test_cases]
        invalid_count = 0
        for tc in all_test_cases:
            tc_type = tc.get("test_type", "").strip()
            tc_sub_type = tc.get("sub_type", "").strip()
            if tc_type not in selected_types:
                log.error(
                    f"VALIDATION FAILED: Test case {tc.get('test_case_id', 'unknown')} has invalid test_type '{tc_type}'. Allowed: {selected_types}"
                )
                invalid_count += 1
                tc["test_type"] = selected_types[0]
            normalized_sub = (
                tc_sub_type.lower().replace(" ", "").replace("_", "").replace("-", "")
            )
            allowed_normalized = [
                st.lower().replace(" ", "").replace("_", "").replace("-", "")
                for st in selected_sub_types
            ]
            if normalized_sub not in allowed_normalized:
                log.error(
                    f"VALIDATION FAILED: Test case {tc.get('test_case_id', 'unknown')} has invalid sub_type '{tc_sub_type}'. Allowed: {selected_sub_types}"
                )
                invalid_count += 1
                tc["sub_type"] = selected_sub_types[0]
        if invalid_count > 0:
            log.warning(
                f"VALIDATION: Corrected {invalid_count} test case(s) that did not match configuration"
            )
        if domain:
            domain_keywords = domain.lower().split()
            domain_found = False
            for tc in all_test_cases[:3]:
                tc_text = f"{tc.get('test_case_title', '')} {tc.get('test_case_description', '')} {tc.get('expected_result', '')}".lower()
                if any((keyword in tc_text for keyword in domain_keywords)):
                    domain_found = True
                    break
            if not domain_found:
                log.warning(
                    f"DOMAIN ENFORCEMENT: Domain '{domain}' may not be reflected in generated test cases. Review test case content."
                )
        if len(selected_types) > 1 and len(all_test_cases) > 0:
            type_counts = {t: 0 for t in selected_types}
            for tc in all_test_cases:
                tc_type = tc.get("test_type", "")
                if tc_type in type_counts:
                    type_counts[tc_type] += 1
            missing_types = [t for (t, count) in type_counts.items() if count == 0]
            if missing_types:
                log.warning(
                    f"TYPE DISTRIBUTION: Types {missing_types} are missing from generated test cases. Redistributing..."
                )
                fair_share = max(1, len(all_test_cases) // len(selected_types))
                over_represented = [
                    t for (t, count) in type_counts.items() if count > fair_share
                ]
                missing_idx = 0
                for tc in all_test_cases:
                    if missing_idx >= len(missing_types):
                        break
                    tc_type = tc.get("test_type", "")
                    if tc_type in over_represented and type_counts.get(tc_type, 0) > 1:
                        old_type = tc["test_type"]
                        new_type = missing_types[missing_idx]
                        tc["test_type"] = new_type
                        type_counts[old_type] -= 1
                        type_counts[new_type] = type_counts.get(new_type, 0) + 1
                        if old_type.lower() in tc.get("test_case_title", "").lower():
                            tc["test_case_title"] = tc["test_case_title"].replace(
                                old_type, new_type
                            )
                        log.info(
                            f"Redistributed test case {tc.get('test_case_id', 'unknown')} from '{old_type}' to '{new_type}'"
                        )
                        missing_idx += 1
                log.info(f"TYPE DISTRIBUTION after redistribution: {type_counts}")
        if len(selected_sub_types) > 1 and len(all_test_cases) > 0:

            def normalize_sub_type(st):
                return st.lower().replace(" ", "").replace("_", "").replace("-", "")

            sub_type_counts = {st: 0 for st in selected_sub_types}
            for tc in all_test_cases:
                tc_sub_type = tc.get("sub_type", "")
                tc_normalized = normalize_sub_type(tc_sub_type)
                for allowed_st in selected_sub_types:
                    if normalize_sub_type(allowed_st) == tc_normalized:
                        sub_type_counts[allowed_st] += 1
                        break
            missing_sub_types = [
                st for (st, count) in sub_type_counts.items() if count == 0
            ]
            if missing_sub_types:
                log.warning(
                    f"SUB-TYPE DISTRIBUTION: Sub-types {missing_sub_types} are missing from generated test cases. Redistributing..."
                )
                fair_share = max(1, len(all_test_cases) // len(selected_sub_types))
                over_represented = [
                    st for (st, count) in sub_type_counts.items() if count > fair_share
                ]
                missing_idx = 0
                for tc in all_test_cases:
                    if missing_idx >= len(missing_sub_types):
                        break
                    tc_sub_type = tc.get("sub_type", "")
                    tc_normalized = normalize_sub_type(tc_sub_type)
                    matched_over_rep = None
                    for orst in over_represented:
                        if (
                            normalize_sub_type(orst) == tc_normalized
                            and sub_type_counts.get(orst, 0) > 1
                        ):
                            matched_over_rep = orst
                            break
                    if matched_over_rep:
                        old_sub_type = tc["sub_type"]
                        new_sub_type = missing_sub_types[missing_idx]
                        tc["sub_type"] = new_sub_type
                        sub_type_counts[matched_over_rep] -= 1
                        sub_type_counts[new_sub_type] = (
                            sub_type_counts.get(new_sub_type, 0) + 1
                        )
                        log.info(
                            f"Redistributed test case {tc.get('test_case_id', 'unknown')} sub-type from '{old_sub_type}' to '{new_sub_type}'"
                        )
                        missing_idx += 1
                log.info(
                    f"SUB-TYPE DISTRIBUTION after redistribution: {sub_type_counts}"
                )
        if len(all_test_cases) > num_test_cases:
            all_test_cases = all_test_cases[:num_test_cases]
            log.warning(
                f"Total test cases ({len(all_test_cases)}) exceeds limit ({num_test_cases}), truncating to {num_test_cases}"
            )
        log.info(
            f"Generated {len(all_test_cases)} test cases (target was {num_test_cases}) for user story {user_story_id}"
        )
        log.info(
            f"STRICT ENFORCEMENT SUMMARY: {len(all_test_cases)} test cases, types: {selected_types}, sub_types: {selected_sub_types}, domain: {domain or 'None'}"
        )
        final_response = {
            "user_stories": [
                {
                    "user_story_id": user_story_id,
                    "title": user_story_desc,
                    "description": user_story_desc,
                    "acceptance_criteria": acceptance_criteria,
                    "test_cases": all_test_cases,
                }
            ]
        }
        return final_response
    except Exception as e:
        log.error(f"Error in generate_comprehensive_test_cases_enhanced: {e}")
        return {
            "user_stories": [
                {
                    "user_story_id": user_story_id,
                    "title": user_story_desc,
                    "description": user_story_desc,
                    "acceptance_criteria": acceptance_criteria,
                    "test_cases": all_test_cases,
                }
            ]
        }


def generate_minimal_test_cases(user_story_id, user_story_desc, acceptance_criteria):
    minimal_test_cases = [
        {
            "test_case_id": f"{user_story_id}_TC_001",
            "test_case_title": "Basic functionality verification",
            "test_case_description": "Basic test case for user story functionality",
            "test_priority": "High",
            "test_tag": "smoke",
            "test_type": "Functional",
            "sub_type": "positive",
            "preconditions": ["User is logged in", "System is accessible"],
            "test_data": {},
            "test_steps": {
                "plain_english": [
                    "Navigate to the application",
                    "Perform basic functionality",
                    "Verify expected behavior",
                ],
                "bdd": [
                    "Given the user is on the application",
                    "When the user performs basic functionality",
                    "Then the expected behavior should occur",
                ],
            },
            "expected_result": "Basic functionality should work as expected",
            "actual_result": "",
            "status": "Pending",
        }
    ]
    return {"test_cases": minimal_test_cases}


def fetch_document_from_azure_by_context(context_content):
    SEARCH_URL = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{INDEX_NAME}/docs/search?api-version=2024-07-01"
    HEADERS = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    try:
        search_payload = {
            "search": f"context_content eq '{context_content}'",
            "select": "content",
            "top": 1,
        }
        response = requests.post(SEARCH_URL, headers=HEADERS, json=search_payload)
        if response.status_code != 200:
            print(f"Failed to fetch data: {response.status_code}, {response.text}")
            return None
        results = response.json().get("value", [])
        if not results:
            print(f"No document found context conten: {context_content}")
            return None
        doc = results[0]
        content_data = json.loads(doc["content"])
        return content_data
    except Exception as e:
        print(f"Error fetching document: {e}")
        return None


def generate_test_cases_with_retry(
    user_story_id, user_story_desc, acceptance_criteria, context_content, max_retries=5
):
    template_path = "./logs/outputs/final_output.json"
    test_case_template = load_json_as_text(template_path)
    context = fetch_document_from_azure_by_context(context_content)
    if openai.api_type == "azure":
        try:
            api_key, api_base, api_version = _get_azure_credentials()
            client = openai.AzureOpenAI(
                api_key=api_key,
                api_version=api_version,
                azure_endpoint=api_base,
            )
        except AttributeError:
            log.warning("AzureOpenAI not available, using legacy OpenAI configuration")
            client = None
    else:
        try:
            api_key, _, _ = _get_azure_credentials()
            client = openai.OpenAI(api_key=api_key or openai.api_key)
        except AttributeError:
            log.warning(
                "OpenAI client not available, using legacy OpenAI configuration"
            )
            client = None
    all_test_cases = []
    for i, criterion in enumerate(acceptance_criteria):
        criterion_test_cases = []
        positive_prompt = f"\nGenerate 2-3 detailed positive test cases for the following acceptance criterion:\n\nUser Story: {user_story_desc}\nAcceptance Criterion: {criterion}\n\nFocus on:\n- Happy path scenarios\n- Valid user actions\n- Successful workflows\n- Proper data handling\n- UI interactions\n- Navigation flows\n- Search functionality\n- Filtering and sorting\n- CRUD operations\n\nGenerate test cases that cover:\n1. Admin configuration scenarios\n2. Buyer user navigation scenarios  \n3. Search and filtering scenarios\n4. Record management scenarios\n5. UI interaction scenarios\n6. Data validation scenarios\n7. Workflow completion scenarios\n8. Integration scenarios\n\nTemplate to follow:\n{test_case_template}\n\nReturn only valid JSON with test cases in the specified format.\n"
        try:
            response_positive = client.chat.completions.create(
                model=_get_openai_engine(),
                messages=[{"role": "user", "content": positive_prompt}],
                max_tokens=8000,
                temperature=0.2,
            )
            from utilities.jsonHelper import extract_json_from_text

            positive_cases = extract_json_from_text(
                response_positive.choices[0].message.content
            )
            if positive_cases and "user_stories" in positive_cases:
                criterion_test_cases.extend(
                    positive_cases["user_stories"][0].get("test_cases", [])
                )
        except Exception as e:
            log.error(f"Error generating positive test cases: {e}")
        negative_prompt = f"\nGenerate 2-3 detailed negative test cases for the following acceptance criterion:\n\nUser Story: {user_story_desc}\nAcceptance Criterion: {criterion}\n\nFocus on:\n- Invalid inputs\n- Error conditions\n- Permission violations\n- Missing required fields\n- Invalid data formats\n- Boundary conditions\n- Unauthorized access\n- System errors\n- Network failures\n\nGenerate test cases that cover:\n1. Invalid configuration scenarios\n2. Permission denied scenarios\n3. Invalid search queries\n4. Missing required settings\n5. Invalid navigation attempts\n6. Data validation failures\n7. System error scenarios\n8. Edge case failures\n\nTemplate to follow:\n{test_case_template}\n\nReturn only valid JSON with test cases in the specified format.\n"
        try:
            response_negative = client.chat.completions.create(
                model=_get_openai_engine(),
                messages=[{"role": "user", "content": negative_prompt}],
                max_tokens=8000,
                temperature=0.2,
            )
            negative_cases = extract_json_from_text(
                response_negative.choices[0].message.content
            )
            if negative_cases and "user_stories" in negative_cases:
                criterion_test_cases.extend(
                    negative_cases["user_stories"][0].get("test_cases", [])
                )
        except Exception as e:
            log.error(f"Error generating negative test cases: {e}")
        edge_prompt = f"\nGenerate 2-3 detailed edge case test cases for the following acceptance criterion:\n\nUser Story: {user_story_desc}\nAcceptance Criterion: {criterion}\n\nFocus on:\n- Boundary conditions\n- Large data sets\n- Concurrent operations\n- Performance scenarios\n- Memory constraints\n- Timeout scenarios\n- Empty states\n- Maximum limits\n- Special characters\n- Unicode handling\n\nGenerate test cases that cover:\n1. Large number of navigation items\n2. Concurrent user access\n3. Performance with large datasets\n4. Memory usage scenarios\n5. Timeout handling\n6. Empty configuration scenarios\n7. Maximum field limits\n8. Special character handling\n\nTemplate to follow:\n{test_case_template}\n\nReturn only valid JSON with test cases in the specified format.\n"
        try:
            response_edge = client.chat.completions.create(
                model=_get_openai_engine(),
                messages=[{"role": "user", "content": edge_prompt}],
                max_tokens=8000,
                temperature=0.2,
            )
            edge_cases = extract_json_from_text(
                response_edge.choices[0].message.content
            )
            if edge_cases and "user_stories" in edge_cases:
                criterion_test_cases.extend(
                    edge_cases["user_stories"][0].get("test_cases", [])
                )
        except Exception as e:
            log.error(f"Error generating edge test cases: {e}")
        security_prompt = f"\nGenerate 3-5 detailed security test cases for the following acceptance criterion:\n\nUser Story: {user_story_desc}\nAcceptance Criterion: {criterion}\n\nFocus on:\n- Authentication bypass\n- Authorization violations\n- Input validation\n- SQL injection\n- XSS attacks\n- CSRF protection\n- Data exposure\n- Session management\n- Access control\n\nGenerate test cases that cover:\n1. Unauthorized access attempts\n2. Input validation bypass\n3. Privilege escalation\n4. Data exposure scenarios\n5. Session hijacking attempts\n\nTemplate to follow:\n{test_case_template}\n\nReturn only valid JSON with test cases in the specified format.\n"
        try:
            response_security = client.chat.completions.create(
                model=_get_openai_engine(),
                messages=[{"role": "user", "content": security_prompt}],
                max_tokens=6000,
                temperature=0.2,
            )
            security_cases = extract_json_from_text(
                response_security.choices[0].message.content
            )
            if security_cases and "user_stories" in security_cases:
                criterion_test_cases.extend(
                    security_cases["user_stories"][0].get("test_cases", [])
                )
        except Exception as e:
            log.error(f"Error generating security test cases: {e}")
        all_test_cases.extend(criterion_test_cases)
    final_response = {
        "user_stories": [
            {
                "user_story_id": user_story_id,
                "title": user_story_desc,
                "description": user_story_desc,
                "acceptance_criteria": acceptance_criteria,
                "test_cases": all_test_cases,
            }
        ]
    }
    log.info(
        f"Generated {len(all_test_cases)} total test cases for user story {user_story_id}"
    )
    return final_response


def generate_exactly_10_test_cases(
    user_story_json, context_content, domain=None, sub_domain=None
):
    log.info("Generating exactly 10 test cases covering all criteria")
    test_config = {
        "num_test_cases": 10,
        "types": ["Functional", "UI/UX", "API"],
        "sub_types": ["Positive", "Negative", "Edge Case"],
        "distribution": {
            "positive": 40,
            "negative": 30,
            "edge_case": 20,
            "boundary": 10,
        },
        "priority": {"high": 30, "medium": 50, "low": 20},
    }
    return generate_test_cases_with_config(
        user_story_json, context_content, domain, sub_domain, test_config
    )


def paste_requirements(
    input_text,
    context_content,
    domain=None,
    sub_domain=None,
    test_config=None,
    model_type="openai",
    model_params=None,
):
    input_text = input_text.strip()
    log.info(
        f"Processing paste_requirements with domain: {domain}, sub_domain: {sub_domain}"
    )
    if model_type and model_params:
        model_name = model_params.get("model", model_params.get("model_id", "unknown"))
        log.info(
            f"[PASTE] REQUIREMENTS - USING MODEL: {model_type.upper()} - {model_name}"
        )
        print(
            f"[PASTE] REQUIREMENTS - USING MODEL: {model_type.upper()} - {model_name}"
        )
        log.info("[DEBUG] Paste Requirements Model Details:")
        log.info("[DEBUG] - Function: paste_requirements")
        log.info(f"[DEBUG] - Model Type: {model_type}")
        log.info(f"[DEBUG] - Model Name: {model_name}")
        log.info(f"[DEBUG] - Input Length: {len(input_text)} characters")
        log.info(
            f"[DEBUG] - Context Length: {(len(context_content) if context_content else 0)} characters"
        )
        print(
            f"[DEBUG] Paste requirements using {model_type.upper()} '{model_name}' for {len(input_text)} character input"
        )
    if test_config:
        log.info(
            f"Test configuration: {test_config.get('num_test_cases', 'default')} test cases"
        )
        log.info(f"Full test_config: {test_config}")
    user_story = parse_unstructured_text(
        input_text, context_content, domain, sub_domain
    )
    log.info("User story generated successfully")
    num_stories = (
        len(user_story.get("user_stories", [])) if isinstance(user_story, dict) else 0
    )
    log.info(f"PARSED {num_stories} user story(ies) from input text")
    user_story = update_user_story_ids(user_story)
    test_case = generate_test_case_from_user_story(
        user_story, context_content, domain, sub_domain, test_config
    )
    if isinstance(test_case, dict) and "user_stories" in test_case:
        total_tc = sum(
            (len(story.get("test_cases", [])) for story in test_case["user_stories"])
        )
        log.info(
            f"FINAL TEST CASE COUNT: {total_tc} (target was {(test_config.get('num_test_cases', 'N/A') if test_config else 'N/A')})"
        )
    log.info("Test cases generated successfully")
    validate_and_save_json(test_case)
    log.info("Test cases saved to JSON file")
    return (user_story, test_case, test_case)


def generate_only(
    input_text,
    context,
    domain=None,
    sub_domain=None,
    test_config=None,
    model_type="openai",
    model_params=None,
):
    log.info(
        f"Processing generate_only with domain: {domain}, sub_domain: {sub_domain}"
    )
    log.info(f"Using model: {model_type} with params: {model_params}")
    if test_config:
        log.info(
            f"Test configuration: {test_config.get('num_test_cases', 'default')} test cases"
        )
    (user_story, test_case, scenario) = paste_requirements(
        input_text, context, domain, sub_domain, test_config, model_type, model_params
    )
    log.info("User story and test cases generated")
    formatted_user_story = format_user_stories(user_story)
    log.info("User stories formatted")
    formatted_test_case = format_test_cases_only(test_case)
    log.info("Test cases formatted")
    unique_id = fetch_user_story_id(test_case)
    log.info(f"Generated unique ID: {unique_id}")
    user_story_path = f"jsonfiles/user_stories_jsons/{unique_id}_user_story.json"
    test_case_path = (
        f"./jsonfiles/final_test_cases_jsons/{unique_id}_final_testcases_output.json"
    )
    validate_and_save_json(user_story, user_story_path)
    validate_and_save_json(test_case, test_case_path)
    sheets = export(
        f"./jsonfiles/final_test_cases_jsons/{unique_id}_final_testcases_output.json"
    )
    return {
        "user_story": user_story,
        "test_case": test_case,
        "formatted_user_story": formatted_user_story,
        "formatted_test_case": formatted_test_case,
        "unique_id": unique_id,
        "user_story_json": json.dumps(user_story, indent=2),
        "test_case_json": json.dumps(test_case, indent=2),
        "sheets": sheets,
    }


def full_processing(input_text, context):
    (user_story, test_case, scenario) = paste_requirements(input_text, context)
    formatted_user_story = format_user_stories(user_story)
    formatted_test_case = format_test_cases_only(test_case)
    unique_id = fetch_user_story_id(test_case)
    user_story_path = f"jsonfiles/user_stories_jsons/{unique_id}_user_story.json"
    test_case_path = (
        f"./jsonfiles/final_test_cases_jsons/{unique_id}_final_testcases_output.json"
    )
    validate_and_save_json(user_story, user_story_path)
    validate_and_save_json(test_case, test_case_path)
    sheets = export(
        f"./jsonfiles/final_test_cases_jsons/{unique_id}_final_testcases_output.json"
    )
    create_vector_azure_ada(unique_id, context)
    return {
        "user_story": user_story,
        "test_case": test_case,
        "formatted_user_story": formatted_user_story,
        "formatted_test_case": formatted_test_case,
        "unique_id": unique_id,
        "user_story_json": json.dumps(user_story, indent=2),
        "test_case_json": json.dumps(test_case, indent=2),
        "sheets": sheets,
    }


def call_openai_with_retry(prompt, max_retries=5):
    delay = 15
    log.info("="*80)
    log.info("[PROMPT LOGGING] Complete prompt being sent to OpenAI:")
    log.info("="*80)
    try:
        from logger import _log_file_path
        if _log_file_path:
            with open(_log_file_path, "a", encoding="utf-8") as f:
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                f.write(f"[{timestamp}] [backend] [PROMPT_CONTENT]\n")
                f.write(prompt)
                f.write("\n[END_PROMPT_CONTENT]\n")
    except Exception as e:
        log.warning(f"Could not write prompt to log file: {e}")
    log.info("="*80)
    log.info(f"[PROMPT LOGGING] Prompt length: {len(prompt)} characters")
    log.info("="*80)
    for attempt in range(max_retries):
        try:
            if openai.api_type == "azure":
                api_key, api_base, api_version = _get_azure_credentials()
                try:
                    client = openai.AzureOpenAI(
                        api_key=api_key,
                        api_version=api_version,
                        azure_endpoint=api_base,
                        max_retries=0,
                    )
                    response = client.chat.completions.create(
                        model=_get_openai_engine(),
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=3000,
                        temperature=0.5,
                    )
                except AttributeError:
                    log.warning(
                        "AzureOpenAI not available, using legacy OpenAI configuration"
                    )
                    response = openai.ChatCompletion.create(
                        engine=_get_openai_engine(),
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=3000,
                        temperature=0.5,
                    )
            else:
                try:
                    client = openai.OpenAI(api_key=openai.api_key, max_retries=0)
                    response = client.chat.completions.create(
                        model="gpt-4-32k",
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=3000,
                        temperature=0.5,
                    )
                except AttributeError:
                    log.warning(
                        "OpenAI client not available, using legacy OpenAI configuration"
                    )
                    response = openai.ChatCompletion.create(
                        model="gpt-4-32k",
                        messages=[{"role": "user", "content": prompt}],
                        max_tokens=3000,
                        temperature=0.5,
                    )
            return response
        except Exception as e:
            if "rate limit" in str(e).lower() or "429" in str(e):
                if attempt < max_retries - 1:
                    log.warning(
                        f"Rate limit exceeded. Retrying in {delay} seconds... (Attempt {attempt + 1}/{max_retries})"
                    )
                    time.sleep(delay)
                    delay = min(delay * 2, 120)
                    continue
                else:
                    raise Exception(
                        f"Rate limit exceeded after {max_retries} attempts. Try again later."
                    )
            else:
                raise e
    raise Exception("Max retries exceeded. Try again later.")


def get_model_config_for_current_module(
    module_name: str = "test_case_generation",
) -> tuple:
    try:
        module_config = SYSTEM_SETTINGS["module_models"]
        model_type = module_config.get("type", "openai")
        model_params = module_config.get("params", {})
        return (model_type, model_params)
    except Exception as e:
        log.warning(f"Error getting module config for {module_name}: {e}")
        default_config = SYSTEM_SETTINGS["default_model"]
        fallback_type = default_config.get("type", "openai")
        fallback_params = default_config.get("params", {})
        log.info("[DEBUG] Fallback to Default Model:")
        log.info(f"[DEBUG] - Module: {module_name}")
        log.info(f"[DEBUG] - Fallback Type: {fallback_type}")
        log.info(
            f"[DEBUG] - Fallback Name: {fallback_params.get('model', fallback_params.get('model_id', 'unknown'))}"
        )
        print(
            f"[DEBUG] Fallback to default {fallback_type.upper()} for module '{module_name}'"
        )
        return (fallback_type, fallback_params)


def call_ai_model_with_retry(prompt, model_type="openai", max_retries=5, **kwargs):
    delay = 15
    model_name = kwargs.get("model_id", kwargs.get("model", "unknown"))
    log.info("="*80)
    log.info(f"[PROMPT LOGGING] Complete prompt being sent to {model_type.upper()} (Model: {model_name}):")
    log.info("="*80)
    try:
        from logger import _log_file_path
        if _log_file_path:
            with open(_log_file_path, "a", encoding="utf-8") as f:
                from datetime import datetime
                timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
                f.write(f"[{timestamp}] [backend] [AI_MODEL_PROMPT_CONTENT] Model: {model_type.upper()} - {model_name}\n")
                f.write(prompt)
                f.write("\n[END_AI_MODEL_PROMPT_CONTENT]\n")
    except Exception as e:
        log.warning(f"Could not write AI model prompt to log file: {e}")
    log.info("="*80)
    log.info(f"[PROMPT LOGGING] Prompt length: {len(prompt)} characters")
    log.info(f"[PROMPT LOGGING] Model type: {model_type}, Model name: {model_name}")
    log.info("="*80)
    for attempt in range(max_retries):
        try:
            if model_type.lower() == "claude":
                region_name = kwargs.get("region_name", "ap-south-1")
                model_id = kwargs.get("model_id", None)
                claude_connector = get_claude_connector(
                    region_name=region_name, model_id=model_id
                )
                response_text = claude_connector.generate_response(
                    prompt=prompt,
                    max_tokens=kwargs.get("max_tokens", 3000),
                    temperature=kwargs.get("temperature", 0.5),
                )
                if response_text:

                    class MockResponse:

                        def __init__(self, content):
                            self.choices = [MockChoice(content)]

                    class MockChoice:

                        def __init__(self, content):
                            self.message = MockMessage(content)

                    class MockMessage:

                        def __init__(self, content):
                            self.content = content

                    log.info(
                        f"[SUCCESS] CLAUDE MODEL RESPONSE RECEIVED: {len(response_text)} characters"
                    )
                    print(
                        f"[SUCCESS] CLAUDE MODEL RESPONSE RECEIVED: {len(response_text)} characters"
                    )
                    log.info("[DEBUG] Claude Response Details:")
                    log.info(
                        f"[DEBUG] - Response Length: {len(response_text)} characters"
                    )
                    log.info(f"[DEBUG] - Model Used: {model_name}")
                    log.info(f"[DEBUG] - Region: {kwargs.get('region_name', 'N/A')}")
                    print(
                        f"[DEBUG] Claude '{model_name}' returned {len(response_text)} characters"
                    )
                    return MockResponse(response_text)
                else:
                    raise Exception("Claude returned empty response")
            else:
                return call_openai_with_retry(prompt, max_retries)
        except Exception as e:
            error_message = str(e)
            log.warning(f"AI model call attempt {attempt + 1} failed: {error_message}")
            if "rate limit" in error_message.lower() or "429" in error_message:
                if attempt < max_retries - 1:
                    log.info(f"Rate limit hit, waiting {delay} seconds before retry...")
                    time.sleep(delay)
                    delay *= 2
                else:
                    log.error("Max retries reached for rate limit")
                    raise e
            elif (
                "timeout" in error_message.lower()
                or "connection" in error_message.lower()
            ):
                if attempt < max_retries - 1:
                    log.info(
                        f"Connection issue, waiting {delay} seconds before retry..."
                    )
                    time.sleep(delay)
                    delay *= 1.5
                else:
                    log.error("Max retries reached for connection issues")
                    raise e
            else:
                log.error(f"Non-retryable error: {error_message}")
                raise e
    return None


def validate_test_cases(test_cases):
    required_fields = [
        "test_case_title",
        "test_case_description",
        "test_priority",
        "test_type",
        "test_steps",
        "expected_result",
    ]
    if not isinstance(test_cases, list) or len(test_cases) == 0:
        return False
    for test_case in test_cases:
        if not all((field in test_case for field in required_fields)):
            return False
    return True


def normalize_and_match_test_type(tc_type, allowed_types):
    if not tc_type or not allowed_types:
        return None
    tc_type_normalized = (
        tc_type.lower()
        .replace(" ", "")
        .replace("-", "")
        .replace("/", "")
        .replace("_", "")
    )
    for allowed_type in allowed_types:
        allowed_normalized = (
            allowed_type.lower()
            .replace(" ", "")
            .replace("-", "")
            .replace("/", "")
            .replace("_", "")
        )
        if (
            allowed_normalized == tc_type_normalized
            or allowed_normalized in tc_type_normalized
            or tc_type_normalized in allowed_normalized
        ):
            return allowed_type
        if allowed_normalized == "uiux":
            uiux_variants = ["ui", "ux", "uiux", "userexperience", "userinterface"]
            if any(
                (
                    variant == tc_type_normalized or variant in tc_type_normalized
                    for variant in uiux_variants
                )
            ):
                return "UI/UX"
        if allowed_normalized == "api":
            api_variants = ["api", "restapi", "webapi"]
            if any(
                (
                    variant == tc_type_normalized or variant in tc_type_normalized
                    for variant in api_variants
                )
            ):
                return "API"
    return None


def validate_and_fix_test_case_structure(test_case, user_story_id, test_case_number, jira_settings=None):
    if jira_settings is None:
        jira_settings = {}
    timestamp = (
        user_story_id.replace("US_", "")
        if user_story_id.startswith("US_")
        else user_story_id
    )
    fixed_test_case = {
        "test_case_id": f"TC_US_{timestamp}_{test_case_number}",
        "user_story_id": user_story_id,
        "test_case_title": test_case.get(
            "test_case_title", test_case.get("title", f"Test Case {test_case_number}")
        ),
        "test_case_description": test_case.get(
            "test_case_description", test_case.get("description", "")
        ),
        "test_priority": test_case.get("test_priority", jira_settings.get("test_priority")),
        "test_tag": test_case.get("test_tag", jira_settings.get("test_tag")),
        "test_type": test_case.get("test_type", jira_settings.get("test_type")),
        "sub_type": test_case.get("sub_type", jira_settings.get("sub_type")),
        "preconditions": test_case.get("preconditions", []),
        "test_data": test_case.get("test_data", {}),
        "expected_result": test_case.get("expected_result") or test_case.get("Expected Result") or test_case.get("expectedResult") or "",
        "actual_result": test_case.get("actual_result", ""),
        "status": test_case.get("status", jira_settings.get("status")),
    }
    if len(fixed_test_case["test_case_description"]) < 50:
        default_description_template = jira_settings.get("default_description_template")
        if default_description_template:
            fixed_test_case["test_case_description"] = default_description_template.format(test_case_title=fixed_test_case['test_case_title'].lower())
        else:
            fixed_test_case["test_case_description"] = ""
    current_title = fixed_test_case["test_case_title"]
    current_description = fixed_test_case["test_case_description"]
    generic_titles = jira_settings.get("generic_titles", ["test case", "test", "verify", "check", "validate"])
    if (
        any((generic in current_title.lower() for generic in generic_titles))
        and len(current_title) < 30
    ):
        description_lower = current_description.lower()
        if "login" in description_lower and "successfully" in description_lower:
            fixed_test_case["test_case_title"] = (
                "Verify successful user login functionality"
            )
        elif "login" in description_lower:
            fixed_test_case["test_case_title"] = "Verify user login functionality"
        elif "password reset" in description_lower or (
            "password" in description_lower and "reset" in description_lower
        ):
            fixed_test_case["test_case_title"] = "Verify password reset functionality"
        elif "password" in description_lower:
            fixed_test_case["test_case_title"] = "Verify password functionality"
        elif "email" in description_lower and (
            "invalid" in description_lower or "error" in description_lower
        ):
            fixed_test_case["test_case_title"] = (
                "Verify error handling for invalid email inputs"
            )
        elif "email" in description_lower:
            fixed_test_case["test_case_title"] = "Verify email functionality"
        elif "api" in description_lower and (
            "response" in description_lower or "status" in description_lower
        ):
            fixed_test_case["test_case_title"] = "Verify API response and status codes"
        elif "api" in description_lower:
            fixed_test_case["test_case_title"] = "Verify API functionality"
        elif "error handling" in description_lower or (
            "error" in description_lower and "invalid" in description_lower
        ):
            fixed_test_case["test_case_title"] = (
                "Verify error handling for invalid inputs"
            )
        elif "error" in description_lower:
            fixed_test_case["test_case_title"] = "Verify error handling functionality"
        elif "success" in description_lower and "valid" in description_lower:
            fixed_test_case["test_case_title"] = (
                "Verify successful operation with valid inputs"
            )
        elif "success" in description_lower:
            fixed_test_case["test_case_title"] = "Verify successful operation"
        elif "security" in description_lower:
            fixed_test_case["test_case_title"] = (
                "Verify security measures and validations"
            )
        elif "performance" in description_lower:
            fixed_test_case["test_case_title"] = "Verify performance and response times"
        elif "accessibility" in description_lower:
            fixed_test_case["test_case_title"] = (
                "Verify accessibility and usability features"
            )
        elif "visibility" in description_lower or "visible" in description_lower:
            fixed_test_case["test_case_title"] = "Verify element visibility and display"
        elif "navigation" in description_lower or "navigate" in description_lower:
            fixed_test_case["test_case_title"] = "Verify navigation functionality"
        elif "confirmation" in description_lower:
            fixed_test_case["test_case_title"] = "Verify confirmation functionality"
        else:
            words = current_description.split()
            stop_words = jira_settings.get("stop_words", [
                "this",
                "test",
                "case",
                "verify",
                "that",
                "should",
                "with",
                "and",
                "the",
                "for",
                "are",
                "not",
                "has",
                "can",
                "will",
                "may",
                "all",
                "any",
                "each",
                "from",
                "into",
                "during",
                "until",
                "against",
                "among",
                "throughout",
                "despite",
                "towards",
                "upon",
                "using",
                "their",
                "when",
                "then",
                "given",
                "user",
                "system",
                "page",
                "link",
                "button",
                "form",
                "field",
                "data",
                "input",
                "output",
                "result",
                "message",
                "display",
                "show",
                "hide",
                "click",
                "enter",
                "submit",
                "save",
                "load",
                "open",
                "close",
            ])
            meaningful_words = [
                word
                for word in words
                if len(word) > 3
                and word.lower() not in stop_words
            ]
            if meaningful_words:
                title_words = meaningful_words[:4]
                fixed_test_case["test_case_title"] = (
                    f"Verify {' '.join(title_words).title()} functionality"
                )
    title_prefix = jira_settings.get("title_prefix", "Verify")
    if title_prefix and not fixed_test_case["test_case_title"].lower().startswith(title_prefix.lower()):
        fixed_test_case["test_case_title"] = (
            f"{title_prefix} {fixed_test_case['test_case_title']}"
        )
    if (
        not fixed_test_case["preconditions"]
        or len(fixed_test_case["preconditions"]) < 1
    ):
        default_preconditions = jira_settings.get("default_preconditions")
        if default_preconditions:
            fixed_test_case["preconditions"] = default_preconditions if isinstance(default_preconditions, list) else [default_preconditions]
        else:
            fixed_test_case["preconditions"] = []
    if not fixed_test_case["test_data"]:
        default_test_data = jira_settings.get("default_test_data")
        if default_test_data:
            fixed_test_case["test_data"] = default_test_data if isinstance(default_test_data, dict) else {}
        else:
            fixed_test_case["test_data"] = {}
    test_steps = test_case.get("test_steps", {})
    if isinstance(test_steps, list):
        fixed_test_case["test_steps"] = {
            "plain_english": test_steps,
            "bdd": [f"Given {step}" for step in test_steps[:1]]
            + [f"When {step}" for step in test_steps[1:2]]
            + [f"Then {step}" for step in test_steps[2:]],
        }
    elif isinstance(test_steps, dict):
        if "plain_english" not in test_steps:
            test_steps["plain_english"] = []
        if "bdd" not in test_steps:
            test_steps["bdd"] = []
        fixed_test_case["test_steps"] = test_steps
    else:
        fixed_test_case["test_steps"] = {"plain_english": [], "bdd": []}
    if (
        not fixed_test_case["test_steps"]["plain_english"]
        or len(fixed_test_case["test_steps"]["plain_english"]) < 2
    ):
        default_plain_english_steps = jira_settings.get("default_plain_english_steps")
        if default_plain_english_steps:
            fixed_test_case["test_steps"]["plain_english"] = default_plain_english_steps if isinstance(default_plain_english_steps, list) else []
        else:
            fixed_test_case["test_steps"]["plain_english"] = []
    if (
        not fixed_test_case["test_steps"]["bdd"]
        or len(fixed_test_case["test_steps"]["bdd"]) < 3
    ):
        default_bdd_steps = jira_settings.get("default_bdd_steps")
        if default_bdd_steps:
            fixed_test_case["test_steps"]["bdd"] = default_bdd_steps if isinstance(default_bdd_steps, list) else []
        else:
            fixed_test_case["test_steps"]["bdd"] = []
    if not isinstance(fixed_test_case["preconditions"], list):
        fixed_test_case["preconditions"] = (
            [fixed_test_case["preconditions"]]
            if fixed_test_case["preconditions"]
            else []
        )
    if not isinstance(fixed_test_case["test_data"], dict):
        fixed_test_case["test_data"] = {}
    if not fixed_test_case["expected_result"] or len(str(fixed_test_case["expected_result"]).strip()) < 3:
        default_expected_result = jira_settings.get("default_expected_result")
        if default_expected_result:
            fixed_test_case["expected_result"] = default_expected_result
        else:
            fixed_test_case["expected_result"] = ""
    return fixed_test_case


def generate_embeddings(text):
    try:
        if openai.api_type == "azure":
            try:
                api_key, api_base, api_version = _get_azure_credentials()
                client = openai.AzureOpenAI(
                    api_key=api_key,
                    api_version=api_version,
                    azure_endpoint=api_base,
                )
                response = client.embeddings.create(input=text, model=EMBEDDING_MODEL)
            except AttributeError:
                log.warning(
                    "AzureOpenAI not available, using legacy OpenAI configuration"
                )
                response = openai.Embedding.create(input=text, model=EMBEDDING_MODEL)
        else:
            try:
                api_key, _, _ = _get_azure_credentials()
                client = openai.OpenAI(api_key=api_key or openai.api_key)
                response = client.embeddings.create(
                    input=text, model="text-embedding-ada-002"
                )
            except AttributeError:
                log.warning(
                    "OpenAI client not available, using legacy OpenAI configuration"
                )
                response = openai.Embedding.create(
                    input=text, model="text-embedding-ada-002"
                )
        if hasattr(response, "data"):
            return response.data[0].embedding
        else:
            return response["data"][0]["embedding"]
    except Exception as e:
        error_msg = str(e).lower()
        if "invalid request" in error_msg or "bad request" in error_msg:
            print(f"InvalidRequestError: {e}")
        elif "openai" in error_msg or "api" in error_msg:
            print(f"OpenAI Error: {e}")
        else:
            print(f"Unexpected error: {e}")


def create_search_index():
    url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{INDEX_NAME}?api-version=2024-07-01"
    headers = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    index_schema = {
        "name": INDEX_NAME,
        "fields": [
            {"name": "id", "type": "Edm.String", "key": True, "filterable": True},
            {"name": "content", "type": "Edm.String"},
            {
                "name": "vector",
                "type": "Collection(Edm.Single)",
                "dimensions": 1536,
                "vectorSearchProfile": "default-profile",
            },
        ],
        "vectorSearch": {
            "algorithms": [
                {
                    "name": "default-config",
                    "kind": "hnsw",
                    "hnswParameters": {
                        "metric": "cosine",
                        "m": 4,
                        "efConstruction": 400,
                        "efSearch": 500,
                    },
                }
            ],
            "profiles": [{"name": "default-profile", "algorithm": "default-config"}],
            "vectorizers": [],
            "compressions": [],
        },
    }
    response = requests.put(url, headers=headers, json=index_schema)
    if response.status_code == 201:
        print("Index created successfully.")
    else:
        print(f"Failed to create index: {response.status_code}, {response.text}")


def insert_data_to_index(data):
    url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{INDEX_NAME}/docs/index?api-version=2024-07-01"
    headers = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    documents = []
    for item in data:
        if not item.get("id") or not isinstance(item["id"], str):
            print(f"Skipping item with invalid ID: {item}")
            continue
        embedding = generate_embeddings(item["text"])
        if not embedding or not isinstance(embedding, list):
            print(
                f"Skipping item with missing or invalid embedding for ID: {item['id']}"
            )
            continue
        if len(embedding) != 1536:
            print(
                f"Skipping item with incorrect embedding dimensions for ID: {item['id']}"
            )
            continue
        created_date = datetime.now(timezone.utc).isoformat()
        updated_date = datetime.now(timezone.utc).isoformat()
        documents.append(
            {
                "@search.action": "upload",
                "id": str(item["id"]),
                "content": item["text"],
                "vector": embedding,
                "createdDate": created_date,
                "updatedDate": updated_date,
            }
        )
    print("Payload being sent to Azure Cognitive Search:")
    print(json.dumps({"value": documents}, indent=2))
    if documents:
        response = requests.post(url, headers=headers, json={"value": documents})
        print(f"Response Status Code: {response.status_code}")
        print(f"Response Text: {response.text}")
        if response.status_code == 200:
            print("Data inserted successfully.")
        else:
            print(f"Failed to insert data: {response.status_code}, {response.text}")
    else:
        print("No valid documents to upload.")


def similarity_search(query, top_k=3):
    query_embedding = generate_embeddings(query)
    url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{INDEX_NAME}/docs/search?api-version=2023-07-01-Preview"
    headers = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    search_payload = {
        "vector": {"value": query_embedding, "fields": "vector", "k": top_k}
    }
    response = requests.post(url, headers=headers, json=search_payload)
    if response.status_code == 200:
        print("Search passed")
        results = response.json()
        return results.get("value", [])
    else:
        print(f"Search failed: {response.status_code}, {response.text}")
        return []


def create_vector_azure_ada(unique_id, context_content):
    print("Processing unique_id from create_vector_azure_ada:", unique_id)
    headers = {"Content-Type": "application/json", "api-key": AZURE_API_KEY}
    embedding_url = f"{AZURE_ENDPOINT}/openai/deployments/{EMBEDDING_MODEL}/embeddings?api-version=2023-03-15-preview"
    search_headers = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    search_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{INDEX_NAME}/docs/index?api-version=2024-07-01"
    print("i reached here 1")
    
    backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    relative_path = os.path.join(
        backend_dir, "jsonfiles", "final_test_cases_jsons", f"{unique_id}_final_testcases_output.json"
    )
    
    with open(relative_path, "r") as json_file:
        new_updated_data = json.load(json_file)
    print("i reached here 2")
    data_to_embed = []
    for story in new_updated_data["user_stories"]:
        combined_text = f"{story['title']} {story['description']} " + " ".join(
            story["acceptance_criteria"]
        )
        metadata = {}
        for key, value in story.items():
            if isinstance(value, (list, dict)):
                metadata[key] = json.dumps(value)
            else:
                metadata[key] = value
        metadata["combined_text"] = combined_text
        metadata["context_content"] = f"{context_content}"
        data_to_embed.append(
            {
                "user_story_id": story["user_story_id"],
                "text": combined_text,
                "metadata": metadata,
            }
        )
    texts = [d["text"] for d in data_to_embed]
    embeddings = []
    batch_size = 16
    for i in range(0, len(texts), batch_size):
        batch_texts = texts[i : i + batch_size]
        response = requests.post(
            embedding_url, headers=headers, json={"input": batch_texts}
        )
        if response.status_code == 200:
            batch_embeddings = [item["embedding"] for item in response.json()["data"]]
            embeddings.extend(batch_embeddings)
        else:
            print(
                f"Failed to generate embeddings for batch {i // batch_size + 1}. Response: {response.text}"
            )
            log.warning(f"Embedding generation failed, skipping Azure Search indexing")
            return
    created_date = datetime.now(timezone.utc).isoformat()
    updated_date = datetime.now(timezone.utc).isoformat()
    
    MAX_CONTENT_LENGTH = 30000
    
    records = []
    for d, e in zip(data_to_embed, embeddings):
        content_str = json.dumps(d["metadata"])
        
        if len(content_str) > MAX_CONTENT_LENGTH:
            log.warning(f"Content too large ({len(content_str)} chars), truncating to {MAX_CONTENT_LENGTH} chars for Azure Search")
            truncated_metadata = {
                "user_story_id": d["metadata"].get("user_story_id", ""),
                "title": d["metadata"].get("title", "")[:500],
                "description": d["metadata"].get("description", "")[:1000],
                "combined_text": d["metadata"].get("combined_text", "")[:2000],
                "test_cases_count": len(d["metadata"].get("test_cases", [])) if isinstance(d["metadata"].get("test_cases"), list) else "N/A",
                "truncated": True
            }
            content_str = json.dumps(truncated_metadata)
        
        records.append(
            {
                "@search.action": "upload",
                "id": d["user_story_id"],
                "content": content_str,
                "vector": e,
                "createdDate": created_date,
                "updatedDate": updated_date,
            }
        )
    payload = {"value": records}
    
    try:
        response = requests.post(search_url, headers=search_headers, json=payload)
        if response.status_code == 200:
            print(
                f"Successfully indexed {len(records)} vectors into Azure Cognitive Search."
            )
        else:
            log.warning(f"Azure Search indexing failed (non-fatal): {response.status_code}, {response.text}")
            print(f"Warning: Azure Search indexing failed (continuing anyway): {response.status_code}")
    except Exception as index_error:
        log.warning(f"Azure Search indexing error (non-fatal): {index_error}")
        print(f"Warning: Azure Search indexing error (continuing anyway): {index_error}")


def normalize_id_format(user_story_id, test_case_id, test_case_index=None):
    import re

    timestamp = None
    tc_number = None
    if test_case_id and test_case_id.startswith("TC_US_"):
        parts = test_case_id.split("_")
        if len(parts) >= 3:
            timestamp = parts[2]
            if len(parts) >= 5:
                tc_number = f"{parts[3]}_{parts[4]}"
            elif len(parts) >= 4:
                tc_number = parts[3]
        if not timestamp:
            timestamp_match = re.search("TC_US_(\\d{14,15})", test_case_id)
            if timestamp_match:
                timestamp = timestamp_match.group(1)
    if not timestamp and user_story_id:
        if user_story_id.startswith("US_"):
            parts = user_story_id.split("_")
            if len(parts) >= 2:
                timestamp = parts[1]
        elif user_story_id.startswith("upload_"):
            timestamp = user_story_id.replace("upload_", "")
        else:
            timestamp_match = re.search("(\\d{14,15})", user_story_id)
            if timestamp_match:
                timestamp = timestamp_match.group(1)
    if not timestamp:
        return (user_story_id or "", test_case_id or "", test_case_id or "")
    if not tc_number:
        if test_case_id and test_case_id.startswith("TC_US_"):
            parts = test_case_id.split("_")
            if len(parts) >= 5:
                tc_number = f"{parts[3]}_{parts[4]}"
            elif len(parts) >= 4:
                tc_number = parts[3]
            else:
                tc_number_match = re.search("_(\\d+)$", test_case_id)
                if tc_number_match:
                    tc_number = tc_number_match.group(1)
                else:
                    tc_number = str(test_case_index) if test_case_index else "1"
        else:
            tc_number_match = re.search("_(\\d+)$", test_case_id or "")
            if tc_number_match:
                tc_number = tc_number_match.group(1)
            else:
                tc_number = str(test_case_index) if test_case_index else "1"
    normalized_user_story_id = f"US_{timestamp}"
    normalized_test_case_id = f"TC_US_{timestamp}_{tc_number}"
    normalized_id = f"{normalized_user_story_id}_{normalized_test_case_id}"
    return (normalized_user_story_id, normalized_test_case_id, normalized_id)


def create_vector_azure_ada_from_data(
    test_cases_data, context_content="", metadata=None, index_name=None
):
    target_index = index_name or INDEX_NAME
    print(
        f"Processing test_cases_data directly for Azure indexing to index: {target_index}"
    )
    print(f"test_cases_data type: {type(test_cases_data)}")
    if isinstance(test_cases_data, dict):
        print(f"test_cases_data keys: {list(test_cases_data.keys())}")
        if "user_stories" in test_cases_data:
            total_tcs = sum(
                (
                    len(story.get("test_cases", []))
                    for story in test_cases_data.get("user_stories", [])
                )
            )
            print(f"Total test cases in user_stories structure: {total_tcs}")
    elif isinstance(test_cases_data, list):
        print(f"test_cases_data length: {len(test_cases_data)}")
        if test_cases_data:
            print(
                f"First item keys: {(list(test_cases_data[0].keys()) if isinstance(test_cases_data[0], dict) else 'Not a dict')}"
            )
            if len(test_cases_data) > 0:
                sample_tc = test_cases_data[0]
                print(f"Sample test case ID: {sample_tc.get('test_case_id', 'N/A')}")
                print(
                    f"Sample test case has title: {bool(sample_tc.get('test_case_title') or sample_tc.get('title'))}"
                )
                print(
                    f"Sample test case has description: {bool(sample_tc.get('test_case_description') or sample_tc.get('description'))}"
                )
    headers = {"Content-Type": "application/json", "api-key": AZURE_API_KEY}
    embedding_url = f"{AZURE_ENDPOINT}/openai/deployments/{EMBEDDING_MODEL}/embeddings?api-version=2023-03-15-preview"
    search_headers = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    search_url = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{target_index}/docs/index?api-version=2024-07-01"
    data_to_embed = []
    if isinstance(test_cases_data, list):
        user_story_id = metadata.get("user_story_id", "") if metadata else ""
        if not user_story_id and metadata:
            user_story_id = metadata.get("story_key", "")
        if not user_story_id and test_cases_data:
            first_tc = test_cases_data[0]
            tc_id = first_tc.get("test_case_id", "")
            if tc_id and tc_id.startswith("TC_US_"):
                parts = tc_id.split("_")
                if len(parts) >= 3:
                    user_story_id = f"US_{parts[2]}"
        print(f"Processing {len(test_cases_data)} test cases as list")
        print(f"User story ID from metadata: {user_story_id}")
        if not test_cases_data:
            print("WARNING: test_cases_data list is empty!")
        skipped_count = 0
        for idx, test_case in enumerate(test_cases_data):
            title = (
                test_case.get("title", "")
                or test_case.get("test_case_title", "")
                or test_case.get("test_case_name", "")
                or ""
            )
            description = (
                test_case.get("description", "")
                or test_case.get("test_case_description", "")
                or test_case.get("test_case_summary", "")
                or ""
            )
            combined_text = f"{title} {description}".strip()
            if not combined_text:
                tc_id = test_case.get("test_case_id", f"TC_{idx}")
                print(
                    f"Skipping test case {idx + 1} ({tc_id}): No title or description found"
                )
                skipped_count += 1
                if not title and (not description):
                    combined_text = test_case.get(
                        "test_case_id", f"Test Case {idx + 1}"
                    )
                    print(f"Using test_case_id as fallback text: {combined_text}")
                else:
                    continue
            test_case_metadata = {}
            for key, value in test_case.items():
                if isinstance(value, (list, dict)):
                    test_case_metadata[key] = json.dumps(value)
                else:
                    test_case_metadata[key] = value
            test_case_metadata["combined_text"] = combined_text
            test_case_metadata["context_content"] = context_content
            if metadata:
                test_case_metadata.update(metadata)
            original_tc_id = test_case.get("test_case_id", "")
            tc_user_story_id = test_case.get("user_story_id", "")
            if not tc_user_story_id and original_tc_id.startswith("TC_US_"):
                parts = original_tc_id.split("_")
                if len(parts) >= 3:
                    tc_user_story_id = f"US_{parts[2]}"
            if not tc_user_story_id:
                tc_user_story_id = user_story_id
            (normalized_us_id, normalized_tc_id, normalized_id) = normalize_id_format(
                tc_user_story_id, original_tc_id, idx + 1
            )
            test_case_metadata["user_story_id"] = normalized_us_id
            test_case_metadata["test_case_id"] = normalized_tc_id
            data_to_embed.append(
                {
                    "doc_id": normalized_id,
                    "text": combined_text,
                    "metadata": test_case_metadata,
                }
            )
        if skipped_count > 0:
            print(
                f"Warning: Skipped {skipped_count} test cases due to missing title/description"
            )
        print(f"Successfully processed {len(data_to_embed)} test cases for embedding")
    elif isinstance(test_cases_data, dict) and "user_stories" in test_cases_data:
        print("Processing test_cases_data as dict with user_stories")
        total_stories = len(test_cases_data.get("user_stories", []))
        print(f"Found {total_stories} user stories in data structure")
        for story_idx, story in enumerate(test_cases_data["user_stories"]):
            user_story_id = story.get("user_story_id", "")
            test_cases = story.get("test_cases", [])
            print(
                f"Processing user story {story_idx + 1}/{total_stories} ({user_story_id}): {len(test_cases)} test cases"
            )
            if test_cases:
                print(
                    f"Processing {len(test_cases)} test cases from user story {user_story_id}"
                )
                skipped_count = 0
                for idx, test_case in enumerate(test_cases):
                    title = (
                        test_case.get("test_case_title", "")
                        or test_case.get("title", "")
                        or test_case.get("test_case_name", "")
                        or ""
                    )
                    description = (
                        test_case.get("test_case_description", "")
                        or test_case.get("description", "")
                        or test_case.get("test_case_summary", "")
                        or ""
                    )
                    combined_text = f"{title} {description}".strip()
                    if not combined_text:
                        tc_id = test_case.get("test_case_id", f"TC_{idx}")
                        print(
                            f"Skipping test case {idx + 1} ({tc_id}): No title or description found"
                        )
                        skipped_count += 1
                        if not title and (not description):
                            combined_text = test_case.get(
                                "test_case_id", f"Test Case {idx + 1}"
                            )
                            print(
                                f"Using test_case_id as fallback text: {combined_text}"
                            )
                        else:
                            continue
                    test_case_metadata = {}
                    for key, value in test_case.items():
                        if isinstance(value, (list, dict)):
                            test_case_metadata[key] = json.dumps(value)
                        else:
                            test_case_metadata[key] = value
                    test_case_metadata["combined_text"] = combined_text
                    test_case_metadata["context_content"] = context_content
                    if metadata:
                        test_case_metadata.update(metadata)
                    original_tc_id = test_case.get("test_case_id", "")
                    (normalized_us_id, normalized_tc_id, normalized_id) = (
                        normalize_id_format(user_story_id, original_tc_id, idx + 1)
                    )
                    test_case_metadata["user_story_id"] = normalized_us_id
                    test_case_metadata["test_case_id"] = normalized_tc_id
                    data_to_embed.append(
                        {
                            "doc_id": normalized_id,
                            "text": combined_text,
                            "metadata": test_case_metadata,
                        }
                    )
                if skipped_count > 0:
                    print(
                        f"Warning: Skipped {skipped_count} test cases from user story {user_story_id} due to missing title/description"
                    )
                print(
                    f"Successfully processed {len([d for d in data_to_embed if d['metadata'].get('user_story_id') == normalized_us_id])} test cases for user story {user_story_id}"
                )
            else:
                combined_text = (
                    f"{story.get('title', '')} {story.get('description', '')} "
                    + " ".join(story.get("acceptance_criteria", []))
                )
                story_metadata = {}
                for key, value in story.items():
                    if isinstance(value, (list, dict)):
                        story_metadata[key] = json.dumps(value)
                    else:
                        story_metadata[key] = value
                story_metadata["combined_text"] = combined_text
                story_metadata["context_content"] = context_content
                if metadata:
                    story_metadata.update(metadata)
                data_to_embed.append(
                    {
                        "doc_id": user_story_id or story.get("id", ""),
                        "text": combined_text,
                        "metadata": story_metadata,
                    }
                )
    if not data_to_embed:
        error_msg = "No data to embed - test cases data is empty or invalid"
        print(error_msg)
        raise Exception(error_msg)
    texts = [d["text"] for d in data_to_embed]
    embeddings = []
    batch_size = 50
    max_retries = 5
    total_batches = (len(texts) + batch_size - 1) // batch_size
    print(f"Generating embeddings for {len(texts)} texts in {total_batches} batch(es)...")
    for i in range(0, len(texts), batch_size):
        batch_num = i // batch_size + 1
        batch_texts = texts[i : i + batch_size]
        retry_count = 0
        base_wait = 2
        while retry_count <= max_retries:
            response = requests.post(
                embedding_url, headers=headers, json={"input": batch_texts}
            )
            if response.status_code == 200:
                batch_embeddings = [item["embedding"] for item in response.json()["data"]]
                embeddings.extend(batch_embeddings)
                break
            elif response.status_code == 429:
                retry_count += 1
                if retry_count <= max_retries:
                    retry_after = response.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        wait_time = int(retry_after) + 1
                    else:
                        wait_time = min(base_wait * (2 ** (retry_count - 1)), 30)
                    print(f"Rate limited (batch {batch_num}/{total_batches}). Waiting {wait_time}s (retry {retry_count}/{max_retries})...")
                    time.sleep(wait_time)
                else:
                    error_msg = f"Rate limit exceeded after {max_retries} retries for batch {batch_num}"
                    print(error_msg)
                    raise Exception(error_msg)
            else:
                error_msg = f"Failed to generate embeddings for batch {batch_num}. Response: {response.text}"
                print(error_msg)
                raise Exception(error_msg)
    print(f"Embeddings generated successfully for {len(embeddings)} texts")
    created_date = datetime.now(timezone.utc).isoformat()
    updated_date = datetime.now(timezone.utc).isoformat()
    records = []
    for d, e in zip(data_to_embed, embeddings):
        record = {"@search.action": "upload", "id": d["doc_id"]}
        metadata_dict = d.get("metadata", {})
        test_case_id = metadata_dict.get("test_case_id") or d["doc_id"]
        test_case_title = (
            metadata_dict.get("test_case_title") or metadata_dict.get("title") or ""
        )
        test_case_description = (
            metadata_dict.get("test_case_description")
            or metadata_dict.get("description")
            or ""
        )
        test_steps = metadata_dict.get("test_steps", {})
        if isinstance(test_steps, dict):
            test_steps_plain_english = test_steps.get("plain_english", [])
            if isinstance(test_steps_plain_english, list):
                test_steps_plain_english = test_steps_plain_english
            else:
                test_steps_plain_english = []
        else:
            test_steps_plain_english = []
        expected_result = metadata_dict.get("expected_result", "")
        preconditions = metadata_dict.get("preconditions", [])
        preconditions_text = (
            " ".join(preconditions)
            if isinstance(preconditions, list)
            else str(preconditions) if preconditions else ""
        )
        user_story_id = (
            metadata_dict.get("user_story_id") or metadata_dict.get("story_key") or ""
        )
        user_story_title = (
            metadata_dict.get("user_story_title") or metadata_dict.get("title") or ""
        )
        combined_text = metadata_dict.get("combined_text", "")
        test_case_content = (
            combined_text or f"{test_case_title} {test_case_description}".strip()
        )
        record["id"] = d["doc_id"]
        record["test_case_id"] = test_case_id
        if test_case_title:
            record["test_case_title"] = test_case_title
        if test_case_description:
            record["test_case_description"] = test_case_description
        if test_steps_plain_english:
            record["test_steps_plain_english"] = test_steps_plain_english
        if expected_result:
            record["expected_result"] = expected_result
        if preconditions_text:
            record["preconditions_text"] = preconditions_text
        if user_story_id:
            record["user_story_id"] = user_story_id
        if user_story_title:
            record["user_story_title"] = user_story_title
        if test_case_content:
            record["test_case_content"] = test_case_content
        if e:
            record["content_vector"] = e
        records.append(record)
    payload = {"value": records}
    print(f"Attempting to index {len(records)} documents to index '{target_index}'")
    print(f"Total records prepared: {len(records)}")
    print(f"Total embeddings generated: {len(embeddings)}")
    if len(records) != len(embeddings):
        print(
            f"WARNING: Mismatch between records ({len(records)}) and embeddings ({len(embeddings)})"
        )
    if records:
        print(f"Sample record ID: {records[0].get('id', 'N/A')}")
        print(f"Sample test_case_id: {records[0].get('test_case_id', 'N/A')}")
        print(f"Sample user_story_id: {records[0].get('user_story_id', 'N/A')}")
        print(f"Has content_vector: {'content_vector' in records[0]}")
        if "content_vector" in records[0]:
            print(
                f"Content_vector length: {(len(records[0]['content_vector']) if records[0]['content_vector'] else 0)}"
            )
        if len(records) > 1:
            print(f"Last record ID: {records[-1].get('id', 'N/A')}")
            print(f"Last record test_case_id: {records[-1].get('test_case_id', 'N/A')}")
    response = requests.post(search_url, headers=search_headers, json=payload)
    if response.status_code == 200:
        result = response.json()
        print(
            f"Successfully indexed {len(records)} vectors into Azure Cognitive Search index '{target_index}'."
        )
        if result.get("value"):
            for item in result["value"]:
                if item.get("key") == False:
                    print(
                        f"Warning: Failed to index document {item.get('errorMessage', 'unknown')}"
                    )
        return True
    else:
        error_msg = f"Failed to index vectors: {response.status_code}, {response.text}"
        print(error_msg)
        print(f"Request URL: {search_url}")
        print(
            f"Payload sample (first record): {json.dumps(records[0] if records else {}, indent=2)}"
        )
        raise Exception(error_msg)


def fetch_document_from_azure_by_unique_id(unique_id):
    SEARCH_URL = f"https://{SEARCH_SERVICE_NAME}.search.windows.net/indexes/{INDEX_NAME}/docs/search?api-version=2024-07-01"
    HEADERS = {"Content-Type": "application/json", "api-key": SEARCH_ADMIN_KEY}
    try:
        search_payload = {
            "search": "*",
            "filter": f"id eq '{unique_id}'",
            "select": "id,content",
            "top": 1,
        }
        response = requests.post(SEARCH_URL, headers=HEADERS, json=search_payload)
        if response.status_code != 200:
            print(f"Failed to fetch data: {response.status_code}, {response.text}")
            return None
        results = response.json().get("value", [])
        if not results:
            print(f"No document found for unique_id: {unique_id}")
            return None
        doc = results[0]
        content_data = json.loads(doc["content"])
        if isinstance(content_data.get("test_cases"), str):
            content_data["test_cases"] = json.loads(content_data["test_cases"])
        if isinstance(content_data.get("acceptance_criteria"), str):
            content_data["acceptance_criteria"] = json.loads(
                content_data["acceptance_criteria"]
            )
        formatted_story = {
            "user_story_id": content_data["user_story_id"],
            "title": content_data["title"],
            "description": content_data["description"],
            "acceptance_criteria": content_data["acceptance_criteria"],
            "test_cases": content_data["test_cases"],
        }
        formatted_json = {"user_stories": [formatted_story]}
        output_dir = "./jsonfiles/generated_jsons"
        os.makedirs(output_dir, exist_ok=True)
        if formatted_json:
            validate_and_save_json(
                formatted_json, output_file=f"{unique_id}_generated_json.json"
            )
            print(f"[SUCCESS] JSON saved as {unique_id}_generated_json.json")
        else:
            print("[ERROR] No data found for the given unique_id")
        return formatted_json
    except Exception as e:
        print(f"Error fetching document: {e}")
        return None


def parse_and_save_user_story(input_text, key, file_path, description):
    formatted_user_story = parse_unstructured_text(input_text)
    for story in formatted_user_story["user_stories"]:
        story["user_story_id"] = key
    with open(file_path, "w") as file:
        data = {
            "Story id": key,
            "Actual content": description,
            "Processed story format": formatted_user_story,
        }
        json.dump(data, file, indent=4)
    return formatted_user_story


def validate_story_and_TestCase(user_story_json, test_cases_json):
    acceptance_criteria = user_story_json["Processed story format"]["user_stories"][0][
        "acceptance_criteria"
    ]
    test_case = test_cases_json["user_stories"]
    prompt = f"\n        check all the test cases provided cover the acceptance criteria for the user story\n\n        User Story Acceptance Criteria:\n        {acceptance_criteria}\n\n        Test Cases:\n        {test_case}\n        \n        Output Format: 1 if all test cases cover the acceptance criteria, 0 if not\n       \n        "
    response = openai.ChatCompletion.create(
        engine="gpt-4-32k",
        messages=[{"role": "user", "content": prompt}],
        max_tokens=7000,
        temperature=0.7,
    )
    return response.choices[0].message.content.strip()


def init_azure_client(index_name):
    endpoint = f"https://{SEARCH_SERVICE_NAME}.search.windows.net"
    return SearchClient(
        endpoint=endpoint,
        index_name=index_name,
        credential=AzureKeyCredential(SEARCH_ADMIN_KEY),
    )


def fetch_all_documents(client):
    results = []
    try:
        documents = client.search(search_text="*", select="id,vector,content", top=100)
        for doc in documents:
            results.append(
                {
                    "id": doc["id"],
                    "vector": doc.get("vector", []),
                    "content": doc.get("content", {}),
                }
            )
    except Exception as e:
        raise RuntimeError(f"Error fetching documents: {e}")
    return results


def find_duplicates_with_tags(vectors, threshold=0.85):
    if not vectors:
        return []
    ids = [v["id"] for v in vectors]
    vectors_matrix = np.array([v["vector"] for v in vectors])
    if vectors_matrix.ndim != 2 or vectors_matrix.shape[0] == 0:
        return []
    similarity_matrix = cosine_similarity(vectors_matrix)
    duplicates = []
    seen_pairs = set()
    for i in range(len(vectors)):
        for j in range(i + 1, len(vectors)):
            if (ids[i], ids[j]) in seen_pairs:
                continue
            if similarity_matrix[i, j] >= threshold:
                duplicates.append(
                    {
                        "id_1": ids[i],
                        "id_2": ids[j],
                        "criteria": "cosine_similarity",
                        "similarity_score": round(similarity_matrix[i, j], 2),
                        "metadata_1": vectors[i]["content"],
                        "metadata_2": vectors[j]["content"],
                    }
                )
                seen_pairs.add((ids[i], ids[j]))
    return duplicates


def duplicates_to_dataframe(duplicates):
    if not duplicates:
        return pd.DataFrame(
            columns=[
                "ID 1",
                "ID 2",
                "Criteria",
                "Similarity Score",
                "Metadata 1",
                "Metadata 2",
            ]
        )
    return pd.DataFrame(
        [
            {
                "ID 1": d["id_1"],
                "ID 2": d["id_2"],
                "Criteria": d["criteria"],
                "Similarity Score": d["similarity_score"],
                "Metadata 1": json.dumps(d["metadata_1"], indent=2),
                "Metadata 2": json.dumps(d["metadata_2"], indent=2),
            }
            for d in duplicates
        ]
    )


def perform_deduplication(index_name: str, threshold: float):
    try:
        client = init_azure_client(index_name)
        vectors = fetch_all_documents(client)
        if not vectors:
            return {"result_table": [], "message": "No vectors found in the index."}
        duplicates = find_duplicates_with_tags(vectors, threshold)
        if not duplicates:
            return {"result_table": [], "message": "No duplicates found."}
        table = duplicates_to_dataframe(duplicates).to_dict(orient="records")
        embedding_ada002_7.delete_duplicate_documents(index_name)
        return {
            "result_table": table,
            "message": "Duplicates identified and removed successfully.",
        }
    except Exception as e:
        logging.exception("Error in deduplication")
        raise RuntimeError(f"Deduplication failed: {e}")


def Generate_AC(json_data):
    try:
        (title, description, acceptance_criteria) = extract_data_from_json(
            json_data, ["title", "description", "acceptance_criteria"]
        ).values()
        prompt = AC_VALIDATION_PROMPT.format(
            title=title,
            description=description,
            acceptance_criteria=acceptance_criteria,
        )
        response = call_ai_model_with_retry(prompt)
        if not response or not hasattr(response, "choices") or (not response.choices):
            logging.error("[Generate_AC] No response from AI model")
            return json_data
        result = response.choices[0].message.content.strip()
        if result.startswith("Validation successful"):
            return json_data
        else:
            json_data["user_stories"][0]["acceptance_criteria"] = [
                line.strip('"') for line in result.splitlines()
            ]
            return json_data
    except Exception as e:
        logging.error(f"[Generate_AC] Error: {e}")
        return json_data


def Add_update_testcases(json_data, additional_tc=""):
    try:
        (title, description, acceptance_criteria, testcases) = extract_data_from_json(
            json_data, ["title", "description", "acceptance_criteria", "test_cases"]
        ).values()
        template = load_json_as_text("templates/test_case_temp_new.json")
        prompt = TEST_CASE_VALIDATION_PROMPT.format(
            title=title,
            description=description,
            acceptance_criteria=acceptance_criteria + additional_tc,
            testcases=testcases,
            test_case_template=template,
        )
        response = call_ai_model_with_retry(prompt)
        if not response or not hasattr(response, "choices") or (not response.choices):
            logging.error("[Add_update_testcases] No response from AI model")
            return (json_data, "response")
        raw = response.choices[0].message.content.strip()
        structured = extract_json_from_text(raw)
        json_data["user_stories"][0]["test_cases"].extend(structured["test_cases"])
        return (json_data, structured)
    except Exception as e:
        logging.error(f"[Add_update_testcases] Error: {e}")
        return (json_data, "response")


def New_Add_update_testcases(
    user_story_json, template_path="templates/test_case_temp_new.json"
):
    logging.info("Started: New_Add_update_testcases")

    def generate_test_cases(
        user_story_id, user_story_desc, existing_ids, existing_tests
    ):
        try:
            template = load_json_as_text(template_path)
            prompt = GENERIC_CASE_GEN_PROMPT.format(
                existing_tests=existing_tests or "No existing test cases available.",
                test_case_template=template,
                next_id=max(existing_ids) + 1 if existing_ids else 1,
                user_story_desc=user_story_desc,
            )
            response = call_ai_model_with_retry(prompt)
            if (
                not response
                or not hasattr(response, "choices")
                or (not response.choices)
            ):
                logging.error("[generate_test_cases] No response from AI model")
                return {"error": "No response from AI model"}
            return extract_json_from_text(response.choices[0].message.content.strip())
        except Exception as e:
            logging.error(f"[generate_test_cases] Error: {e}")
            return {"error": str(e)}

    new_test_cases_all = []
    for story in user_story_json.get("user_stories", []):
        story.setdefault("test_cases", [])
        user_story_id = story.get("user_story_id")
        user_story_desc = story.get("description")
        existing_test_cases = {
            json.dumps(tc, sort_keys=True) for tc in story["test_cases"]
        }
        existing_ids = {
            int(tc["test_case_id"])
            for tc in story["test_cases"]
            if "test_case_id" in tc and str(tc["test_case_id"]).isdigit()
        }
        new_tests = generate_test_cases(
            user_story_id, user_story_desc, existing_ids, existing_test_cases
        )
        if isinstance(new_tests, dict) and "test_cases" in new_tests:
            next_id = max(existing_ids) + 1 if existing_ids else 1
            new_test_cases = []
            for test_case in new_tests["test_cases"]:
                if json.dumps(test_case, sort_keys=True) not in existing_test_cases:
                    test_case["test_case_id"] = str(next_id)
                    test_case["user_story_id"] = user_story_id
                    story["test_cases"].append(test_case)
                    new_test_cases.append(test_case)
                    existing_test_cases.add(json.dumps(test_case, sort_keys=True))
                    next_id += 1
            new_test_cases_all.extend(new_test_cases)
    return (user_story_json, new_test_cases_all)


def process_amplify(user_story_id: str, user_story_json: dict, context: str):
    try:
        user_story_json = Generate_AC(user_story_json)
        (user_story_json, resp1) = New_Add_update_testcases(user_story_json)
        (user_story_json, resp2) = New_Add_update_testcases(user_story_json)
        unique_id = fetch_user_story_id(user_story_json)
        validate_and_save_json(
            user_story_json,
            f"./jsonfiles/final_test_cases_jsons/{user_story_id}_final_testcases_output.json",
        )
        create_vector_azure_ada(user_story_id, context)
        formatted_story = format_user_stories(user_story_json)
        formatted_test_case = format_test_cases_only(user_story_json)
        test_case_df_rows = []
        for story in user_story_json["user_stories"]:
            for tc in story.get("test_cases", []):
                test_case_df_rows.append(
                    {
                        "Test Case ID": tc.get("test_case_id", "N/A"),
                        "User Story ID": tc.get("user_story_id", "N/A"),
                        "Title": tc.get("test_case_title", "N/A"),
                        "Description": tc.get("test_case_description", "N/A"),
                        "Expected Result": tc.get("expected_result", "N/A"),
                        "Status": tc.get("status", "N/A"),
                    }
                )
        return {
            "formatted_user_story": formatted_story,
            "formatted_test_case": formatted_test_case,
            "user_story_json": user_story_json,
            "unique_id": unique_id,
            "missing_testcase": resp1,
            "additional_testcase": resp2,
            "test_case_doc": user_story_json,
            "test_case_df_rows": test_case_df_rows,
        }
    except Exception as e:
        logging.exception("Error during amplification")
        raise HTTPException(status_code=500, detail=f"Amplification failed: {str(e)}")


def user_story_creation_for_jira(jira_story):
    key = jira_story["Key"]
    title = jira_story["Summary"]
    description = jira_story["Description"]
    file_path = Path(f"jsonfiles/user_stories_jsons/{key}_user_story.json")
    input_text = f" {title}. {description}"
    if file_path.is_file():
        with open(file_path, "r") as file:
            data = json.load(file)
        if data["Actual content"] == description:
            logging.info(f"User story already exists for {key}.")
            return data
        else:
            formatted_user_story = parse_unstructured_text(input_text, "")
            for story in formatted_user_story["user_stories"]:
                story["user_story_id"] = key
            with open(file_path, "w") as file:
                data = {
                    "Story id": key,
                    "Actual content": description,
                    "Processed story format": formatted_user_story,
                }
                json.dump(data, file, indent=4)
            logging.info(f"User story updated for {key} in Jira.")
    else:
        formatted_user_story = parse_unstructured_text(input_text, "")
        for story in formatted_user_story["user_stories"]:
            story["user_story_id"] = key
        with open(file_path, "w") as file:
            data = {
                "Story id": key,
                "Actual content": description,
                "Processed story format": formatted_user_story,
            }
            json.dump(data, file, indent=4)
        logging.info(f"User story created for {key} in Jira.")
    return data


def Optimizer_US_TC(json_data, additional_context=""):
    log.info("Starting Enhanced Test Case Optimizer with Accessibility")
    if additional_context:
        additional_context = process_context_urls(additional_context)
    try:
        json_data = Generate_AC(json_data)
        (json_data, resp1) = add_comprehensive_test_cases(
            json_data, batch_size=10, additional_context=additional_context
        )
        (json_data, resp2) = add_edge_test_cases(
            json_data, batch_size=10, additional_context=additional_context
        )
        (json_data, resp3) = add_accessibility_test_cases(
            json_data, batch_size=8, additional_context=additional_context
        )
        total_new = len(resp1) + len(resp2) + len(resp3)
        if total_new < 10:
            log.info(
                f"Only {total_new} test cases generated, but skipping fallback generation"
            )
        log.info(
            f"Optimization complete. Added {len(resp1)} + {len(resp2)} + {len(resp3)} = {len(resp1) + len(resp2) + len(resp3)} new test cases"
        )
        return (json_data, resp1, resp2, resp3)
    except Exception as e:
        log.error(f"Error in Optimizer_US_TC: {e}")
        json_data = Generate_AC(json_data)
        (json_data, resp1) = New_Add_update_testcases(json_data)
        (json_data, resp2) = New_Add_update_testcases(json_data)
        return (json_data, resp1, resp2, [])


def remove_duplicates_enhanced(json_data):
    log.info("Starting comprehensive multi-level deduplication")
    user_stories = json_data.get("user_stories", [])
    if not user_stories:
        return json_data
    unique_user_stories = []
    removed_user_stories = []
    for i, story1 in enumerate(user_stories):
        is_duplicate_story = False
        for j, story2 in enumerate(unique_user_stories):
            story_similarity = calculate_user_story_similarity(story1, story2)
            if story_similarity > 0.85:
                log.info(
                    f"Found duplicate user story: {story1.get('user_story_id')} similar to {story2.get('user_story_id')} (similarity: {story_similarity})"
                )
                is_duplicate_story = True
                removed_user_stories.append(
                    {
                        "removed_story": story1,
                        "kept_story": story2,
                        "similarity": story_similarity,
                        "reason": "User story content similarity",
                    }
                )
                break
        if not is_duplicate_story:
            unique_user_stories.append(story1)
    all_test_cases = []
    test_case_mapping = {}
    for story in unique_user_stories:
        story_id = story.get("user_story_id", "unknown")
        test_cases = story.get("test_cases", [])
        for tc in test_cases:
            tc_with_story = tc.copy()
            tc_with_story["source_user_story_id"] = story_id
            tc_with_story["source_user_story_title"] = story.get("title", "")
            all_test_cases.append(tc_with_story)
            test_case_mapping[id(tc)] = story_id
    unique_test_cases = []
    removed_test_cases = []
    seen_test_case_signatures = set()
    for i, tc1 in enumerate(all_test_cases):
        is_duplicate_tc = False
        duplicate_reasons = []
        for j, tc2 in enumerate(unique_test_cases):
            title_similarity = calculate_text_similarity(
                tc1.get("test_case_title", ""), tc2.get("test_case_title", "")
            )
            desc_similarity = calculate_text_similarity(
                tc1.get("test_case_description", ""),
                tc2.get("test_case_description", ""),
            )
            steps_similarity = calculate_test_steps_similarity(tc1, tc2)
            expected_similarity = calculate_text_similarity(
                tc1.get("expected_result", ""), tc2.get("expected_result", "")
            )
            overall_similarity = calculate_overall_test_case_similarity(tc1, tc2)
            if title_similarity > 0.95:
                duplicate_reasons.append(
                    f"Very high title similarity: {title_similarity:.3f}"
                )
            elif title_similarity > 0.9:
                duplicate_reasons.append(
                    f"High title similarity: {title_similarity:.3f}"
                )
            if desc_similarity > 0.85:
                duplicate_reasons.append(
                    f"Description similarity: {desc_similarity:.3f}"
                )
            if steps_similarity > 0.8:
                duplicate_reasons.append(f"Steps similarity: {steps_similarity:.3f}")
            if expected_similarity > 0.9:
                duplicate_reasons.append(
                    f"Very high expected result similarity: {expected_similarity:.3f}"
                )
            elif expected_similarity > 0.85:
                duplicate_reasons.append(
                    f"High expected result similarity: {expected_similarity:.3f}"
                )
            if title_similarity > 0.9 and expected_similarity > 0.85:
                duplicate_reasons.append(
                    "High title and expected result similarity combination"
                )
            if overall_similarity > 0.8:
                duplicate_reasons.append(
                    f"Overall similarity: {overall_similarity:.3f}"
                )
            if len(duplicate_reasons) >= 2 or overall_similarity > 0.85:
                is_duplicate_tc = True
                removed_test_cases.append(
                    {
                        "removed_test_case": tc1,
                        "kept_test_case": tc2,
                        "similarity_scores": {
                            "title": title_similarity,
                            "description": desc_similarity,
                            "steps": steps_similarity,
                            "expected_result": expected_similarity,
                            "overall": overall_similarity,
                        },
                        "duplicate_reasons": duplicate_reasons,
                        "reason": f"Multiple similarity criteria met: {', '.join(duplicate_reasons)}",
                    }
                )
                break
        if not is_duplicate_tc:
            signature = create_test_case_signature(tc1)
            if signature not in seen_test_case_signatures:
                unique_test_cases.append(tc1)
                seen_test_case_signatures.add(signature)
            else:
                removed_test_cases.append(
                    {
                        "removed_test_case": tc1,
                        "kept_test_case": next(
                            (
                                tc
                                for tc in unique_test_cases
                                if create_test_case_signature(tc) == signature
                            )
                        ),
                        "similarity_scores": {"signature_match": 1.0},
                        "duplicate_reasons": ["Exact signature match"],
                        "reason": "Exact signature match",
                    }
                )
    final_user_stories = []
    for story in unique_user_stories:
        story_id = story.get("user_story_id", "unknown")
        story_test_cases = [
            tc for tc in unique_test_cases if tc.get("source_user_story_id") == story_id
        ]
        for tc in story_test_cases:
            tc.pop("source_user_story_id", None)
            tc.pop("source_user_story_title", None)
        story_copy = story.copy()
        story_copy["test_cases"] = story_test_cases
        final_user_stories.append(story_copy)
    total_original_stories = len(user_stories)
    total_final_stories = len(final_user_stories)
    total_original_test_cases = sum(
        (len(story.get("test_cases", [])) for story in user_stories)
    )
    total_final_test_cases = sum(
        (len(story.get("test_cases", [])) for story in final_user_stories)
    )
    log.info("Deduplication Results:")
    log.info(
        f"  User Stories: {total_original_stories} → {total_final_stories} (removed {total_original_stories - total_final_stories})"
    )
    log.info(
        f"  Test Cases: {total_original_test_cases} → {total_final_test_cases} (removed {total_original_test_cases - total_final_test_cases})"
    )
    log.info(f"  Removed {len(removed_user_stories)} duplicate user stories")
    log.info(f"  Removed {len(removed_test_cases)} duplicate test cases")
    json_data["deduplication_results"] = {
        "removed_user_stories": removed_user_stories,
        "removed_test_cases": removed_test_cases,
        "summary": {
            "original_stories": total_original_stories,
            "final_stories": total_final_stories,
            "original_test_cases": total_original_test_cases,
            "final_test_cases": total_final_test_cases,
            "stories_removed": total_original_stories - total_final_stories,
            "test_cases_removed": total_original_test_cases - total_final_test_cases,
        },
    }
    json_data["user_stories"] = final_user_stories
    return json_data


def calculate_user_story_similarity(story1, story2):
    try:
        title_similarity = calculate_text_similarity(
            story1.get("title", ""), story2.get("title", "")
        )
        desc_similarity = calculate_text_similarity(
            story1.get("description", ""), story2.get("description", "")
        )
        ac1 = story1.get("acceptance_criteria", [])
        ac2 = story2.get("acceptance_criteria", [])
        if isinstance(ac1, list) and isinstance(ac2, list):
            ac1_text = " ".join(ac1)
            ac2_text = " ".join(ac2)
            ac_similarity = calculate_text_similarity(ac1_text, ac2_text)
        else:
            ac_similarity = calculate_text_similarity(str(ac1), str(ac2))
        overall_similarity = (
            title_similarity * 0.4 + desc_similarity * 0.4 + ac_similarity * 0.2
        )
        return round(overall_similarity, 4)
    except Exception as e:
        log.error(f"Error calculating user story similarity: {e}")
        return 0.0


def calculate_test_steps_similarity(tc1, tc2):
    try:
        steps1 = tc1.get("test_steps", {})
        steps2 = tc2.get("test_steps", {})
        plain_eng1 = steps1.get("plain_english", [])
        plain_eng2 = steps2.get("plain_english", [])
        if isinstance(plain_eng1, list) and isinstance(plain_eng2, list):
            if len(plain_eng1) == len(plain_eng2):
                exact_match = True
                for i, step1 in enumerate(plain_eng1):
                    if i >= len(plain_eng2) or step1.strip() != plain_eng2[i].strip():
                        exact_match = False
                        break
                if exact_match:
                    return 1.0
            plain_eng1_text = " ".join(plain_eng1)
            plain_eng2_text = " ".join(plain_eng2)
            plain_eng_similarity = calculate_text_similarity(
                plain_eng1_text, plain_eng2_text
            )
        else:
            plain_eng1_str = str(plain_eng1)
            plain_eng2_str = str(plain_eng2)
            if plain_eng1_str.strip() == plain_eng2_str.strip():
                return 1.0
            plain_eng_similarity = calculate_text_similarity(
                plain_eng1_str, plain_eng2_str
            )
        bdd1 = steps1.get("bdd", [])
        bdd2 = steps2.get("bdd", [])
        if isinstance(bdd1, list) and isinstance(bdd2, list):
            bdd1_text = " ".join(bdd1)
            bdd2_text = " ".join(bdd2)
            bdd_similarity = calculate_text_similarity(bdd1_text, bdd2_text)
        else:
            bdd_similarity = calculate_text_similarity(str(bdd1), str(bdd2))
        overall_steps_similarity = (plain_eng_similarity + bdd_similarity) / 2
        return round(overall_steps_similarity, 4)
    except Exception as e:
        log.error(f"Error calculating test steps similarity: {e}")
        return 0.0


def calculate_overall_test_case_similarity(tc1, tc2):
    try:
        title_sim = calculate_text_similarity(
            tc1.get("test_case_title", ""), tc2.get("test_case_title", "")
        )
        desc_sim = calculate_text_similarity(
            tc1.get("test_case_description", ""), tc2.get("test_case_description", "")
        )
        steps_sim = calculate_test_steps_similarity(tc1, tc2)
        expected_sim = calculate_text_similarity(
            tc1.get("expected_result", ""), tc2.get("expected_result", "")
        )
        if title_sim >= 0.95 and expected_sim >= 0.9:
            overall_similarity = (
                title_sim * 0.45
                + desc_sim * 0.15
                + steps_sim * 0.25
                + expected_sim * 0.15
            )
        elif steps_sim >= 0.95:
            overall_similarity = (
                title_sim * 0.35
                + desc_sim * 0.15
                + steps_sim * 0.35
                + expected_sim * 0.15
            )
        elif title_sim >= 0.9 and expected_sim >= 0.85:
            overall_similarity = (
                title_sim * 0.4
                + desc_sim * 0.2
                + steps_sim * 0.25
                + expected_sim * 0.15
            )
        else:
            overall_similarity = (
                title_sim * 0.4
                + desc_sim * 0.25
                + steps_sim * 0.2
                + expected_sim * 0.15
            )
        return round(overall_similarity, 4)
    except Exception as e:
        log.error(f"Error calculating overall test case similarity: {e}")
        return 0.0


def create_test_case_signature(tc):
    try:
        title = tc.get("test_case_title", "").lower().strip()
        description = tc.get("test_case_description", "").lower().strip()
        expected = tc.get("expected_result", "").lower().strip()
        title = re.sub("\\s*-\\s*(scenario|variation|case)\\s+\\d+\\s*$", "", title)
        title = re.sub("\\s*\\d+\\s*$", "", title)
        signature = f"{title[:50]}|{description[:100]}|{expected[:50]}"
        return signature
    except Exception as e:
        log.error(f"Error creating test case signature: {e}")
        return ""


def get_next_test_case_id_state(existing_test_cases, user_story_id):
    max_seq = 0
    prefix = None
    suffix = "1"
    import re

    for tc in existing_test_cases:
        tc_id = str(tc.get("test_case_id", ""))
        match = re.match("(TC_US_.*)_(\\d+)_(\\d+)$", tc_id)
        if match:
            (curr_prefix, seq, ver) = match.groups()
            if int(seq) > max_seq:
                max_seq = int(seq)
                prefix = curr_prefix
                suffix = ver
            continue
        match = re.match("(.*)_(\\d+)$", tc_id)
        if match:
            (curr_prefix, seq) = match.groups()
            if int(seq) > max_seq:
                max_seq = int(seq)
                prefix = curr_prefix
                suffix = None
            continue
        if tc_id.isdigit():
            if int(tc_id) > max_seq:
                max_seq = int(tc_id)
    next_seq = max_seq + 1
    if not prefix and user_story_id:
        clean_id = str(user_story_id).strip()
        if re.match("^\\d+$", clean_id):
            prefix = f"TC_US_{clean_id}"
            suffix = "1"
        else:
            clean_id = re.sub("[^a-zA-Z0-9]", "_", clean_id)
            prefix = f"TC_{clean_id}"
            suffix = None
    return (next_seq, prefix, suffix)


def add_comprehensive_test_cases(json_data, batch_size=10, additional_context=""):
    log.info(f"Adding comprehensive test cases (batch size: {batch_size})")
    new_test_cases = []
    for story in json_data.get("user_stories", []):
        user_story_id = story.get("user_story_id")
        user_story_desc = story.get("description", "")
        acceptance_criteria = story.get("acceptance_criteria", [])
        existing_test_cases = story.get("test_cases", [])
        covered_criteria = analyze_acceptance_criteria_coverage(
            existing_test_cases, acceptance_criteria
        )
        missing_criteria = [
            ac for ac in acceptance_criteria if ac not in covered_criteria
        ]
        if missing_criteria:
            log.info(f"Found {len(missing_criteria)} uncovered acceptance criteria")
            prompt = create_gap_analysis_prompt(
                user_story_desc,
                missing_criteria,
                existing_test_cases,
                batch_size,
                additional_context,
            )
            try:
                new_cases = generate_test_cases_for_criteria(
                    user_story_id,
                    user_story_desc,
                    missing_criteria,
                    existing_test_cases,
                    batch_size,
                    additional_context,
                )
                if new_cases:
                    (next_seq, prefix, suffix) = get_next_test_case_id_state(
                        existing_test_cases, user_story_id
                    )
                    for tc in new_cases:
                        if prefix:
                            if suffix:
                                tc["test_case_id"] = f"{prefix}_{next_seq}_{suffix}"
                            else:
                                tc["test_case_id"] = f"{prefix}_{next_seq}"
                        else:
                            tc["test_case_id"] = str(next_seq)
                        tc["user_story_id"] = user_story_id
                        tc["status"] = "Pending"
                        tc["actual_result"] = ""
                        story["test_cases"].append(tc)
                        new_test_cases.append(tc)
                        next_seq += 1
            except Exception as e:
                log.error(f"Error generating test cases for criteria: {e}")
    log.info(f"Added {len(new_test_cases)} comprehensive test cases")
    return (json_data, new_test_cases)


def add_edge_test_cases(json_data, batch_size=10, additional_context=""):
    log.info(f"Adding edge case test cases (batch size: {batch_size})")
    new_test_cases = []
    for story in json_data.get("user_stories", []):
        user_story_id = story.get("user_story_id")
        user_story_desc = story.get("description", "")
        existing_test_cases = story.get("test_cases", [])
        edge_cases = generate_edge_case_test_cases(
            user_story_id,
            user_story_desc,
            existing_test_cases,
            batch_size,
            additional_context,
        )
        (next_seq, prefix, suffix) = get_next_test_case_id_state(
            existing_test_cases, user_story_id
        )
        for tc in edge_cases:
            if prefix:
                if suffix:
                    tc["test_case_id"] = f"{prefix}_{next_seq}_{suffix}"
                else:
                    tc["test_case_id"] = f"{prefix}_{next_seq}"
            else:
                tc["test_case_id"] = str(next_seq)
            tc["user_story_id"] = user_story_id
            tc["status"] = "Pending"
            tc["actual_result"] = ""
            story["test_cases"].append(tc)
            new_test_cases.append(tc)
            next_seq += 1
    log.info(f"Added {len(new_test_cases)} edge case test cases")
    return (json_data, new_test_cases)


def add_accessibility_test_cases(json_data, batch_size=10, additional_context=""):
    log.info("Adding accessibility test cases to existing test cases")
    try:
        user_stories = json_data.get("user_stories", [])
        if not user_stories:
            return (json_data, [])
        accessibility_test_cases = []
        for story in user_stories:
            user_story_id = story.get("user_story_id")
            user_story_desc = story.get("description", "")
            acceptance_criteria = story.get("acceptance_criteria", [])
            story_accessibility_cases = generate_accessibility_test_cases(
                user_story_id,
                user_story_desc,
                acceptance_criteria,
                context_content=additional_context,
            )
            if story_accessibility_cases:
                existing_test_cases = story.get("test_cases", [])
                (next_seq, prefix, suffix) = get_next_test_case_id_state(
                    existing_test_cases, user_story_id
                )
                for tc in story_accessibility_cases:
                    if prefix:
                        if suffix:
                            tc["test_case_id"] = f"{prefix}_{next_seq}_{suffix}"
                        else:
                            tc["test_case_id"] = f"{prefix}_{next_seq}"
                    else:
                        tc["test_case_id"] = str(next_seq)
                    tc["user_story_id"] = user_story_id
                    tc["status"] = "Pending"
                    tc["actual_result"] = ""
                    story["test_cases"].append(tc)
                    accessibility_test_cases.append(tc)
                    next_seq += 1
        log.info(f"Added {len(accessibility_test_cases)} accessibility test cases")
        return (json_data, accessibility_test_cases)
    except Exception as e:
        log.error(f"Error adding accessibility test cases: {e}")
        return (json_data, [])


def analyze_acceptance_criteria_coverage(existing_test_cases, acceptance_criteria):
    import re

    covered_criteria = set()

    def extract_key_terms(text):
        stop_words = {
            "the",
            "a",
            "an",
            "and",
            "or",
            "but",
            "in",
            "on",
            "at",
            "to",
            "for",
            "of",
            "with",
            "by",
            "from",
            "as",
            "is",
            "are",
            "was",
            "were",
            "be",
            "been",
            "being",
            "have",
            "has",
            "had",
            "do",
            "does",
            "did",
            "will",
            "would",
            "should",
            "could",
            "may",
            "might",
            "must",
            "can",
            "this",
            "that",
            "these",
            "those",
            "it",
            "its",
            "they",
            "them",
            "their",
        }
        words = re.findall("\\b\\w+\\b", text.lower())
        return [w for w in words if len(w) > 3 and w not in stop_words]

    for criteria in acceptance_criteria:
        criteria_lower = criteria.lower().strip()
        criteria_terms = set(extract_key_terms(criteria_lower))
        if not criteria_terms and len(criteria_lower.split()) <= 2:
            criteria_words = [
                w.strip()
                for w in criteria_lower.split()
                if w.strip() and len(w.strip()) >= 2
            ]
            if criteria_words:
                criteria_terms = set(criteria_words)
        for tc in existing_test_cases:
            title = tc.get("test_case_title", "").lower()
            description = tc.get("test_case_description", "").lower()
            expected_result = tc.get("expected_result", "").lower()
            test_steps = ""
            test_steps_data = tc.get("test_steps", {})
            if isinstance(test_steps_data, dict):
                plain_english = test_steps_data.get("plain_english", [])
                if isinstance(plain_english, list):
                    test_steps = " ".join(plain_english).lower()
                else:
                    test_steps = str(plain_english).lower()
            elif isinstance(test_steps_data, list):
                test_steps = " ".join([str(s) for s in test_steps_data]).lower()
            else:
                test_steps = str(test_steps_data).lower()
            combined_text = f"{title} {description} {expected_result} {test_steps}"
            if criteria_lower in combined_text:
                covered_criteria.add(criteria)
                continue
            test_case_terms = set(extract_key_terms(combined_text))
            all_words_in_text = set(re.findall("\\b\\w+\\b", combined_text.lower()))
            if not criteria_terms:
                criteria_words = [
                    w.strip()
                    for w in criteria_lower.split()
                    if w.strip() and len(w.strip()) >= 2
                ]
                if criteria_words:
                    matching_words = set(criteria_words).intersection(all_words_in_text)
                    if len(matching_words) == len(criteria_words):
                        covered_criteria.add(criteria)
                        continue
            else:
                matching_terms = criteria_terms.intersection(test_case_terms)
                match_ratio = (
                    len(matching_terms) / len(criteria_terms) if criteria_terms else 0
                )
                if match_ratio >= 0.4:
                    covered_criteria.add(criteria)
                elif len(matching_terms) >= 3:
                    covered_criteria.add(criteria)
                elif len(criteria_terms) <= 2 and len(matching_terms) == len(
                    criteria_terms
                ):
                    covered_criteria.add(criteria)
    return covered_criteria


def create_gap_analysis_prompt(
    user_story_desc,
    missing_criteria,
    existing_test_cases,
    batch_size,
    additional_context="",
):
    existing_summary = "\n".join(
        [f"- {tc.get('test_case_title', 'No title')}" for tc in existing_test_cases[:5]]
    )
    context_section = ""
    if additional_context:
        context_section = f"\nAdditional Context:\n{additional_context}\n"
    prompt = f"""\nGenerate {batch_size} comprehensive test cases to cover the following missing acceptance criteria:\n\nUser Story: {user_story_desc}\n{context_section}\nMissing Acceptance Criteria:\n{chr(10).join([f'- {criteria}' for criteria in missing_criteria])}\n\nExisting Test Cases (for reference):\n{existing_summary}\n\nRequirements:\n1. Each test case must directly address one or more missing acceptance criteria\n2. Include a mix of positive, negative, and edge case scenarios\n3. Ensure comprehensive coverage of all missing criteria\n4. Test cases should be specific and actionable\n5. Include proper test steps, expected results, and preconditions\n\nGenerate test cases in the following JSON format:\n{{\n    "test_cases": [\n        {{\n            "test_case_title": "Specific test case title",\n            "test_case_description": "Detailed description",\n            "test_priority": "High/Medium/Low",\n            "test_tag": "smoke/sanity/regression",\n            "test_type": "Functional/Security/Performance",\n            "sub_type": "positive/negative/edge",\n            "preconditions": ["Precondition 1", "Precondition 2"],\n            "test_data": {{}},\n            "test_steps": {{\n                "plain_english": ["Step 1", "Step 2", "Step 3"],\n                "bdd": ["Given precondition", "When action", "Then expected result"]\n            }},\n            "expected_result": "Expected outcome",\n            "actual_result": "",\n            "status": "Pending"\n        }}\n    ]\n}}\n\nFocus on creating test cases that will ensure complete coverage of the missing acceptance criteria.\n"""
    return prompt


def generate_test_cases_for_criteria(
    user_story_id,
    user_story_desc,
    missing_criteria,
    existing_test_cases,
    batch_size,
    additional_context="",
):
    try:
        prompt = create_gap_analysis_prompt(
            user_story_desc,
            missing_criteria,
            existing_test_cases,
            batch_size,
            additional_context,
        )
        response = call_openai_with_retry(prompt)
        if response and hasattr(response, "choices") and response.choices:
            content = response.choices[0].message.content
            import re

            json_match = re.search("\\{.*\\}", content, re.DOTALL)
            if json_match:
                result = json.loads(json_match.group())
                test_cases = result.get("test_cases", [])
                if len(test_cases) < 5:
                    additional_prompt = f"\nGenerate {5 - len(test_cases)} additional test cases for the following user story:\n\nUser Story: {user_story_desc}\n\nFocus on different scenarios and edge cases. Generate in the same JSON format.\n"
                    additional_response = call_ai_model_with_retry(
                        additional_prompt, model_type=model_type, **model_kwargs
                    )
                    if (
                        additional_response
                        and hasattr(additional_response, "choices")
                        and additional_response.choices
                    ):
                        additional_content = additional_response.choices[
                            0
                        ].message.content
                        additional_match = re.search(
                            "\\{.*\\}", additional_content, re.DOTALL
                        )
                        if additional_match:
                            additional_result = json.loads(additional_match.group())
                            test_cases.extend(additional_result.get("test_cases", []))
                return test_cases[: max(10, batch_size)]
        return []
    except Exception as e:
        log.error(f"Error generating test cases for criteria: {e}")
        return []


def generate_edge_case_test_cases(
    user_story_id, user_story_desc, existing_test_cases, count, additional_context=""
):
    try:
        if not isinstance(user_story_desc, str):
            user_story_desc = (
                str(user_story_desc) if user_story_desc is not None else ""
            )
        context_section = ""
        if additional_context:
            context_section = f"\nAdditional Context:\n{additional_context}\n"
        prompt = f"\nGenerate {count} edge case test cases for the following user story:\n\nUser Story: {user_story_desc}\n{context_section}\nFocus on:\n- Boundary conditions\n- Invalid inputs\n- System limits\n- Concurrent operations\n- Performance edge cases\n- Data validation edge cases\n\nGenerate in the same JSON format as specified earlier.\n"
        response = call_ai_model_with_retry(prompt)
        if response and hasattr(response, "choices") and response.choices:
            content = response.choices[0].message.content
            import re

            json_match = re.search("\\{.*\\}", content, re.DOTALL)
            if json_match:
                result = json.loads(json_match.group())
                test_cases = result.get("test_cases", [])
                if len(test_cases) < 3:
                    additional_prompt = f"\nGenerate {3 - len(test_cases)} additional edge case test cases for:\n\nUser Story: {user_story_desc}\n\nFocus on boundary conditions and invalid inputs.\n"
                    additional_response = call_ai_model_with_retry(
                        additional_prompt, model_type=model_type, **model_kwargs
                    )
                    if (
                        additional_response
                        and hasattr(additional_response, "choices")
                        and additional_response.choices
                    ):
                        additional_content = additional_response.choices[
                            0
                        ].message.content
                        additional_match = re.search(
                            "\\{.*\\}", additional_content, re.DOTALL
                        )
                        if additional_match:
                            additional_result = json.loads(additional_match.group())
                            test_cases.extend(additional_result.get("test_cases", []))
                return test_cases[: max(1, count)]
        return []
    except Exception as e:
        log.error(f"Error generating edge case test cases: {e}")
        return []


def generate_accessibility_test_cases(
    user_story_id, user_story_desc, acceptance_criteria, context_content=""
):
    log.info(f"Generating accessibility test cases for user story {user_story_id}")
    try:
        template_path = "templates/test_case_temp_new.json"
        template = load_json_as_text(template_path)
        context_section = ""
        if context_content:
            context_section = f"\nAdditional Context:\n{context_content}\n"
        prompt = f'\nGenerate 3-5 accessibility test cases for the following user story, focusing on WCAG 2.1 AA compliance.\n\nUser Story: {user_story_desc}\nAcceptance Criteria: {acceptance_criteria}\n{context_section}\nFocus on:\n1. Keyboard navigation\n2. Screen reader compatibility (ARIA labels)\n3. Color contrast and visual accessibility\n4. Form validation and error identification\n5. Responsive design accessibility\n\nUse this template:\n{template}\n\nReturn valid JSON with "test_cases" array.\n'
        response = call_openai_with_retry(prompt)
        if response and hasattr(response, "choices") and response.choices:
            content = response.choices[0].message.content
            from utilities.jsonHelper import extract_json_from_text

            result = extract_json_from_text(content)
            accessibility_test_cases = result.get("test_cases", [])
            for test_case in accessibility_test_cases:
                test_case["test_type"] = "Functional"
                test_case["sub_type"] = "Positive"  # Accessibility is indicated via test_tag, not sub_type
                test_case["test_tag"] = "accessibility"
            return accessibility_test_cases
        return []
    except Exception as e:
        log.error(f"Error generating accessibility test cases: {e}")
        return []


def generate_fallback_test_cases(
    user_story_id, user_story_desc, missing_criteria, count
):
    test_cases = []
    for i in range(count):
        test_case = {
            "test_case_id": f"TC_FALLBACK_{i + 1}",
            "test_case_title": f"Fallback Test Case {i + 1} for {user_story_id}",
            "test_case_description": f"Automatically generated test case to cover missing criteria: {(missing_criteria[i % len(missing_criteria)] if missing_criteria else 'general functionality')}",
            "test_priority": "Medium",
            "test_tag": "fallback",
            "test_type": "Functional",
            "sub_type": "positive",
            "preconditions": ["System is accessible", "User is logged in"],
            "test_data": {},
            "test_steps": {
                "plain_english": [
                    "Navigate to the application",
                    "Perform the required action",
                    "Verify the expected result",
                ],
                "bdd": [
                    "Given the user is on the application",
                    "When the user performs the required action",
                    "Then the expected result should be achieved",
                ],
            },
            "expected_result": "The functionality should work as expected",
            "actual_result": "",
            "status": "Pending",
        }
        test_cases.append(test_case)
    return test_cases


def generate_fallback_edge_test_cases(user_story_id, user_story_desc, count):
    test_cases = []
    edge_scenarios = [
        "Boundary value testing",
        "Invalid input handling",
        "System limit testing",
        "Concurrent access testing",
        "Performance under load",
    ]
    for i in range(count):
        scenario = edge_scenarios[i % len(edge_scenarios)]
        test_case = {
            "test_case_id": f"TC_EDGE_FALLBACK_{i + 1}",
            "test_case_title": f"Edge Case: {scenario}",
            "test_case_description": f"Test {scenario.lower()} for user story: {user_story_desc}",
            "test_priority": "Medium",
            "test_tag": "edge",
            "test_type": "Functional",
            "sub_type": "negative",
            "preconditions": ["System is accessible"],
            "test_data": {},
            "test_steps": {
                "plain_english": [
                    "Set up the edge case scenario",
                    "Execute the test with boundary conditions",
                    "Verify system handles the edge case properly",
                ],
                "bdd": [
                    f"Given the system is in edge case scenario: {scenario}",
                    "When the user performs the action",
                    "Then the system should handle it gracefully",
                ],
            },
            "expected_result": f"System should handle {scenario.lower()} without errors",
            "actual_result": "",
            "status": "Pending",
        }
        test_cases.append(test_case)
    return test_cases


def analyze_similarities_for_user_review(json_data, threshold=0.85):
    log.info("Starting similarity analysis for user review")
    user_stories = json_data.get("user_stories", [])
    if not user_stories:
        return {
            "user_story_similarities": [],
            "test_case_similarities": [],
            "summary": {
                "total_user_stories": 0,
                "total_test_cases": 0,
                "potential_duplicate_stories": 0,
                "potential_duplicate_test_cases": 0,
            },
        }
    user_story_similarities = []
    for i, story1 in enumerate(user_stories):
        for j, story2 in enumerate(user_stories[i + 1 :], i + 1):
            similarity = calculate_user_story_similarity(story1, story2)
            if similarity >= threshold:
                user_story_similarities.append(
                    {
                        "story1": {
                            "user_story_id": story1.get("user_story_id", "unknown"),
                            "title": story1.get("title", ""),
                            "description": story1.get("description", ""),
                            "test_case_count": len(story1.get("test_cases", [])),
                            "index": i,
                        },
                        "story2": {
                            "user_story_id": story2.get("user_story_id", "unknown"),
                            "title": story2.get("title", ""),
                            "description": story2.get("description", ""),
                            "test_case_count": len(story2.get("test_cases", [])),
                            "index": j,
                        },
                        "similarity_score": similarity,
                        "similarity_breakdown": {
                            "title_similarity": calculate_text_similarity(
                                story1.get("title", ""), story2.get("title", "")
                            ),
                            "description_similarity": calculate_text_similarity(
                                story1.get("description", ""),
                                story2.get("description", ""),
                            ),
                            "acceptance_criteria_similarity": calculate_acceptance_criteria_similarity(
                                story1, story2
                            ),
                        },
                        "recommendation": "keep_newer" if i < j else "keep_older",
                        "selected_for_removal": False,
                        "removal_choice": None,
                    }
                )
    test_case_similarities = []
    all_test_cases = []
    for story_idx, story in enumerate(user_stories):
        story_id = story.get("user_story_id", "unknown")
        test_cases = story.get("test_cases", [])
        for tc_idx, tc in enumerate(test_cases):
            tc_with_source = tc.copy()
            tc_with_source["source_user_story_id"] = story_id
            tc_with_source["source_user_story_title"] = story.get("title", "")
            tc_with_source["source_story_index"] = story_idx
            tc_with_source["source_tc_index"] = tc_idx
            all_test_cases.append(tc_with_source)
    for i, tc1 in enumerate(all_test_cases):
        for j, tc2 in enumerate(all_test_cases[i + 1 :], i + 1):
            title_sim = calculate_text_similarity(
                tc1.get("test_case_title", ""), tc2.get("test_case_title", "")
            )
            desc_sim = calculate_text_similarity(
                tc1.get("test_case_description", ""),
                tc2.get("test_case_description", ""),
            )
            steps_sim = calculate_test_steps_similarity(tc1, tc2)
            expected_sim = calculate_text_similarity(
                tc1.get("expected_result", ""), tc2.get("expected_result", "")
            )
            overall_sim = calculate_overall_test_case_similarity(tc1, tc2)
            if overall_sim >= threshold:
                test_case_similarities.append(
                    {
                        "test_case1": {
                            "test_case_id": tc1.get("test_case_id", "unknown"),
                            "title": tc1.get("test_case_title", ""),
                            "description": tc1.get("test_case_description", ""),
                            "user_story_id": tc1.get("source_user_story_id", "unknown"),
                            "user_story_title": tc1.get("source_user_story_title", ""),
                            "index": i,
                            "source_story_index": tc1.get("source_story_index"),
                            "source_tc_index": tc1.get("source_tc_index"),
                        },
                        "test_case2": {
                            "test_case_id": tc2.get("test_case_id", "unknown"),
                            "title": tc2.get("test_case_title", ""),
                            "description": tc2.get("test_case_description", ""),
                            "user_story_id": tc2.get("source_user_story_id", "unknown"),
                            "user_story_title": tc2.get("source_user_story_title", ""),
                            "index": j,
                            "source_story_index": tc2.get("source_story_index"),
                            "source_tc_index": tc2.get("source_tc_index"),
                        },
                        "similarity_scores": {
                            "title": title_sim,
                            "description": desc_sim,
                            "steps": steps_sim,
                            "expected_result": expected_sim,
                            "overall": overall_sim,
                        },
                        "duplicate_reasons": [],
                        "recommendation": "keep_newer" if i < j else "keep_older",
                        "selected_for_removal": False,
                        "removal_choice": None,
                    }
                )
                tc_similarity = test_case_similarities[-1]
                if title_sim > 0.95:
                    tc_similarity["duplicate_reasons"].append(
                        f"Very high title similarity: {title_sim:.3f}"
                    )
                elif title_sim > 0.9:
                    tc_similarity["duplicate_reasons"].append(
                        f"High title similarity: {title_sim:.3f}"
                    )
                if desc_sim > 0.85:
                    tc_similarity["duplicate_reasons"].append(
                        f"Description similarity: {desc_sim:.3f}"
                    )
                if steps_sim > 0.8:
                    tc_similarity["duplicate_reasons"].append(
                        f"Steps similarity: {steps_sim:.3f}"
                    )
                if expected_sim > 0.9:
                    tc_similarity["duplicate_reasons"].append(
                        f"Very high expected result similarity: {expected_sim:.3f}"
                    )
                elif expected_sim > 0.85:
                    tc_similarity["duplicate_reasons"].append(
                        f"High expected result similarity: {expected_sim:.3f}"
                    )
                if title_sim > 0.9 and expected_sim > 0.85:
                    tc_similarity["duplicate_reasons"].append(
                        "High title and expected result similarity combination"
                    )
    summary = {
        "total_user_stories": len(user_stories),
        "total_test_cases": len(all_test_cases),
        "potential_duplicate_stories": len(user_story_similarities),
        "potential_duplicate_test_cases": len(test_case_similarities),
        "similarity_threshold": threshold,
    }
    return {
        "user_story_similarities": user_story_similarities,
        "test_case_similarities": test_case_similarities,
        "summary": summary,
    }


def calculate_acceptance_criteria_similarity(story1, story2):
    try:
        ac1 = story1.get("acceptance_criteria", [])
        ac2 = story2.get("acceptance_criteria", [])
        if isinstance(ac1, list) and isinstance(ac2, list):
            ac1_text = " ".join(ac1)
            ac2_text = " ".join(ac2)
            return calculate_text_similarity(ac1_text, ac2_text)
        else:
            return calculate_text_similarity(str(ac1), str(ac2))
    except Exception as e:
        log.error(f"Error calculating acceptance criteria similarity: {e}")
        return 0.0


def apply_user_selected_deduplication(
    json_data, user_story_removals, test_case_removals
):
    log.info("Applying user-selected deduplication")
    user_stories = json_data.get("user_stories", [])
    if user_story_removals:
        user_story_removals.sort(reverse=True)
        for index in user_story_removals:
            if 0 <= index < len(user_stories):
                removed_story = user_stories.pop(index)
                log.info(
                    f"Removed user story: {removed_story.get('user_story_id', 'unknown')}"
                )
    if test_case_removals:
        removals_by_story = {}
        for removal in test_case_removals:
            story_index = removal.get("story_index")
            tc_index = removal.get("tc_index")
            remove = removal.get("remove", False)
            if story_index not in removals_by_story:
                removals_by_story[story_index] = []
            removals_by_story[story_index].append((tc_index, remove))
        for story_index, tc_removals in removals_by_story.items():
            if 0 <= story_index < len(user_stories):
                story = user_stories[story_index]
                test_cases = story.get("test_cases", [])
                tc_removals.sort(reverse=True)
                for tc_index, remove in tc_removals:
                    if 0 <= tc_index < len(test_cases) and remove:
                        removed_tc = test_cases.pop(tc_index)
                        log.info(
                            f"Removed test case: {removed_tc.get('test_case_id', 'unknown')} from story {story.get('user_story_id', 'unknown')}"
                        )
    json_data["deduplication_results"] = {
        "user_stories_removed": len(user_story_removals),
        "test_cases_removed": len(
            [r for r in test_case_removals if r.get("remove", False)]
        ),
        "applied_at": datetime.now().isoformat(),
        "user_controlled": True,
    }
    return json_data


def analyze_similarities_across_index(index_name, threshold=0.85):
    log.info(f"Starting similarity analysis across index: {index_name}")
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        try:
            from postgresDB.fetch_config import get_app_config_safe
            config_data = get_app_config_safe()
        except Exception as e:
            log.error(f"Error reading Azure config: {e}")
            config_data = {}
        azure_search_config = config_data.get("AzureCognitiveSearch", {})
        search_service = azure_search_config.get(
            "SearchServiceName", "marriottpocsearchservice"
        )
        api_key = azure_search_config.get("SearchAdminKey", "")
        log.info(f"Azure Search Service: {search_service}")
        log.info(f"API Key available: {('Yes' if api_key else 'No')}")
        if not search_service or not api_key:
            log.error("Azure configuration not found")
            return {
                "error": "Azure configuration not found",
                "user_story_similarities": [],
                "test_case_similarities": [],
                "summary": {
                    "total_user_stories": 0,
                    "total_test_cases": 0,
                    "potential_duplicate_stories": 0,
                    "potential_duplicate_test_cases": 0,
                },
            }
        endpoint = f"https://{search_service}.search.windows.net"
        credential = AzureKeyCredential(api_key)
        search_client = SearchClient(
            endpoint=endpoint, index_name=index_name, credential=credential
        )
        log.info(f"Searching for all user stories in index: {index_name}")
        search_results = search_client.search("*", select="*", top=1000)
        user_stories = []
        search_results_list = list(search_results)
        log.info(f"Found {len(search_results_list)} documents in search results")
        debug_info_list = []
        for i, result in enumerate(search_results_list):
            try:
                if i < 3:
                    log.info(f"=== SAMPLE RESULT {i + 1} ===")
                    log.info(f"Search result keys: {list(result.keys())}")
                    result_dict = dict(result)
                    log.info(f"Sample result data: {result_dict}")
                    log.info(f"=== END SAMPLE {i + 1} ===")
                debug_info = {
                    "result_number": i + 1,
                    "total_results": len(search_results_list),
                    "result_keys": list(result.keys()),
                    "content_preview": (
                        str(result.get("content", ""))[:200] + "..."
                        if len(str(result.get("content", ""))) > 200
                        else str(result.get("content", ""))
                    ),
                    "user_story_id": result.get("user_story_id")
                    or result.get("unique_id")
                    or result.get("id")
                    or "unknown",
                    "title": result.get("title")
                    or result.get("user_story_title")
                    or "",
                    "description": result.get("description")
                    or result.get("user_story_description")
                    or "",
                }
                debug_info_list.append(debug_info)
                log.info(f"Processing result {i + 1}/{len(search_results_list)}")
                content = result.get("content", "")
                user_story_id = (
                    result.get("user_story_id")
                    or result.get("unique_id")
                    or result.get("id")
                    or result.get("story_id")
                    or "unknown"
                )
                if user_story_id == "unknown" and content:
                    try:
                        if isinstance(content, str) and content.strip().startswith("{"):
                            content_data = json.loads(content)
                            user_story_id = (
                                content_data.get("user_story_id")
                                or content_data.get("unique_id")
                                or content_data.get("id")
                                or content_data.get("story_id")
                                or "unknown"
                            )
                    except json.JSONDecodeError:
                        pass
                title = (
                    result.get("title")
                    or result.get("user_story_title")
                    or result.get("story_title")
                    or result.get("user_story_title")
                    or ""
                )
                description = (
                    result.get("description")
                    or result.get("user_story_description")
                    or result.get("story_description")
                    or result.get("user_story_description")
                    or ""
                )
                if (not title or not description) and content:
                    try:
                        if isinstance(content, str) and content.strip().startswith("{"):
                            content_data = json.loads(content)
                            if not title:
                                title = (
                                    content_data.get("title")
                                    or content_data.get("user_story_title")
                                    or content_data.get("story_title")
                                    or title
                                )
                            if not description:
                                description = (
                                    content_data.get("description")
                                    or content_data.get("user_story_description")
                                    or content_data.get("story_description")
                                    or description
                                )
                    except json.JSONDecodeError:
                        pass
                if not title and content:
                    lines = content.split("\n")
                    for line in lines:
                        line = line.strip()
                        if (
                            line
                            and (not line.startswith("#"))
                            and (len(line) > 10)
                            and (not line.startswith("{"))
                        ):
                            if len(line) < 100 and (not line.isupper()):
                                title = line
                                break
                test_cases = []
                if content:
                    try:
                        if isinstance(content, str) and content.strip().startswith("{"):
                            content_data = json.loads(content)
                            test_cases = (
                                content_data.get("test_cases")
                                or content_data.get("testcases")
                                or content_data.get("test_case")
                                or content_data.get("testCases")
                                or []
                            )
                        else:
                            test_cases = parse_test_cases_from_text(content)
                            log.info(
                                f"Extracted {len(test_cases)} test cases from text content"
                            )
                    except json.JSONDecodeError:
                        test_cases = parse_test_cases_from_text(content)
                        log.info(
                            f"Extracted {len(test_cases)} test cases from text content (JSON decode failed)"
                        )
                if not test_cases:
                    raw_test_cases = (
                        result.get("test_cases")
                        or result.get("testcases")
                        or result.get("test_case")
                        or result.get("testCases")
                        or result.get("test_cases_list")
                        or result.get("testcase_list")
                        or []
                    )
                    if raw_test_cases:
                        if isinstance(raw_test_cases, list):
                            for tc in raw_test_cases:
                                if isinstance(tc, dict):
                                    tc_id = (
                                        tc.get("test_case_id")
                                        or tc.get("id")
                                        or tc.get("testcase_id")
                                        or f"tc_{len(test_cases) + 1}"
                                    )
                                    tc_title = (
                                        tc.get("test_case_title")
                                        or tc.get("title")
                                        or tc.get("testcase_title")
                                        or tc.get("test_case_title")
                                        or tc.get("summary")
                                        or tc.get("name")
                                        or tc.get("test_case_name")
                                        or "Unknown"
                                    )
                                    tc_desc = (
                                        tc.get("test_case_description")
                                        or tc.get("description")
                                        or tc.get("testcase_description")
                                        or tc.get("test_case_description")
                                        or ""
                                    )
                                    tc_steps = (
                                        tc.get("test_steps")
                                        or tc.get("steps")
                                        or tc.get("testcase_steps")
                                        or tc.get("test_steps")
                                        or {"plain_english": [], "bdd": []}
                                    )
                                    tc_expected = (
                                        tc.get("expected_result")
                                        or tc.get("expected")
                                        or tc.get("result")
                                        or tc.get("expected_result")
                                        or ""
                                    )
                                    test_cases.append(
                                        {
                                            "test_case_id": tc_id,
                                            "test_case_title": tc_title,
                                            "test_case_description": tc_desc,
                                            "test_steps": tc_steps,
                                            "expected_result": tc_expected,
                                        }
                                    )
                                elif isinstance(tc, str):
                                    parsed_tc = parse_test_cases_from_text(tc)
                                    test_cases.extend(parsed_tc)
                        log.info(
                            f"Extracted {len(test_cases)} test cases from raw fields"
                        )
                if not test_cases and content:
                    test_case_count = count_test_cases_in_content(content)
                    if test_case_count > 0:
                        test_cases = []
                        doc_id = result.get("id", "")
                        base_id = (
                            doc_id.split("_")[0]
                            if doc_id and "_" in doc_id
                            else doc_id or "extracted_tc"
                        )
                        for i in range(test_case_count):
                            test_case_id = (
                                f"{base_id}_{i + 1}"
                                if base_id != "extracted_tc"
                                else f"extracted_tc_{i + 1}"
                            )
                            test_cases.append(
                                {
                                    "test_case_id": test_case_id,
                                    "test_case_title": f"Test Case {test_case_id}",
                                    "test_case_description": "Test case extracted from content",
                                    "test_steps": {"plain_english": [], "bdd": []},
                                    "expected_result": "",
                                    "source_document_id": doc_id,
                                    "content": content,
                                }
                            )
                        log.info(
                            f"Created {len(test_cases)} placeholder test cases based on content analysis"
                        )
                    else:
                        log.info(
                            "No test case IDs found in content, creating single test case from content"
                        )
                        test_case_info = extract_test_case_info_from_content(content)
                        doc_id = result.get("id", "")
                        actual_test_case_id = None
                        if doc_id and "_" in doc_id:
                            parts = doc_id.split("_")
                            if parts:
                                actual_test_case_id = parts[0]
                        if not actual_test_case_id:
                            actual_test_case_id = test_case_info.get("test_case_id")
                        if not actual_test_case_id and content:
                            qtm_patterns = [
                                "QTM-TC-\\d+",
                                "TC-\\d+",
                                "Test Case\\s+(\\w+-\\w+-\\d+)",
                                "ID:\\s*(QTM-TC-\\d+)",
                                "Test Case ID:\\s*(QTM-TC-\\d+)",
                            ]
                            for pattern in qtm_patterns:
                                match = re.search(pattern, content, re.IGNORECASE)
                                if match:
                                    actual_test_case_id = (
                                        match.group(0)
                                        if "group" not in dir(match)
                                        else match.group(1)
                                    )
                                    break
                        if not actual_test_case_id:
                            actual_test_case_id = (
                                doc_id or f"extracted_tc_{len(test_cases) + 1}"
                            )
                        if actual_test_case_id == "extracted_tc":
                            actual_test_case_id = f"extracted_tc_{len(test_cases) + 1}"
                        elif actual_test_case_id and "QTM-TC-" in actual_test_case_id:
                            pass
                        elif actual_test_case_id and doc_id and ("QTM-TC-" in doc_id):
                            actual_test_case_id = (
                                doc_id.split("_")[0] if "_" in doc_id else doc_id
                            )
                        actual_title = test_case_info.get("title", "")
                        if not actual_title:
                            title_patterns = [
                                "Title:\\s*(.+)",
                                "(P\\d+:\\s*.+)",
                                "QTM-TC-\\d+[:\\s]*(.+)",
                                "Test Case:\\s*(.+)",
                                "TC[:\\s]*(.+)",
                            ]
                            for pattern in title_patterns:
                                match = re.search(pattern, content, re.IGNORECASE)
                                if match:
                                    actual_title = match.group(1).strip()
                                    break
                        if not actual_title:
                            lines = content.split("\n")
                            for line in lines:
                                line = line.strip()
                                if (
                                    line
                                    and (not line.startswith("#"))
                                    and (not line.startswith("//"))
                                    and (len(line) > 10)
                                    and (not line.startswith("{"))
                                    and (not line.startswith("["))
                                    and (
                                        not any(
                                            (
                                                keyword in line.lower()
                                                for keyword in [
                                                    "precondition",
                                                    "step",
                                                    "expected",
                                                    "result",
                                                    "given",
                                                    "when",
                                                    "then",
                                                    "description",
                                                ]
                                            )
                                        )
                                    )
                                ):
                                    if len(line) < 150 and (not line.isupper()):
                                        actual_title = line
                                        break
                        if not actual_title:
                            if actual_test_case_id and "QTM-TC-" in actual_test_case_id:
                                actual_title = f"Test Case {actual_test_case_id}"
                            elif (
                                actual_test_case_id
                                and actual_test_case_id != "extracted_tc"
                            ):
                                actual_title = f"Test Case {actual_test_case_id}"
                            else:
                                actual_title = "Test Case from Content"
                        test_steps = test_case_info.get("test_steps", [])
                        if not test_steps:
                            step_patterns = [
                                "\\d+\\.\\s*(.+)",
                                "Step\\s*\\d+:\\s*(.+)",
                                "Given\\s*(.+)",
                                "When\\s*(.+)",
                                "Then\\s*(.+)",
                            ]
                            for pattern in step_patterns:
                                matches = re.findall(pattern, content, re.IGNORECASE)
                                test_steps.extend(matches)
                        expected_result = test_case_info.get("expected_result", "")
                        if not expected_result:
                            expected_patterns = [
                                "Expected Result:\\s*(.+)",
                                "Expected:\\s*(.+)",
                                "Result:\\s*(.+)",
                                "Expected Outcome:\\s*(.+)",
                            ]
                            for pattern in expected_patterns:
                                match = re.search(pattern, content, re.IGNORECASE)
                                if match:
                                    expected_result = match.group(1).strip()
                                    break
                        test_cases.append(
                            {
                                "test_case_id": actual_test_case_id,
                                "test_case_title": actual_title,
                                "test_case_description": test_case_info.get(
                                    "description", ""
                                ),
                                "test_steps": {"plain_english": test_steps, "bdd": []},
                                "expected_result": expected_result,
                            }
                        )
                        if "_" in doc_id:
                            actual_test_case_id = doc_id.split("_")[0]
                        elif doc_id:
                            actual_test_case_id = doc_id
                        if not actual_test_case_id:
                            actual_test_case_id = test_case_info.get("test_case_id")
                        if not actual_test_case_id:
                            actual_test_case_id = user_story_id
                        if (
                            not actual_test_case_id
                            or actual_test_case_id == "extracted_tc"
                        ):
                            actual_test_case_id = f"TC_{user_story_id}"
                        extracted_title = test_case_info.get("title", "")
                        if not extracted_title and content:
                            lines = content.split("\n")
                            for line in lines:
                                line = line.strip()
                                if (
                                    line
                                    and (not line.startswith("#"))
                                    and (not line.startswith("//"))
                                    and (len(line) > 10)
                                    and (not line.startswith("{"))
                                    and (not line.startswith("["))
                                    and (
                                        not any(
                                            (
                                                keyword in line.lower()
                                                for keyword in [
                                                    "precondition",
                                                    "step",
                                                    "expected",
                                                    "result",
                                                    "given",
                                                    "when",
                                                    "then",
                                                ]
                                            )
                                        )
                                    )
                                ):
                                    if len(line) < 150 and (not line.isupper()):
                                        extracted_title = line[:100]
                                        break
                        if not extracted_title and doc_id:
                            if "QTM-TC-" in doc_id:
                                extracted_title = f"Test Case {doc_id}"
                            elif "_" in doc_id:
                                extracted_title = f"Test Case {doc_id.split('_')[0]}"
                            else:
                                extracted_title = f"Test Case {doc_id}"
                        test_cases = [
                            {
                                "test_case_id": actual_test_case_id,
                                "test_case_title": extracted_title
                                or actual_title
                                or f"Test Case from {user_story_id}",
                                "test_case_description": (
                                    content[:200] + "..."
                                    if len(content) > 200
                                    else content
                                ),
                                "test_steps": {
                                    "plain_english": test_case_info.get(
                                        "test_steps", [content]
                                    ),
                                    "bdd": [],
                                },
                                "expected_result": test_case_info.get(
                                    "expected_result", ""
                                ),
                                "source_document_id": doc_id,
                                "content": content,
                            }
                        ]
                if (
                    user_story_id == "US_202507241109431"
                    or user_story_id == "QTM-TC-26957"
                ):
                    log.info(
                        f"[DEBUG] {user_story_id}: Raw test_cases field: {result.get('test_cases')}"
                    )
                    log.info(
                        f"[DEBUG] {user_story_id}: Raw testcases field: {result.get('testcases')}"
                    )
                    log.info(
                        f"[DEBUG] {user_story_id}: Raw test_case field: {result.get('test_case')}"
                    )
                    log.info(
                        f"[DEBUG] {user_story_id}: Raw testCases field: {result.get('testCases')}"
                    )
                    log.info(
                        f"[DEBUG] {user_story_id}: Raw content field: {(result.get('content')[:500] if result.get('content') else 'None')}"
                    )
                    log.info(
                        f"[DEBUG] {user_story_id}: Content length: {len(result.get('content', ''))}"
                    )
                    log.info(
                        f"[DEBUG] {user_story_id}: Extracted test_cases count: {len(test_cases)}"
                    )
                    log.info(f"[DEBUG] {user_story_id}: Test cases: {test_cases}")
                    for i, tc in enumerate(test_cases):
                        log.info(
                            f"[DEBUG] {user_story_id}: Test case {i + 1} - ID: {tc.get('test_case_id')}, Title: {tc.get('test_case_title')}"
                        )
                        log.info(
                            f"[DEBUG] {user_story_id}: Test case {i + 1} - Steps: {tc.get('test_steps', {}).get('plain_english', [])}"
                        )
                        log.info(
                            f"[DEBUG] {user_story_id}: Test case {i + 1} - Expected: {tc.get('expected_result')}"
                        )
                    if user_story_id == "QTM-TC-26957":
                        log.info(
                            f"[DEBUG] QTM-TC-26957: Content contains 'QTM-TC-26957': {'QTM-TC-26957' in str(result.get('content', ''))}"
                        )
                        log.info(
                            f"[DEBUG] QTM-TC-26957: Content contains 'test case': {'test case' in str(result.get('content', '')).lower()}"
                        )
                        log.info(
                            f"[DEBUG] QTM-TC-26957: Content contains 'testcase': {'testcase' in str(result.get('content', '')).lower()}"
                        )
                        test_case_count = count_test_cases_in_content(
                            result.get("content", "")
                        )
                        log.info(
                            f"[DEBUG] QTM-TC-26957: Test case count in content: {test_case_count}"
                        )
                acceptance_criteria = (
                    result.get("acceptance_criteria")
                    or result.get("acceptance_criteria_list")
                    or result.get("criteria")
                    or []
                )
                if not acceptance_criteria and content:
                    try:
                        if isinstance(content, str) and content.strip().startswith("{"):
                            content_data = json.loads(content)
                            acceptance_criteria = (
                                content_data.get("acceptance_criteria")
                                or content_data.get("acceptance_criteria_list")
                                or content_data.get("criteria")
                                or acceptance_criteria
                            )
                    except json.JSONDecodeError:
                        pass
                user_story = {
                    "user_story_id": user_story_id,
                    "title": title,
                    "description": description,
                    "acceptance_criteria": acceptance_criteria,
                    "test_cases": test_cases,
                    "source_index": index_name,
                    "source_document_id": result.get("id", ""),
                }
                user_stories.append(user_story)
                log.info(
                    f"Successfully processed user story: {user_story['user_story_id']} with {len(user_story['test_cases'])} test cases"
                )
                log.info(f"Title: {user_story['title'][:50]}...")
                if test_cases:
                    for i, tc in enumerate(test_cases[:2]):
                        log.info(
                            f"  TC {i + 1}: id='{tc.get('test_case_id', 'Unknown')}', title='{tc.get('test_case_title', 'Unknown')}', expected='{tc.get('expected_result', 'Unknown')[:50]}...'"
                        )
                else:
                    log.warning(f"  No test cases found for user story {user_story_id}")
                if test_cases:
                    for i, tc in enumerate(test_cases[:1]):
                        log.info(f"  DEBUG TC {i + 1} Title Extraction:")
                        log.info(
                            f"    - Raw title field: '{tc.get('test_case_title', 'Not found')}'"
                        )
                        log.info(
                            f"    - Document ID: '{result.get('id', 'Not found')}'"
                        )
                        log.info(
                            f"    - Content preview: '{(content[:200] if content else 'No content')}...'"
                        )
            except Exception as e:
                log.error(f"Error processing search result {i + 1}: {e}")
                log.error(
                    f"Result keys: {(list(result.keys()) if result else 'No result')}"
                )
                continue
        log.info(f"Total user stories found: {len(user_stories)}")
        if not user_stories:
            log.warning("No user stories found in the index")
            return {
                "user_story_similarities": [],
                "test_case_similarities": [],
                "summary": {
                    "total_user_stories": 0,
                    "total_test_cases": 0,
                    "potential_duplicate_stories": 0,
                    "potential_duplicate_test_cases": 0,
                },
            }
        log.info("Analyzing user story similarities...")
        user_story_similarities = []
        all_user_story_info = []
        for i, story in enumerate(user_stories):
            all_user_story_info.append(
                {
                    "user_story_id": story.get("user_story_id", "unknown"),
                    "title": story.get("title", ""),
                    "description": story.get("description", ""),
                    "test_case_count": len(story.get("test_cases", [])),
                    "index": i,
                    "source_document_id": story.get("source_document_id", ""),
                    "has_duplicates": False,
                    "duplicate_count": 0,
                    "similar_stories": [],
                }
            )
        for i, story1 in enumerate(user_stories):
            log.info(
                f"Comparing user story {i + 1}/{len(user_stories)}: {story1.get('user_story_id', 'unknown')}"
            )
            for j, story2 in enumerate(user_stories[i + 1 :], i + 1):
                similarity = calculate_user_story_similarity(story1, story2)
                if similarity >= threshold:
                    log.info(
                        f"Found similar user stories: {story1.get('user_story_id')} vs {story2.get('user_story_id')} (similarity: {similarity:.3f})"
                    )
                    all_user_story_info[i]["has_duplicates"] = True
                    all_user_story_info[i]["duplicate_count"] += 1
                    all_user_story_info[i]["similar_stories"].append(
                        story2.get("user_story_id", "unknown")
                    )
                    all_user_story_info[j]["has_duplicates"] = True
                    all_user_story_info[j]["duplicate_count"] += 1
                    all_user_story_info[j]["similar_stories"].append(
                        story1.get("user_story_id", "unknown")
                    )
                    user_story_similarities.append(
                        {
                            "story1": {
                                "user_story_id": story1.get("user_story_id", "unknown"),
                                "title": story1.get("title", ""),
                                "description": story1.get("description", ""),
                                "test_case_count": len(story1.get("test_cases", [])),
                                "index": i,
                                "source_document_id": story1.get(
                                    "source_document_id", ""
                                ),
                            },
                            "story2": {
                                "user_story_id": story2.get("user_story_id", "unknown"),
                                "title": story2.get("title", ""),
                                "description": story2.get("description", ""),
                                "test_case_count": len(story2.get("test_cases", [])),
                                "index": j,
                                "source_document_id": story2.get(
                                    "source_document_id", ""
                                ),
                            },
                            "similarity_score": similarity,
                            "similarity_breakdown": {
                                "title_similarity": calculate_text_similarity(
                                    story1.get("title", ""), story2.get("title", "")
                                ),
                                "description_similarity": calculate_text_similarity(
                                    story1.get("description", ""),
                                    story2.get("description", ""),
                                ),
                                "acceptance_criteria_similarity": calculate_acceptance_criteria_similarity(
                                    story1, story2
                                ),
                            },
                            "recommendation": "keep_newer" if i < j else "keep_older",
                            "selected_for_removal": False,
                            "removal_choice": None,
                        }
                    )
        log.info(
            f"Found {len(user_story_similarities)} potential duplicate user stories"
        )
        log.info("Analyzing test case similarities...")
        test_case_similarities = []
        all_test_cases = []
        for story_idx, story in enumerate(user_stories):
            story_id = story.get("user_story_id", "unknown")
            test_cases = story.get("test_cases", [])
            if isinstance(test_cases, str):
                test_cases = [
                    {
                        "test_case_id": "extracted",
                        "test_case_title": test_cases,
                        "test_case_description": test_cases,
                    }
                ]
            elif not isinstance(test_cases, list):
                test_cases = []
            for tc_idx, tc in enumerate(test_cases):
                if isinstance(tc, str):
                    tc = {
                        "test_case_id": "extracted",
                        "test_case_title": tc,
                        "test_case_description": tc,
                    }
                elif not isinstance(tc, dict):
                    tc = {
                        "test_case_id": "extracted",
                        "test_case_title": str(tc),
                        "test_case_description": str(tc),
                    }
                tc_with_source = tc.copy()
                tc_with_source["source_user_story_id"] = story_id
                tc_with_source["source_user_story_title"] = story.get("title", "")
                tc_with_source["source_story_index"] = story_idx
                tc_with_source["source_tc_index"] = tc_idx
                tc_with_source["source_document_id"] = story.get(
                    "source_document_id", ""
                )
                for result in search_results_list:
                    if result.get("user_story_id") == story_id or result.get(
                        "id"
                    ) == story.get("source_document_id", ""):
                        tc_with_source["content"] = result.get("content", "")
                        break
                all_test_cases.append(tc_with_source)
        log.info(f"Total test cases found: {len(all_test_cases)}")
        if all_test_cases:
            sample_tc = all_test_cases[0]
            log.info(f"Sample test case structure: {list(sample_tc.keys())}")
            log.info(f"Sample test case ID: {sample_tc.get('test_case_id', 'unknown')}")
            log.info(
                f"Sample test case title: {sample_tc.get('test_case_title', 'unknown')[:100]}..."
            )
        comparison_count = 0
        total_comparisons = len(all_test_cases) * (len(all_test_cases) - 1) // 2
        for i, tc1 in enumerate(all_test_cases):
            if i % 10 == 0:
                log.info(
                    f"Test case comparison progress: {comparison_count}/{total_comparisons}"
                )
            for j, tc2 in enumerate(all_test_cases[i + 1 :], i + 1):
                comparison_count += 1
                if tc1.get("test_case_id") == tc2.get("test_case_id"):
                    continue
                content1 = tc1.get("content", "")
                content2 = tc2.get("content", "")
                if content1 and content2:
                    component_similarity = calculate_content_component_similarity(
                        content1, content2
                    )
                    title_sim = component_similarity["title_similarity"]
                    desc_sim = component_similarity["description_similarity"]
                    steps_sim = component_similarity["steps_similarity"]
                    expected_sim = component_similarity["expected_similarity"]
                    overall_sim = component_similarity["overall_similarity"]
                    tc1["extracted_components"] = component_similarity["components1"]
                    tc2["extracted_components"] = component_similarity["components2"]
                else:
                    title_sim = calculate_text_similarity(
                        tc1.get("test_case_title", ""), tc2.get("test_case_title", "")
                    )
                    desc_sim = calculate_text_similarity(
                        tc1.get("test_case_description", ""),
                        tc2.get("test_case_description", ""),
                    )
                    steps_sim = calculate_test_steps_similarity(tc1, tc2)
                    expected_sim = calculate_text_similarity(
                        tc1.get("expected_result", ""), tc2.get("expected_result", "")
                    )
                    overall_sim = calculate_overall_test_case_similarity(tc1, tc2)
                duplicate_reasons = []
                if title_sim > 0.95:
                    duplicate_reasons.append(
                        f"Very high title similarity: {title_sim:.3f}"
                    )
                elif title_sim > 0.9:
                    duplicate_reasons.append(f"High title similarity: {title_sim:.3f}")
                if desc_sim > 0.85:
                    duplicate_reasons.append(f"Description similarity: {desc_sim:.3f}")
                if steps_sim > 0.8:
                    duplicate_reasons.append(f"Steps similarity: {steps_sim:.3f}")
                if expected_sim > 0.9:
                    duplicate_reasons.append(
                        f"Very high expected result similarity: {expected_sim:.3f}"
                    )
                elif expected_sim > 0.85:
                    duplicate_reasons.append(
                        f"High expected result similarity: {expected_sim:.3f}"
                    )
                if title_sim > 0.9 and expected_sim > 0.85:
                    duplicate_reasons.append(
                        "High title and expected result similarity combination"
                    )
                if overall_sim > 0.8:
                    duplicate_reasons.append(f"Overall similarity: {overall_sim:.3f}")
                is_duplicate = False
                if steps_sim >= 1.0:
                    is_duplicate = True
                    duplicate_reasons.append(f"EXACT STEPS MATCH: {steps_sim:.3f}")
                elif overall_sim > 0.85:
                    is_duplicate = True
                    duplicate_reasons.append(
                        f"High overall similarity: {overall_sim:.3f}"
                    )
                elif len(duplicate_reasons) >= 2:
                    is_duplicate = True
                    duplicate_reasons.append("Multiple criteria match")
                elif title_sim >= 0.95:
                    is_duplicate = True
                    duplicate_reasons.append(
                        f"Very high title similarity: {title_sim:.3f}"
                    )
                if is_duplicate:
                    log.info(
                        f"Found similar test cases: {tc1.get('test_case_id')} vs {tc2.get('test_case_id')} (similarity: {overall_sim:.3f})"
                    )
                    story1_id = tc1.get("source_user_story_id", "unknown")
                    story2_id = tc2.get("source_user_story_id", "unknown")
                    story1_info = next(
                        (
                            s
                            for s in user_stories
                            if s.get("user_story_id") == story1_id
                        ),
                        {},
                    )
                    story2_info = next(
                        (
                            s
                            for s in user_stories
                            if s.get("user_story_id") == story2_id
                        ),
                        {},
                    )
                    test_case_similarities.append(
                        {
                            "user_story_id_1": story1_id,
                            "user_story_title_1": story1_info.get("title", ""),
                            "user_story_description_1": story1_info.get(
                                "description", ""
                            ),
                            "user_story_id_2": story2_id,
                            "user_story_title_2": story2_info.get("title", ""),
                            "user_story_description_2": story2_info.get(
                                "description", ""
                            ),
                            "test_cases_user_story_1": len(
                                story1_info.get("test_cases", [])
                            ),
                            "test_cases_user_story_2": len(
                                story2_info.get("test_cases", [])
                            ),
                            "test_case1": {
                                "test_case_id": tc1.get("test_case_id", "unknown"),
                                "title": tc1.get("test_case_title", "") or "Unknown",
                                "description": tc1.get("test_case_description", ""),
                                "user_story_id": story1_id,
                                "user_story_title": story1_info.get("title", "")
                                or "Unknown",
                                "index": i,
                                "source_story_index": tc1.get("source_story_index"),
                                "source_tc_index": tc1.get("source_tc_index"),
                                "source_document_id": tc1.get("source_document_id", ""),
                            },
                            "test_case2": {
                                "test_case_id": tc2.get("test_case_id", "unknown"),
                                "title": tc2.get("test_case_title", "") or "Unknown",
                                "description": tc2.get("test_case_description", ""),
                                "user_story_id": story2_id,
                                "user_story_title": story2_info.get("title", "")
                                or "Unknown",
                                "index": j,
                                "source_story_index": tc2.get("source_story_index"),
                                "source_tc_index": tc2.get("source_tc_index"),
                                "source_document_id": tc2.get("source_document_id", ""),
                            },
                            "similarity_scores": {
                                "title": title_sim,
                                "description": desc_sim,
                                "steps": steps_sim,
                                "expected_result": expected_sim,
                                "overall": overall_sim,
                            },
                            "duplicate_reasons": duplicate_reasons,
                            "recommendation": "keep_newer" if i < j else "keep_older",
                            "selected_for_removal": False,
                            "removal_choice": None,
                        }
                    )
        log.info(f"Found {len(test_case_similarities)} potential duplicate test cases")
        summary = {
            "total_user_stories": len(user_stories),
            "total_test_cases": len(all_test_cases),
            "potential_duplicate_stories": len(user_story_similarities),
            "potential_duplicate_test_cases": len(test_case_similarities),
            "similarity_threshold": threshold,
            "index_name": index_name,
        }
        log.info(f"Similarity analysis completed. Summary: {summary}")
        all_test_case_details = {}
        for story in user_stories:
            story_id = story.get("user_story_id", "unknown")
            test_cases = story.get("test_cases", [])
            if isinstance(test_cases, str):
                test_cases = [
                    {
                        "test_case_id": "extracted",
                        "test_case_title": test_cases,
                        "test_case_description": test_cases,
                    }
                ]
            elif not isinstance(test_cases, list):
                test_cases = []
            for tc in test_cases:
                if isinstance(tc, str):
                    tc = {
                        "test_case_id": "extracted",
                        "test_case_title": tc,
                        "test_case_description": tc,
                    }
                elif not isinstance(tc, dict):
                    tc = {
                        "test_case_id": "extracted",
                        "test_case_title": str(tc),
                        "test_case_description": str(tc),
                    }
                tc_id = tc.get("test_case_id", "unknown")
                if tc_id not in all_test_case_details:
                    all_test_case_details[tc_id] = {
                        "test_case": tc,
                        "user_story_id": story_id,
                        "user_story_title": story.get("title", ""),
                        "duplicate_count": 0,
                        "similar_test_cases": [],
                    }
        for similarity in test_case_similarities:
            tc1_id = similarity["test_case1"]["test_case_id"]
            tc2_id = similarity["test_case2"]["test_case_id"]
            if tc1_id in all_test_case_details:
                all_test_case_details[tc1_id]["duplicate_count"] += 1
                all_test_case_details[tc1_id]["similar_test_cases"].append(
                    {
                        "similar_tc_id": tc2_id,
                        "similarity_score": similarity["similarity_scores"]["overall"],
                    }
                )
            if tc2_id in all_test_case_details:
                all_test_case_details[tc2_id]["duplicate_count"] += 1
                all_test_case_details[tc2_id]["similar_test_cases"].append(
                    {
                        "similar_tc_id": tc1_id,
                        "similarity_score": similarity["similarity_scores"]["overall"],
                    }
                )
        return {
            "user_story_similarities": user_story_similarities,
            "test_case_similarities": test_case_similarities,
            "test_case_details": all_test_case_details,
            "all_user_story_info": all_user_story_info,
            "summary": summary,
            "debug_info": debug_info_list,
        }
    except Exception as e:
        log.error(f"Error in analyze_similarities_across_index: {e}")
        return {
            "error": str(e),
            "user_story_similarities": [],
            "test_case_similarities": [],
            "summary": {
                "total_user_stories": 0,
                "total_test_cases": 0,
                "potential_duplicate_stories": 0,
                "potential_duplicate_test_cases": 0,
            },
        }


def get_azure_config():
    try:
        from postgresDB.fetch_config import get_app_config_safe
        config_data = get_app_config_safe()
        azure_search_config = config_data.get("AzureCognitiveSearch", {})
        return {
            "search_service": azure_search_config.get(
                "SearchServiceName", "marriottpocsearchservice"
            ),
            "api_key": azure_search_config.get("SearchAdminKey", ""),
            "default_index": azure_search_config.get("IndexName", "tcop2"),
        }
    except Exception as e:
        log.error(f"Error reading Azure config: {e}")
        return {
            "search_service": "marriottpocsearchservice",
            "api_key": "",
            "default_index": "tcop2",
        }


def extract_content_components(content: str):
    if not content:
        return {"title": "", "description": "", "steps": [], "expected_result": ""}
    content_str = str(content)
    title = ""
    title_patterns = [
        "Title:\\s*(.+)",
        "(P\\d+:\\s*.+)",
        "Test Case:\\s*(.+)",
        "TC[:\\s]*(.+)",
        "QTM-TC-\\d+[:\\s]*(.+)",
        "Summary:\\s*(.+)",
        "Name:\\s*(.+)",
    ]
    for pattern in title_patterns:
        match = re.search(pattern, content_str, re.IGNORECASE | re.MULTILINE)
        if match:
            title = match.group(1).strip()
            break
    if not title:
        lines = content_str.split("\n")
        for line in lines:
            line = line.strip()
            if (
                line
                and (not line.startswith("#"))
                and (not line.startswith("//"))
                and (len(line) > 10)
                and (not line.startswith("{"))
                and (not line.startswith("["))
                and (
                    not any(
                        (
                            keyword in line.lower()
                            for keyword in [
                                "precondition",
                                "step",
                                "expected",
                                "result",
                                "given",
                                "when",
                                "then",
                                "description",
                            ]
                        )
                    )
                )
            ):
                if len(line) < 150 and (not line.isupper()):
                    title = line
                    break
    description = ""
    desc_patterns = ["Description:\\s*(.+)", "Desc:\\s*(.+)", "Objective:\\s*(.+)"]
    for pattern in desc_patterns:
        match = re.search(pattern, content_str, re.IGNORECASE | re.MULTILINE)
        if match:
            description = match.group(1).strip()
            break
    steps = []
    step_patterns = [
        "\\d+\\.\\s*(.+)",
        "Step\\s*\\d+:\\s*(.+)",
        "Given\\s*(.+)",
        "When\\s*(.+)",
        "Then\\s*(.+)",
    ]
    for pattern in step_patterns:
        matches = re.findall(pattern, content_str, re.IGNORECASE | re.MULTILINE)
        if matches:
            steps = [step.strip() for step in matches if step.strip()]
            break
    if not steps:
        steps_section_pattern = "Steps:\\s*(.*?)(?=\\n\\n|\\nExpected|\\nResult|$)"
        steps_match = re.search(
            steps_section_pattern, content_str, re.IGNORECASE | re.DOTALL
        )
        if steps_match:
            steps_text = steps_match.group(1).strip()
            step_lines = re.split("\\d+\\.\\s*", steps_text)
            steps = [step.strip() for step in step_lines if step.strip()]
    expected_result = ""
    expected_patterns = [
        "Expected Result:\\s*(.+)",
        "Expected Outcome:\\s*(.+)",
        "Expected:\\s*(.+)",
        "Result:\\s*(.+)",
    ]
    for pattern in expected_patterns:
        match = re.search(pattern, content_str, re.IGNORECASE | re.MULTILINE)
        if match:
            expected_result = match.group(1).strip()
            break
    if not expected_result:
        sections = content_str.split("\n\n")
        for section in sections:
            if any(
                (
                    keyword in section.lower()
                    for keyword in ["expected", "result", "outcome", "should"]
                )
            ):
                cleaned_section = re.sub(
                    "^(Expected|Result|Outcome):\\s*",
                    "",
                    section.strip(),
                    flags=re.IGNORECASE,
                )
                if cleaned_section and len(cleaned_section) > 10:
                    expected_result = cleaned_section
                    break
        if not expected_result:
            lines = content_str.split("\n")
            for line in lines:
                line = line.strip().lower()
                if "expected" in line or "result" in line:
                    expected_result = line
                    break
    return {
        "title": title,
        "description": description,
        "steps": steps,
        "expected_result": expected_result,
    }


def calculate_content_component_similarity(content1: str, content2: str):
    try:
        components1 = extract_content_components(content1)
        components2 = extract_content_components(content2)
        title_sim = calculate_text_similarity(
            components1["title"], components2["title"]
        )
        desc_sim = calculate_text_similarity(
            components1["description"], components2["description"]
        )
        steps1_text = " ".join(components1["steps"])
        steps2_text = " ".join(components2["steps"])
        steps_sim = calculate_text_similarity(steps1_text, steps2_text)
        expected_sim = calculate_text_similarity(
            components1["expected_result"], components2["expected_result"]
        )
        overall_sim = (
            title_sim * 0.35 + desc_sim * 0.25 + steps_sim * 0.25 + expected_sim * 0.15
        )
        return {
            "title_similarity": title_sim,
            "description_similarity": desc_sim,
            "steps_similarity": steps_sim,
            "expected_similarity": expected_sim,
            "overall_similarity": overall_sim,
            "components1": components1,
            "components2": components2,
        }
    except Exception as e:
        log.error(f"Error calculating content component similarity: {e}")
        return {
            "title_similarity": 0.0,
            "description_similarity": 0.0,
            "steps_similarity": 0.0,
            "expected_similarity": 0.0,
            "overall_similarity": 0.0,
            "components1": {},
            "components2": {},
        }


def calculate_text_similarity(text1, text2):
    try:
        text1_clean = str(text1).strip().lower()
        text2_clean = str(text2).strip().lower()
        if not text1_clean or not text2_clean:
            return 0.0
        if text1_clean == text2_clean:
            return 1.0
        vectorizer = TfidfVectorizer(
            lowercase=True, stop_words="english", ngram_range=(1, 2), max_features=1000
        )
        tfidf_matrix = vectorizer.fit_transform([text1_clean, text2_clean])
        similarity = cosine_similarity(tfidf_matrix[0:1], tfidf_matrix[1:2])[0][0]
        return round(similarity, 4)
    except Exception as e:
        log.error(f"Error calculating text similarity: {e}")
        return 0.0


def parse_test_cases_from_text(content):
    try:
        test_cases = []
        lines = content.split("\n")
        current_test_case = None
        for line in lines:
            line = line.strip()
            test_case_id = extract_test_case_id(line)
            if test_case_id and test_case_id != "extracted_tc":
                if current_test_case:
                    test_cases.append(current_test_case)
                current_test_case = {
                    "test_case_id": test_case_id,
                    "test_case_title": line,
                    "test_case_description": "",
                    "test_steps": {"plain_english": [], "bdd": []},
                    "expected_result": "",
                }
            elif current_test_case:
                if "expected" in line.lower() or "result" in line.lower():
                    current_test_case["expected_result"] = line
                elif any(
                    (
                        keyword in line.lower()
                        for keyword in [
                            "step",
                            "action",
                            "click",
                            "enter",
                            "verify",
                            "navigate",
                            "check",
                            "validate",
                            "test",
                            "perform",
                            "execute",
                            "run",
                        ]
                    )
                ):
                    current_test_case["test_steps"]["plain_english"].append(line)
                elif line and (not line.startswith("#")):
                    if not current_test_case["test_case_description"]:
                        current_test_case["test_case_description"] = line
        if current_test_case:
            test_cases.append(current_test_case)
        if not test_cases and content:
            lines = content.split("\n")
            title = "Test Case from Content"
            for line in lines[:5]:
                line = line.strip()
                if line and len(line) < 100 and (not line.startswith("#")):
                    title = line
                    break
            test_cases = [
                {
                    "test_case_id": "extracted_tc",
                    "test_case_title": title,
                    "test_case_description": (
                        content[:500] + "..." if len(content) > 500 else content
                    ),
                    "test_steps": {"plain_english": [content], "bdd": []},
                    "expected_result": "",
                }
            ]
        return test_cases
    except Exception as e:
        log.error(f"Error parsing test cases from text: {e}")
        return []


def count_test_cases_in_content(content):
    try:
        if not content:
            return 0
        import re

        patterns = [
            "QTM-TC-\\d+",
            "TC-?\\d+",
            "[A-Z]+-\\d+",
            "TEST-\\d+",
            "TC_[A-Z0-9_]+",
            "[A-Z]{2,}-\\d+",
            "TC[A-Z0-9_]+",
            "[A-Z]+_[A-Z0-9_]+",
        ]
        all_matches = set()
        for pattern in patterns:
            matches = re.findall(pattern, content, re.IGNORECASE)
            all_matches.update(matches)
        final_matches = set()
        for match in all_matches:
            is_substring = False
            for other_match in all_matches:
                if match != other_match and match in other_match:
                    is_substring = True
                    break
            if not is_substring:
                final_matches.add(match)
        if not final_matches:
            test_keywords = [
                "test case",
                "testcase",
                "test step",
                "expected result",
                "test scenario",
                "verify",
                "validate",
                "check",
                "test",
                "scenario",
                "step",
                "action",
                "given",
                "when",
                "then",
                "precondition",
                "postcondition",
            ]
            content_lower = content.lower()
            if any((keyword in content_lower for keyword in test_keywords)):
                log.info(
                    "Found test case keywords in content but no specific IDs, counting as 1 test case"
                )
                return 1
        log.info(
            f"Found {len(final_matches)} test case IDs in content: {list(final_matches)}"
        )
        return len(final_matches)
    except Exception as e:
        log.error(f"Error counting test cases in content: {e}")
        return 0


def extract_test_case_id(line):
    try:
        import re

        patterns = [
            ("QTM-TC-\\d+", "QTM-TC format"),
            ("TC-?\\d+", "TC format"),
            ("TEST-\\d+", "TEST format"),
            ("TC_[A-Z0-9_]+", "TC_US format"),
            ("[A-Z]{2,}-\\d+", "Generic dash format"),
            ("TC[A-Z0-9_]+", "TC alphanumeric format"),
            ("[A-Z]+_[A-Z0-9_]+", "Underscore format"),
            ("[A-Z]+-\\d+", "Generic alphanumeric format"),
        ]
        for pattern, description in patterns:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                log.debug(f"Found test case ID using {description}: {match.group()}")
                return match.group()
        return "extracted_tc"
    except Exception as e:
        log.error(f"Error extracting test case ID: {e}")
        return "extracted_tc"


def extract_test_case_info_from_content(content: str):
    if not content:
        return {}
    test_case_id = None
    user_story_id = None
    tc_patterns = [
        "QTM-TC-\\d+",
        "TC-\\d+",
        "TEST-\\d+",
        "TC_[A-Z0-9_]+",
        "[A-Z]{2,}-\\d+",
        "TC[A-Z0-9_]+",
        "[A-Z]+_[A-Z0-9_]+",
    ]
    for pattern in tc_patterns:
        matches = re.findall(pattern, content)
        if matches:
            test_case_id = matches[0]
            break
    us_patterns = ["US_\\d+", "US-\\d+", "[A-Z]+-\\d+"]
    for pattern in us_patterns:
        matches = re.findall(pattern, content)
        if matches:
            user_story_id = matches[0]
            break
    title = ""
    title_patterns = [
        "Title:\\s*(.+)",
        "(P\\d+:\\s*.+)",
        "^(.+?)(?:\\n|$)",
        "Test Case:\\s*(.+)",
        "TC[:\\s]*(.+)",
        "QTM-TC-\\d+[:\\s]*(.+)",
        "Summary:\\s*(.+)",
        "Name:\\s*(.+)",
    ]
    for pattern in title_patterns:
        match = re.search(pattern, content, re.IGNORECASE)
        if match:
            title = match.group(1).strip()
            break
    if not title:
        lines = content.split("\n")
        for line in lines:
            line = line.strip()
            if (
                line
                and (not line.startswith("#"))
                and (not line.startswith("//"))
                and (len(line) > 10)
                and (not line.startswith("{"))
                and (not line.startswith("["))
                and (
                    not any(
                        (
                            keyword in line.lower()
                            for keyword in [
                                "precondition",
                                "step",
                                "expected",
                                "result",
                                "given",
                                "when",
                                "then",
                            ]
                        )
                    )
                )
            ):
                if len(line) < 150 and (not line.isupper()):
                    title = line
                    break
    test_steps = []
    step_patterns = [
        "\\d+\\.\\s*(.+)",
        "Step\\s*\\d+:\\s*(.+)",
        "Given\\s*(.+)",
        "When\\s*(.+)",
        "Then\\s*(.+)",
    ]
    for pattern in step_patterns:
        matches = re.findall(pattern, content, re.IGNORECASE)
        test_steps.extend(matches)
    if not test_steps:
        steps_section_pattern = "Steps:\\s*(.*?)(?=\\n\\n|\\nExpected|\\nResult|$)"
        steps_match = re.search(
            steps_section_pattern, content, re.IGNORECASE | re.DOTALL
        )
        if steps_match:
            steps_text = steps_match.group(1).strip()
            step_lines = re.split("\\d+\\.\\s*", steps_text)
            test_steps = [step.strip() for step in step_lines if step.strip()]
    if not test_steps:
        action_words = [
            "login",
            "navigate",
            "click",
            "enter",
            "verify",
            "check",
            "select",
            "upload",
            "observe",
        ]
        lines = content.split("\n")
        for line in lines:
            line_lower = line.lower().strip()
            if (
                any((word in line_lower for word in action_words))
                and len(line.strip()) > 10
            ):
                test_steps.append(line.strip())
    expected_result = ""
    expected_patterns = [
        "Expected[:\\s]*(.+)",
        "Result[:\\s]*(.+)",
        "Should\\s*(.+)",
        "Expected Result[:\\s]*(.+)",
        "Expected Outcome[:\\s]*(.+)",
    ]
    for pattern in expected_patterns:
        match = re.search(pattern, content, re.IGNORECASE)
        if match:
            expected_result = match.group(1).strip()
            break
    if not expected_result:
        lines = content.split("\n")
        for line in lines:
            line_lower = line.lower()
            if ("expected" in line_lower or "result" in line_lower) and len(
                line.strip()
            ) > 10:
                if "expected" in line_lower:
                    parts = line.split("expected", 1)
                    if len(parts) > 1:
                        expected_result = parts[1].strip()
                        break
                elif "result" in line_lower:
                    parts = line.split("result", 1)
                    if len(parts) > 1:
                        expected_result = parts[1].strip()
                        break
    return {
        "test_case_id": test_case_id,
        "user_story_id": user_story_id,
        "title": title,
        "test_steps": test_steps,
        "expected_result": expected_result,
        "full_content": content,
    }


def generate_accessibility_test_cases(
    user_story_id, user_story_desc, acceptance_criteria, context_content
):
    log.info(f"Generating accessibility test cases for user story {user_story_id}")
    try:
        template_path = "templates/test_case_temp_new.json"
        template = load_json_as_text(template_path)
        from utilities.prompts import ACCESSIBILITY_TEST_CASE_PROMPT

        prompt = ACCESSIBILITY_TEST_CASE_PROMPT.format(
            user_story_desc=user_story_desc,
            acceptance_criteria=acceptance_criteria,
            context_content=(
                context_content if context_content else "No additional context provided"
            ),
            domain_context="No specific domain - focus on general accessibility standards",
            test_case_template=template,
        )
        response = call_openai_with_retry(prompt)
        if response and hasattr(response, "choices") and response.choices:
            content = response.choices[0].message.content
            import re

            json_match = re.search("\\{.*\\}", content, re.DOTALL)
            if json_match:
                result = json.loads(json_match.group())
                accessibility_test_cases = result.get("test_cases", [])
                for test_case in accessibility_test_cases:
                    test_case["test_type"] = "Accessibility"
                    test_case["wcag_criteria"] = test_case.get(
                        "wcag_criteria", "General accessibility"
                    )
                    if "test_tag" not in test_case or not test_case[
                        "test_tag"
                    ].startswith("accessibility"):
                        test_case["test_tag"] = (
                            f"accessibility-{test_case.get('test_tag', 'general')}"
                        )
                log.info(
                    f"Generated {len(accessibility_test_cases)} accessibility test cases"
                )
                return accessibility_test_cases
        log.warning("Failed to generate accessibility test cases, returning empty list")
        return []
    except Exception as e:
        log.error(f"Error generating accessibility test cases: {e}")
        return []


def generate_test_cases_with_config(
    user_story_json,
    context_content,
    domain=None,
    sub_domain=None,
    test_config=None,
    model_type=None,
    model_params=None,
):
    log.info("Generating test cases with configuration")
    if model_type is None or model_params is None:
        (model_type, model_params) = get_model_config_for_current_module(
            "test_case_generation"
        )
        log.info(f"Using system settings: {model_type} with params: {model_params}")
    model_name = model_params.get("model", model_params.get("model_id", "unknown"))
    log.info(
        f"[AI] GENERATING TEST CASES WITH MODEL: {model_type.upper()} - {model_name}"
    )
    print(f"[AI] GENERATING TEST CASES WITH MODEL: {model_type.upper()} - {model_name}")
    log.info("[DEBUG] Model Configuration Details:")
    log.info(f"[DEBUG] - Model Type: {model_type}")
    log.info(f"[DEBUG] - Model Name: {model_name}")
    log.info(f"[DEBUG] - Max Tokens: {model_params.get('max_tokens', 'N/A')}")
    log.info(f"[DEBUG] - Temperature: {model_params.get('temperature', 'N/A')}")
    if "region_name" in model_params:
        log.info(f"[DEBUG] - Region: {model_params.get('region_name', 'N/A')}")
    print(
        f"[DEBUG] Using {model_type.upper()} model '{model_name}' for test case generation"
    )
    log.info(
        f"Debug: generate_test_cases_with_config called with test_config = {test_config}"
    )
    log.info(f"Debug: test_config type = {type(test_config)}")
    if test_config:
        log.info(
            f"Debug: num_test_cases in generate_test_cases_with_config = {test_config.get('num_test_cases', 'Not found')}"
        )
    from utilities.prompts import get_domain_context

    domain_context = get_domain_context(domain, sub_domain)
    user_stories = user_story_json.get("user_stories", [])
    if not user_stories:
        return user_story_json
    if not test_config:
        log.warning("⚠️ No test_config provided! Using default of 10 test cases")
        test_config = {
            "num_test_cases": 10,
            "types": ["Functional", "UI/UX", "API"],
            "sub_types": ["Positive", "Negative", "Edge Case"],
        }
    else:
        log.info(
            f"✅ test_config received: num_test_cases={test_config.get('num_test_cases')}"
        )
    total_num_test_cases = test_config.get("num_test_cases", 10)
    log.info(f"🎯 TARGET: Generating EXACTLY {total_num_test_cases} test cases total")
    num_user_stories = len(user_stories)
    test_cases_per_story = (
        max(1, total_num_test_cases // num_user_stories)
        if num_user_stories > 0
        else total_num_test_cases
    )
    log.info(
        f"Generating {total_num_test_cases} total test cases across {num_user_stories} user stories ({test_cases_per_story} per story)"
    )
    total_generated = 0
    for story_idx, story in enumerate(user_stories):
        if total_generated >= total_num_test_cases:
            log.info(
                f"Reached total test case limit of {total_num_test_cases}, stopping generation"
            )
            break
        remaining_needed = total_num_test_cases - total_generated
        remaining_stories = num_user_stories - story_idx
        test_cases_for_this_story = min(
            test_cases_per_story,
            (
                max(1, remaining_needed // remaining_stories)
                if remaining_stories > 0
                else remaining_needed
            ),
        )
        if test_cases_for_this_story <= 0:
            log.info(f"No more test cases needed, stopping at story {story_idx + 1}")
            break
        user_story_id = story.get("user_story_id")
        user_story_desc = story.get("description", "")
        acceptance_criteria = story.get("acceptance_criteria", [])
        log.info(f"Debug: Original user story description: '{user_story_desc}'")
        log.info(f"Debug: Original acceptance criteria: '{acceptance_criteria}'")
        content_quality_score = 0
        if user_story_desc and len(user_story_desc.strip()) > 10:
            content_quality_score += 1
        if acceptance_criteria and len(str(acceptance_criteria).strip()) > 10:
            content_quality_score += 1
        log.info(f"Debug: Content quality score: {content_quality_score}/2")
        if content_quality_score < 2:
            log.warning(
                "User story content is insufficient for test case generation. Attempting to enhance..."
            )
            if (
                not user_story_desc
                or len(user_story_desc.strip()) < 10
                or "auto-created" in user_story_desc.lower()
            ):
                title = story.get("title", "")
                if title and len(title.strip()) > 5:
                    user_story_desc = title
                    log.info(
                        f"Debug: Enhanced description using title: '{user_story_desc}'"
                    )
            if not acceptance_criteria or len(str(acceptance_criteria).strip()) < 10:
                if user_story_desc and len(user_story_desc.strip()) > 5:
                    enhanced_ac = f"\n1. The system should handle the scenario described in: {user_story_desc}\n2. The functionality should work as expected under normal conditions\n3. The system should provide appropriate feedback or error handling\n4. The feature should be accessible and usable by intended users\n5. The implementation should follow standard best practices and guidelines\n"
                    acceptance_criteria = enhanced_ac
                    log.info("Debug: Enhanced acceptance criteria generated")
        story_test_config = test_config.copy()
        story_test_config["num_test_cases"] = test_cases_for_this_story
        log.info(
            f"Generating {test_cases_for_this_story} test cases for story {story_idx + 1} (Total so far: {total_generated}, Target: {total_num_test_cases})"
        )
        types_value = story_test_config.get("types", ["Functional"])
        if isinstance(types_value, str):
            selected_types = [t.strip() for t in types_value.split(",") if t.strip()]
        else:
            selected_types = (
                types_value if isinstance(types_value, list) else ["Functional"]
            )
        sub_types_value = story_test_config.get("sub_types", ["Positive", "Negative"])
        if isinstance(sub_types_value, str):
            selected_sub_types = [
                t.strip() for t in sub_types_value.split(",") if t.strip()
            ]
        else:
            selected_sub_types = (
                sub_types_value
                if isinstance(sub_types_value, list)
                else ["Positive", "Negative"]
            )
        story_test_config["types"] = selected_types
        story_test_config["sub_types"] = selected_sub_types
        from utilities.prompts import get_parameterized_test_case_prompt

        test_case_template = load_json_as_text("templates/test_case_temp_new.json")
        prompt = get_parameterized_test_case_prompt(
            user_story_desc=user_story_desc,
            acceptance_criteria=acceptance_criteria,
            context_content=(
                context_content if context_content else "No additional context provided"
            ),
            domain_context=(
                domain_context if domain_context else "No specific domain selected"
            ),
            test_config=story_test_config,
            test_case_template=test_case_template,
        )
        log.info(f"Debug: Generated prompt length = {len(prompt)}")
        log.info(
            f"Debug: Prompt contains 'EXACTLY {test_cases_for_this_story}': {'EXACTLY ' + str(test_cases_for_this_story) in prompt}"
        )
        log.info(
            f"Debug: Prompt contains '{test_cases_for_this_story} test cases': {str(test_cases_for_this_story) + ' test cases' in prompt}"
        )
        clean_prompt = prompt[:200].encode("ascii", "replace").decode("ascii")
        log.info(f"Debug: Prompt preview: {clean_prompt}...")
        try:
            model_kwargs = model_params or {}
            response = call_ai_model_with_retry(
                prompt, model_type=model_type, **model_kwargs
            )
            if response and hasattr(response, "choices") and response.choices:
                content = response.choices[0].message.content
                log.info(f"Debug: AI response length = {len(content)}")
                log.info(f"Debug: AI response preview: {content[:200]}...")
                from utilities.jsonHelper import extract_json_from_text

                try:
                    result = extract_json_from_text(content)
                    test_cases = result.get("test_cases", [])
                    log.info(
                        f"Debug: Extracted {len(test_cases)} test cases from AI response"
                    )
                    validated_test_cases = []
                    for i, test_case in enumerate(test_cases):
                        validated_tc = validate_and_fix_test_case_structure(
                            test_case, user_story_id, i + 1
                        )
                        tc_type = validated_tc.get("test_type", "").strip()
                        tc_sub_type = validated_tc.get("sub_type", "").strip()
                        tc_type_normalized = (
                            tc_type.lower()
                            .replace(" ", "")
                            .replace("-", "")
                            .replace("/", "")
                            .replace("_", "")
                        )
                        tc_sub_type_normalized = (
                            tc_sub_type.lower()
                            .replace(" ", "")
                            .replace("_", "")
                            .replace("-", "")
                        )
                        matched_type = normalize_and_match_test_type(
                            tc_type, selected_types
                        )
                        if matched_type:
                            validated_tc["test_type"] = matched_type
                        elif selected_types:
                            validated_tc["test_type"] = selected_types[0]
                            log.warning(
                                f"Test case {i + 1} had invalid test_type '{tc_type}', corrected to '{selected_types[0]}'"
                            )
                        sub_type_matched = False
                        for allowed_sub_type in selected_sub_types:
                            allowed_normalized = (
                                allowed_sub_type.lower()
                                .replace(" ", "")
                                .replace("_", "")
                                .replace("-", "")
                            )
                            if (
                                allowed_normalized in tc_sub_type_normalized
                                or tc_sub_type_normalized in allowed_normalized
                                or (
                                    allowed_normalized == "positive"
                                    and tc_sub_type_normalized in ["pos", "pass"]
                                )
                                or (
                                    allowed_normalized == "negative"
                                    and tc_sub_type_normalized in ["neg", "fail"]
                                )
                                or (
                                    allowed_normalized == "edgecases"
                                    and tc_sub_type_normalized in ["edge", "edgecase"]
                                )
                                or (
                                    allowed_normalized == "boundary"
                                    and tc_sub_type_normalized
                                    in ["bound", "boundaryvalue"]
                                )
                            ):
                                sub_type_mapping = {
                                    "positive": "Positive",
                                    "negative": "Negative",
                                    "edgecases": "Edge Case",
                                    "edge case": "Edge Case",
                                    "boundary": "Boundary",
                                }
                                validated_tc["sub_type"] = sub_type_mapping.get(
                                    allowed_sub_type.lower(), allowed_sub_type
                                )
                                sub_type_matched = True
                                break
                        if not sub_type_matched and selected_sub_types:
                            validated_tc["sub_type"] = selected_sub_types[0]
                            log.warning(
                                f"Test case {i + 1} had invalid sub_type '{tc_sub_type}', corrected to '{selected_sub_types[0]}'"
                            )
                        validated_test_cases.append(validated_tc)
                    test_cases = validated_test_cases
                    log.info(
                        f"Debug: Validated {len(test_cases)} test cases with type/sub-type enforcement"
                    )
                    type_counts = {}
                    sub_type_counts = {}
                    for tc in test_cases:
                        tc_type = tc.get("test_type", "Unknown")
                        tc_sub_type = tc.get("sub_type", "Unknown")
                        type_counts[tc_type] = type_counts.get(tc_type, 0) + 1
                        sub_type_counts[tc_sub_type] = (
                            sub_type_counts.get(tc_sub_type, 0) + 1
                        )
                    log.info(f"Type distribution: {type_counts}")
                    log.info(f"Sub-type distribution: {sub_type_counts}")
                except Exception as json_error:
                    log.error(f"Error extracting JSON from AI response: {json_error}")
                    log.error(f"AI response content: {content[:500]}...")
                    test_cases = []
                max_retries = 3
                retry_count = 0
                while (
                    len(test_cases) != test_cases_for_this_story
                    and retry_count < max_retries
                ):
                    log.warning(
                        f"Generated {len(test_cases)} test cases, but requested {test_cases_for_this_story}. Retry {retry_count + 1}/{max_retries}..."
                    )
                    retry_prompt = f"""\nCRITICAL: You must generate EXACTLY {test_cases_for_this_story} test cases.\n\nPrevious attempt generated {len(test_cases)} test cases, but {test_cases_for_this_story} are required.\n\nUser Story: {user_story_desc}\nAcceptance Criteria: {acceptance_criteria}\nDomain Context: {(domain_context if domain_context else 'No specific domain selected')}\n\nMANDATORY REQUIREMENTS:\n1. Generate EXACTLY {test_cases_for_this_story} test cases\n2. Use ONLY these Test Case Types: {', '.join(selected_types)} - NO OTHER TYPES\n3. Use ONLY these Test Case Sub-Types: {', '.join(selected_sub_types)} - NO OTHER SUB-TYPES\n\nYou MUST return exactly {test_cases_for_this_story} test cases in the JSON format. Count them carefully.\n\n{{\n    "test_cases": [\n        // Exactly {test_cases_for_this_story} test case objects here\n        // Each test case MUST have:\n        // - "test_type": one of {', '.join(selected_types)}\n        // - "sub_type": one of {', '.join(selected_sub_types)}\n    ]\n}}\n\n[CRITICAL] Count to {test_cases_for_this_story} and create exactly that many test case objects.\n[CRITICAL] Each test case's test_type MUST be one of: {', '.join(selected_types)}\n[CRITICAL] Each test case's sub_type MUST be one of: {', '.join(selected_sub_types)}\n[CRITICAL] Do not stop until you have created exactly {test_cases_for_this_story} test cases.\n[CRITICAL] Verify your count before responding.\n"""
                    retry_response = call_ai_model_with_retry(
                        retry_prompt, model_type=model_type, **model_kwargs
                    )
                    if (
                        retry_response
                        and hasattr(retry_response, "choices")
                        and retry_response.choices
                    ):
                        retry_content = retry_response.choices[0].message.content
                        try:
                            retry_result = extract_json_from_text(retry_content)
                            test_cases = retry_result.get("test_cases", [])
                            validated_test_cases = []
                            for i, test_case in enumerate(test_cases):
                                validated_tc = validate_and_fix_test_case_structure(
                                    test_case, user_story_id, i + 1
                                )
                                tc_type = validated_tc.get("test_type", "").strip()
                                tc_sub_type = validated_tc.get("sub_type", "").strip()
                                tc_sub_type_normalized = (
                                    tc_sub_type.lower()
                                    .replace(" ", "")
                                    .replace("_", "")
                                    .replace("-", "")
                                )
                                matched_type = normalize_and_match_test_type(
                                    tc_type, selected_types
                                )
                                if matched_type:
                                    validated_tc["test_type"] = matched_type
                                elif selected_types:
                                    validated_tc["test_type"] = selected_types[0]
                                sub_type_matched = False
                                for allowed_sub_type in selected_sub_types:
                                    allowed_normalized = (
                                        allowed_sub_type.lower()
                                        .replace(" ", "")
                                        .replace("_", "")
                                        .replace("-", "")
                                    )
                                    if (
                                        allowed_normalized in tc_sub_type_normalized
                                        or tc_sub_type_normalized in allowed_normalized
                                        or (
                                            allowed_normalized == "positive"
                                            and tc_sub_type_normalized
                                            in ["pos", "pass"]
                                        )
                                        or (
                                            allowed_normalized == "negative"
                                            and tc_sub_type_normalized
                                            in ["neg", "fail"]
                                        )
                                        or (
                                            allowed_normalized == "edgecase"
                                            and tc_sub_type_normalized in ["edge"]
                                        )
                                        or (
                                            allowed_normalized == "boundary"
                                            and tc_sub_type_normalized
                                            in ["bound", "boundaryvalue"]
                                        )
                                    ):
                                        sub_type_mapping = {
                                            "positive": "Positive",
                                            "negative": "Negative",
                                            "edgecase": "Edge Case",
                                            "boundary": "Boundary",
                                        }
                                        validated_tc["sub_type"] = sub_type_mapping.get(
                                            allowed_sub_type.lower(), allowed_sub_type
                                        )
                                        sub_type_matched = True
                                        break
                                if not sub_type_matched and selected_sub_types:
                                    validated_tc["sub_type"] = selected_sub_types[0]
                                validated_test_cases.append(validated_tc)
                            test_cases = validated_test_cases
                            log.info(
                                f"Retry {retry_count + 1} generated {len(test_cases)} test cases with type/sub-type enforcement"
                            )
                        except Exception as retry_error:
                            log.error(
                                f"Error extracting JSON from retry response: {retry_error}"
                            )
                            continue
                    retry_count += 1
                if len(test_cases) > test_cases_for_this_story:
                    test_cases = test_cases[:test_cases_for_this_story]
                    log.warning(
                        f"AI generated {len(test_cases)} test cases, limiting to {test_cases_for_this_story}"
                    )
                elif len(test_cases) < test_cases_for_this_story:
                    additional_needed = min(
                        test_cases_for_this_story - len(test_cases),
                        total_num_test_cases - total_generated,
                    )
                    additional_prompt = f"\nGenerate exactly {additional_needed} additional test cases for:\n\nUser Story: {user_story_desc}\nAcceptance Criteria: {acceptance_criteria}\nDomain Context: {(domain_context if domain_context else 'No specific domain selected')}\n\nMANDATORY REQUIREMENTS:\n1. Generate EXACTLY {additional_needed} test cases\n2. Use ONLY these Test Case Types: {', '.join(selected_types)} - NO OTHER TYPES\n3. Use ONLY these Test Case Sub-Types: {', '.join(selected_sub_types)} - NO OTHER SUB-TYPES\n\nFocus on covering any remaining acceptance criteria or edge cases.\nEnsure the test cases follow the specified configuration.\nEach test case's test_type MUST be one of: {', '.join(selected_types)}\nEach test case's sub_type MUST be one of: {', '.join(selected_sub_types)}\n"
                    additional_response = call_ai_model_with_retry(
                        additional_prompt, model_type=model_type, **model_kwargs
                    )
                    if (
                        additional_response
                        and hasattr(additional_response, "choices")
                        and additional_response.choices
                    ):
                        additional_content = additional_response.choices[
                            0
                        ].message.content
                        try:
                            additional_result = extract_json_from_text(
                                additional_content
                            )
                            additional_cases = additional_result.get("test_cases", [])
                            validated_additional_cases = []
                            for i, test_case in enumerate(
                                additional_cases[:additional_needed]
                            ):
                                validated_tc = validate_and_fix_test_case_structure(
                                    test_case, user_story_id, len(test_cases) + i + 1
                                )
                                tc_type = validated_tc.get("test_type", "").strip()
                                tc_sub_type = validated_tc.get("sub_type", "").strip()
                                tc_sub_type_normalized = (
                                    tc_sub_type.lower()
                                    .replace(" ", "")
                                    .replace("_", "")
                                    .replace("-", "")
                                )
                                matched_type = normalize_and_match_test_type(
                                    tc_type, selected_types
                                )
                                if matched_type:
                                    validated_tc["test_type"] = matched_type
                                elif selected_types:
                                    validated_tc["test_type"] = selected_types[0]
                                sub_type_matched = False
                                for allowed_sub_type in selected_sub_types:
                                    allowed_normalized = (
                                        allowed_sub_type.lower()
                                        .replace(" ", "")
                                        .replace("_", "")
                                        .replace("-", "")
                                    )
                                    if (
                                        allowed_normalized in tc_sub_type_normalized
                                        or tc_sub_type_normalized in allowed_normalized
                                        or (
                                            allowed_normalized == "positive"
                                            and tc_sub_type_normalized
                                            in ["pos", "pass"]
                                        )
                                        or (
                                            allowed_normalized == "negative"
                                            and tc_sub_type_normalized
                                            in ["neg", "fail"]
                                        )
                                        or (
                                            allowed_normalized == "edgecase"
                                            and tc_sub_type_normalized in ["edge"]
                                        )
                                        or (
                                            allowed_normalized == "boundary"
                                            and tc_sub_type_normalized
                                            in ["bound", "boundaryvalue"]
                                        )
                                    ):
                                        sub_type_mapping = {
                                            "positive": "Positive",
                                            "negative": "Negative",
                                            "edgecase": "Edge Case",
                                            "boundary": "Boundary",
                                        }
                                        validated_tc["sub_type"] = sub_type_mapping.get(
                                            allowed_sub_type.lower(), allowed_sub_type
                                        )
                                        sub_type_matched = True
                                        break
                                if not sub_type_matched and selected_sub_types:
                                    validated_tc["sub_type"] = selected_sub_types[0]
                                validated_additional_cases.append(validated_tc)
                            test_cases.extend(validated_additional_cases)
                        except Exception as additional_error:
                            log.error(
                                f"Error extracting JSON from additional response: {additional_error}"
                            )
                            continue
                for i, tc in enumerate(test_cases):
                    tc["test_case_id"] = f"TC_{user_story_id}_{i + 1:02d}"
                    tc["user_story_id"] = user_story_id
                    tc["status"] = "Pending"
                    tc["actual_result"] = ""
                if total_generated + len(test_cases) > total_num_test_cases:
                    remaining = total_num_test_cases - total_generated
                    if remaining > 0:
                        test_cases = test_cases[:remaining]
                        log.warning(
                            f"Limiting test cases to {remaining} to stay within total limit of {total_num_test_cases}"
                        )
                    else:
                        test_cases = []
                        log.warning(
                            f"Total limit reached, skipping remaining test cases for story {user_story_id}"
                        )
                story["test_cases"] = test_cases
                total_generated += len(test_cases)
                log.info(
                    f"Generated {len(test_cases)} test cases for user story {user_story_id} (Total so far: {total_generated}/{total_num_test_cases})"
                )
            else:
                log.error("No JSON found in response")
                story["test_cases"] = []
            if not story.get("test_cases") and total_generated < total_num_test_cases:
                remaining_for_fallback = total_num_test_cases - total_generated
                fallback_count = min(3, remaining_for_fallback)
                log.warning(
                    f"No test cases generated for user story {user_story_id}, creating {fallback_count} minimal fallback test cases"
                )
                try:
                    from utilities.prompts import get_parameterized_test_case_prompt

                    fallback_prompt = f"\nGenerate exactly {fallback_count} basic test cases for this user story:\n\nUser Story: {user_story_desc}\nAcceptance Criteria: {acceptance_criteria}\nDomain Context: {(domain_context if domain_context else 'No specific domain selected')}\n\nCreate simple, basic test cases that cover the main functionality.\nUse this template: {test_case_template}\n\nReturn only valid JSON with exactly 3 test cases.\n"
                    fallback_response = call_openai_with_retry(fallback_prompt)
                    if (
                        fallback_response
                        and hasattr(fallback_response, "choices")
                        and fallback_response.choices
                    ):
                        fallback_content = fallback_response.choices[0].message.content
                        try:
                            fallback_result = extract_json_from_text(fallback_content)
                            fallback_cases = fallback_result.get("test_cases", [])
                            for i, tc in enumerate(fallback_cases):
                                tc["test_case_id"] = f"TC_{user_story_id}_{i + 1:02d}"
                                tc["user_story_id"] = user_story_id
                                tc["status"] = "Pending"
                                tc["actual_result"] = ""
                            if (
                                total_generated + len(fallback_cases)
                                > total_num_test_cases
                            ):
                                remaining = total_num_test_cases - total_generated
                                fallback_cases = (
                                    fallback_cases[:remaining] if remaining > 0 else []
                                )
                            story["test_cases"] = fallback_cases
                            total_generated += len(fallback_cases)
                            log.info(
                                f"Generated {len(fallback_cases)} fallback test cases for user story {user_story_id} (Total so far: {total_generated}/{total_num_test_cases})"
                            )
                        except Exception as fallback_error:
                            log.error(
                                f"Error generating fallback test cases: {fallback_error}"
                            )
                            story["test_cases"] = []
                except Exception as e:
                    log.error(f"Error in fallback test case generation: {e}")
                    story["test_cases"] = []
        except Exception as e:
            log.error(f"Error generating test cases: {e}")
            story["test_cases"] = []
    total_all_stories = sum(
        (len(story.get("test_cases", [])) for story in user_stories)
    )
    if total_all_stories > total_num_test_cases:
        log.warning(
            f"Total test cases ({total_all_stories}) exceeds limit ({total_num_test_cases}), truncating"
        )
        remaining = total_num_test_cases
        for story in user_stories:
            story_test_cases = story.get("test_cases", [])
            if remaining <= 0:
                story["test_cases"] = []
            elif len(story_test_cases) > remaining:
                story["test_cases"] = story_test_cases[:remaining]
                remaining = 0
            else:
                remaining -= len(story_test_cases)
    final_total = sum((len(story.get("test_cases", [])) for story in user_stories))
    log.info("=== FINAL CHECK BEFORE RETURN ===")
    log.info(f"Final total: {final_total} test cases generated")
    log.info(f"Target was: {total_num_test_cases} test cases")
    if final_total > total_num_test_cases:
        log.error(
            f"❌ CRITICAL ERROR: Generated {final_total} test cases but target was {total_num_test_cases} - EMERGENCY TRUNCATING"
        )
        remaining = total_num_test_cases
        for story in reversed(user_stories):
            story_test_cases = story.get("test_cases", [])
            if remaining <= 0:
                story["test_cases"] = []
            elif len(story_test_cases) > remaining:
                story["test_cases"] = story_test_cases[:remaining]
                remaining = 0
            else:
                remaining -= len(story_test_cases)
        final_total = sum((len(story.get("test_cases", [])) for story in user_stories))
        log.info(
            f"✅ After emergency truncation: {final_total} test cases (target: {total_num_test_cases})"
        )
    elif final_total == total_num_test_cases:
        log.info(f"✅ SUCCESS: Generated exactly {final_total} test cases as requested")
    else:
        log.warning(
            f"⚠️ Generated {final_total} test cases (less than target {total_num_test_cases})"
        )
    if user_story_json.get("user_stories"):
        all_test_cases = []
        for story in user_story_json["user_stories"]:
            test_cases = story.get("test_cases", [])
            all_test_cases.extend(test_cases)
        template_format = {"test_cases": all_test_cases}
        user_story_json["template_format"] = template_format
    return user_story_json


def test_parameterized_prompt():
    test_config = {
        "num_test_cases": 10,
        "types": ["Functional", "UI/UX", "API"],
        "sub_types": ["Positive", "Negative", "Edge Case"],
        "distribution": {
            "positive": 40,
            "negative": 30,
            "edge_case": 20,
            "boundary": 10,
        },
        "priority": {"high": 30, "medium": 50, "low": 20},
    }
    from utilities.prompts import get_parameterized_test_case_prompt

    prompt = get_parameterized_test_case_prompt(
        user_story_desc="Test user story",
        acceptance_criteria=["Test criterion"],
        context_content="Test context",
        domain_context="Test domain",
        test_config=test_config,
        test_case_template="{}",
    )
    log.info("Parameterized prompt test:")
    log.info(f"Prompt contains 'EXACTLY 10': {'EXACTLY 10' in prompt}")
    log.info(f"Prompt contains '10 test cases': {'10 test cases' in prompt}")
    log.info(f"Prompt contains '40%': {'40%' in prompt}")
    return prompt


def extract_text_from_docx(file_bytes: bytes) -> str:
    doc = Document(BytesIO(file_bytes))
    parts = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if text:
            parts.append(text)
    for table in doc.tables:
        for row in table.rows:
            row_values = []
            for cell in row.cells:
                cell_text = cell.text.strip()
                if cell_text:
                    row_values.append(cell_text)
            if row_values:
                parts.append(" | ".join(row_values))
    return "\n".join(parts).strip()


def extract_text_from_pdf(file_bytes: bytes) -> str:
    pdf_doc = fitz.open(stream=file_bytes, filetype="pdf")
    parts = []
    for page in pdf_doc:
        page_text = page.get_text().strip()
        if page_text:
            parts.append(page_text)
    return "\n\n".join(parts).strip()


def extract_images_from_docx(file_bytes: bytes) -> list:
    images = []
    doc = Document(BytesIO(file_bytes))
    for rel in doc.part.rels.values():
        if "image" in rel.target_ref:
            image_bytes = rel.target_part.blob
            images.append(image_bytes)
    return images


def extract_images_from_pdf(file_bytes: bytes) -> list:
    images = []
    pdf_doc = fitz.open(stream=file_bytes, filetype="pdf")
    for page in pdf_doc:
        for img in page.get_images(full=True):
            xref = img[0]
            pix = fitz.Pixmap(pdf_doc, xref)
            img_bytes = pix.tobytes("png")
            images.append(img_bytes)
    return images


def load_config():
    try:
        from postgresDB.fetch_config import get_app_config_safe
        return get_app_config_safe()
    except Exception as e:
        print(f"[WARNING] Failed to load config: {e}")
        return {}


def parse_image_requirements_text(
    input_text: str, context_content: str, user_story_format: str
):
    if not input_text.strip():
        return {"error": "Input text is blank or null."}
    log.info("Started: parse_unstructured_text")
    user_story_format = load_json_as_text("templates/user_story_template.json")
    prompt = get_user_story_prompt(input_text, context_content, user_story_format)
    try:
        if openai.api_type == "azure":
            try:
                api_key, api_base, api_version = _get_azure_credentials()
                client = openai.AzureOpenAI(
                    api_key=api_key,
                    api_version=api_version,
                    azure_endpoint=api_base,
                )
                response = client.chat.completions.create(
                    model=_get_openai_engine(),
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
            except AttributeError:
                log.warning(
                    "AzureOpenAI not available, using legacy OpenAI configuration"
                )
                response = openai.ChatCompletion.create(
                    engine=_get_openai_engine(),
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
        else:
            try:
                api_key, _, _ = _get_azure_credentials()
                client = openai.OpenAI(api_key=api_key or openai.api_key)
                response = client.chat.completions.create(
                    model=_get_openai_engine(),
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
            except AttributeError:
                log.warning(
                    "OpenAI client not available, using legacy OpenAI configuration"
                )
                response = openai.ChatCompletion.create(
                    model=_get_openai_engine(),
                    messages=[{"role": "user", "content": prompt}],
                    max_tokens=7000,
                    temperature=0.2,
                )
        log.info("Completed: parse_unstructured_text")
        if hasattr(response, "choices"):
            content = response.choices[0].message.content.strip()
        else:
            content = response["choices"][0]["message"]["content"].strip()
        return extract_json_from_text(content)
    except Exception as e:
        log.error(f"Error parsing text: {e}")
        return {"error": str(e)}


def parse_image_with_azure(image_bytes: bytes, context_content: str):
    api_key, azure_endpoint, api_version = _get_azure_credentials()
    deployment_name = _get_openai_engine()
    client = AzureOpenAI(
        api_key=api_key, api_version=api_version, azure_endpoint=azure_endpoint
    )
    b64_img = base64.b64encode(image_bytes).decode("utf-8")
    prompt = f"\n    You are a business analyst. Extract requirements, user stories, and test cases from this image.\n    Context: {context_content}\n    Respond in JSON format.\n    "
    response = client.chat.completions.create(
        model=deployment_name,
        messages=[
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/png;base64,{b64_img}"},
                    },
                ],
            }
        ],
        max_tokens=8000,
    )
    content = response.choices[0].message.content.strip()
    if content.startswith("```") and content.endswith("```"):
        content = "\n".join(content.split("\n")[1:-1]).strip()
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        return {"raw_response": content}


def Optimizer_US_TC(json_data, additional_context="", domain=None, test_config=None):
    log.info(f"Optimizer_US_TC called. Domain: {domain}, Config: {test_config}")
    if additional_context:
        additional_context = process_context_urls(additional_context)
    added_functional = []
    added_edge = []
    added_accessibility = []
    if test_config:
        try:
            target_count = test_config.get("num_test_cases", 5)
            selected_types = test_config.get("types", ["Functional"])
            if isinstance(selected_types, str):
                selected_types = [t.strip() for t in selected_types.split(",")]
            selected_sub_types = test_config.get("sub_types", ["Positive"])
            if isinstance(selected_sub_types, str):
                selected_sub_types = [s.strip() for s in selected_sub_types.split(",")]
            log.info(
                f"[MORE TEST CASES] Generating {target_count} test cases. Types: {selected_types}, SubTypes: {selected_sub_types}"
            )
            from utilities.prompts import (
                get_domain_context,
                get_parameterized_test_case_prompt,
            )

            for story in json_data.get("user_stories", []):
                user_story_id = story.get("user_story_id")
                user_story_desc = story.get("description", "")
                acceptance_criteria = story.get("acceptance_criteria", [])
                existing_tcs = story.get("test_cases", [])
                domain_context = get_domain_context(domain, None) if domain else ""
                test_case_template = load_json_as_text(
                    "templates/test_case_temp_new.json"
                )
                # Calculate batches
                MAX_BATCH_SIZE = 5
                total_batches = (target_count + MAX_BATCH_SIZE - 1) // MAX_BATCH_SIZE
                
                log.info(f"[MORE TEST CASES] Split {target_count} test cases into {total_batches} batches of max {MAX_BATCH_SIZE}")
                
                for batch_idx in range(total_batches):
                    current_batch_size = min(MAX_BATCH_SIZE, target_count - (batch_idx * MAX_BATCH_SIZE))
                    
                    amplify_test_config = {
                        "num_test_cases": current_batch_size,
                        "types": selected_types,
                        "sub_types": selected_sub_types,
                        "distribution": {
                            "positive": 40,
                            "negative": 30,
                            "edge_case": 20,
                            "boundary": 10,
                        },
                        "priority": {"high": 30, "medium": 50, "low": 20},
                    }
                    
                    prompt = get_parameterized_test_case_prompt(
                        user_story_desc=f"User Story ID: {user_story_id}\nUser Story Description: {user_story_desc}",
                        acceptance_criteria=(
                            acceptance_criteria
                            if acceptance_criteria
                            else ["General functionality based on user story description"]
                        ),
                        context_content=(
                            additional_context
                            if additional_context
                            else "No additional context provided"
                        ),
                        domain_context=(
                            domain_context
                            if domain_context
                            else "No specific domain selected"
                        ),
                        test_config=amplify_test_config,
                        test_case_template=test_case_template,
                    )
                    
                    log.info(f"[MORE TEST CASES] Generating batch {batch_idx + 1}/{total_batches} (Size: {current_batch_size})")
                    response = call_openai_with_retry(prompt)
                    
                    if response and hasattr(response, "choices") and response.choices:
                        import re
                        from utilities.jsonHelper import extract_json_from_text

                        content = response.choices[0].message.content
                        try:
                            result = extract_json_from_text(content)
                            new_cases = result.get("test_cases", [])
                            log.info(
                                f"[MORE TEST CASES] Batch {batch_idx + 1}: AI returned {len(new_cases)} test cases"
                            )
                            valid_new_cases = []
                            for i, tc in enumerate(new_cases):
                                fixed_tc = validate_and_fix_test_case_structure(
                                    tc, user_story_id, len(existing_tcs) + len(added_functional) + i + 1
                                )
                                tc_type = fixed_tc.get("test_type", "")
                                matched_type = normalize_and_match_test_type(
                                    tc_type, selected_types
                                )
                                if matched_type:
                                    fixed_tc["test_type"] = matched_type
                                elif selected_types:
                                    fixed_tc["test_type"] = selected_types[
                                        (len(added_functional) + i) % len(selected_types)
                                    ]
                                    log.warning(
                                        f"[MORE TEST CASES] Type '{tc_type}' not matched, using '{fixed_tc['test_type']}'"
                                    )
                                tc_sub = fixed_tc.get("sub_type", "")
                                if selected_sub_types:
                                    if tc_sub not in selected_sub_types:
                                        fixed_tc["sub_type"] = selected_sub_types[
                                            (len(added_functional) + i) % len(selected_sub_types)
                                        ]
                                        log.info(
                                            f"[MORE TEST CASES] Assigned sub_type '{fixed_tc['sub_type']}' for test case {len(added_functional) + i + 1}"
                                        )
                                else:
                                    fixed_tc["sub_type"] = "Positive"
                                valid_new_cases.append(fixed_tc)
                            
                            story["test_cases"].extend(valid_new_cases)
                            added_functional.extend(valid_new_cases)
                            
                        except Exception as je:
                            log.error(f"[MORE TEST CASES] JSON parsing error: {je}")
                            # Try simple regex as fallback
                            try:
                                json_match = re.search("\\{.*\\}", content, re.DOTALL)
                                if json_match:
                                    result = json.loads(json_match.group())
                                    new_cases = result.get("test_cases", [])
                                    log.info(f"[MORE TEST CASES] Fallback: recovered {len(new_cases)} test cases")
                                    for i, tc in enumerate(new_cases):
                                        fixed_tc = validate_and_fix_test_case_structure(
                                            tc, user_story_id, len(existing_tcs) + len(added_functional) + i + 1
                                        )
                                        story["test_cases"].append(fixed_tc)
                                        added_functional.append(fixed_tc)
                            except Exception as fallback_error:
                                log.error(f"[MORE TEST CASES] Fallback also failed: {fallback_error}")
            
            log.info(f"[MORE TEST CASES] Completed. Total added: {len(added_functional)}")
        except Exception as e:
            log.error(f"Error in preset optimization: {e}", exc_info=True)
    if not test_config:
        (json_data, added_functional_gap) = add_comprehensive_test_cases(
            json_data, batch_size=5, additional_context=additional_context
        )
        added_functional.extend(added_functional_gap)
    (json_data, new_edge) = add_edge_test_cases(
        json_data, batch_size=3, additional_context=additional_context
    )
    added_edge.extend(new_edge)
    (json_data, new_access) = add_accessibility_test_cases(
        json_data, batch_size=3, additional_context=additional_context
    )
    added_accessibility.extend(new_access)
    return (json_data, added_functional, added_edge, added_accessibility)
