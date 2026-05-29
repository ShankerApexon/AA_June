"""
JMeter HAR Combined Agent - Single agent that parses HAR and generates JMX

Combines the functionality of planner and generator into one streamlined agent.
Based on har_to_jmx.py - parses HAR files and generates complete JMeter test plans.
"""

import json
import logging
import os
import re
from typing import Any, Dict, List, Set
from pathlib import Path
import time
from urllib.parse import urlparse, unquote_plus

from api.app_utils import load_config
from langchain_openai import AzureChatOpenAI
from utils.token_logging import TokenLoggingCallbackHandler
from langchain_core.messages import HumanMessage, SystemMessage

log = logging.getLogger("JMeterHARAgent")

# Static resource extensions to ignore
IGNORE_EXTENSIONS = {
    ".css", ".js", ".png", ".jpg", ".jpeg", ".gif", ".svg",
    ".ico", ".woff", ".woff2", ".ttf", ".eot", ".map", ".json"
}

# Common CSRF token patterns
CSRF_PATTERNS = ["_sourcePage", "__fp", "_token", "csrf", "token", "__RequestVerificationToken"]

# LLM System Prompt
SYSTEM_PROMPT = """
You are a JMeter expert. For each HTTP request provided, return ONLY:
- A short descriptive step name
- A list of text strings to assert in the response (use realistic text from resp_snippet)
- A list of text strings that should NOT be in the response

Return a JSON array with one item per request in the SAME ORDER:
[
  {
    "name": "01 - Homepage",
    "assert_contains": ["Welcome"],
    "assert_not_contains": []
  }
]

Rules:
- Return ONLY valid JSON array, no markdown, no explanation
- Keep names short and descriptive
- Number them sequentially: "01 - Name", "02 - Name" etc.
- For assertions use text that ACTUALLY appears in resp_snippet (look for key words, not exact phrases)
- For POST requests to Account.action (login): assert contains should be ["Welcome"] OR ["Sign Out"] or similar to verify login success
- For login steps: do NOT include "Invalid username or password" in assert_contains - only use negative assertions if login fails
- For step that shows product/item info: extract exact IDs/names from resp_snippet
- If resp_snippet is empty or short, use generic text based on the path context
- Do NOT modify paths, params or POST data — those come from HAR directly
- Do NOT add extract_vars — correlation is handled separately
- Return empty arrays [] if no suitable assertions found
"""


def _get_llm() -> AzureChatOpenAI:
    """Get Azure OpenAI LLM instance from config."""
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0,
        max_tokens=4096,
        callbacks=[TokenLoggingCallbackHandler("JMeterHARAgent")],
    )


def xml(value):
    """Escape special XML characters. Apply ONCE at write time."""
    if not isinstance(value, str):
        value = str(value)
    value = value.replace("&", "&amp;")  # MUST be first
    value = value.replace("<", "&lt;")
    value = value.replace(">", "&gt;")
    value = value.replace('"', "&quot;")
    value = value.replace("'", "&apos;")
    return value


def strip_jsessionid(path: str) -> str:
    """Remove jsessionid from URL path."""
    return re.sub(r';jsessionid=[A-Fa-f0-9]+', '', path)


def parse_har(har_path: str, target_host: str) -> tuple[List[Dict[str, Any]], bool]:
    """Parse HAR file and extract relevant HTTP requests."""
    log.info(f"📂 Reading HAR: {har_path}")
    with open(har_path, "r", encoding="utf-8") as f:
        har = json.load(f)

    entries = har.get("log", {}).get("entries", [])
    log.info(f"   Total entries: {len(entries)}")

    # Detect jsessionid usage
    uses_jsessionid = any(
        ";jsessionid=" in e.get("request", {}).get("url", "")
        for e in entries
    )
    if uses_jsessionid:
        log.info("   ⚠️  jsessionid detected in URLs")

    filtered = []
    seen = set()

    for entry in entries:
        req = entry.get("request", {})
        resp = entry.get("response", {})
        url = req.get("url", "")
        method = req.get("method", "GET").upper()
        parsed = urlparse(url)

        # Target host only
        if target_host not in parsed.netloc:
            continue

        # Skip static assets
        ext = os.path.splitext(parsed.path.lower())[1]
        if ext in IGNORE_EXTENSIONS:
            continue

        # GET query params from HAR
        query_params = {}
        for qp in req.get("queryString", []):
            name = qp.get("name", "")
            value = qp.get("value", "")
            query_params[name] = value

        # POST body from HAR
        post_data = {}
        post_raw_json = None
        post_body = req.get("postData", {})
        if post_body:
            params = post_body.get("params", [])
            if params:
                for p in params:
                    post_data[p.get("name", "")] = p.get("value", "")
            else:
                raw = post_body.get("text", "")
                # Try JSON first
                if raw.startswith("{"):
                    try:
                        json_data = json.loads(raw)
                        post_data = json_data
                        post_raw_json = raw
                    except json.JSONDecodeError:
                        pass
                
                # Form-encoded fallback
                if not post_data and raw:
                    for pair in raw.split("&"):
                        if "=" in pair:
                            k, _, v = pair.partition("=")
                            post_data[unquote_plus(k)] = unquote_plus(v)

        # Skip redirects unless login POST
        status = resp.get("status", 200)
        is_login_post = method == "POST" and ("signon" in post_data or "username" in post_data)
        if status in (301, 302, 303, 307, 308) and not is_login_post:
            continue

        # Clean path
        clean_path = strip_jsessionid(parsed.path)

        # Deduplicate
        query_string = parsed.query
        key = f"{method}:{clean_path}:{query_string}"
        if key in seen:
            continue
        seen.add(key)

        # Response snippet for LLM and auth token detection
        resp_body = ""
        content = resp.get("content", {})
        if content.get("text"):
            resp_body = content["text"][:1000]  # Increased for auth token detection

        filtered.append({
            "path": clean_path,
            "method": method,
            "query_params": query_params,
            "post_data": post_data,
            "post_raw_json": post_raw_json,
            "status": status,
            "resp_body": resp_body,
        })

    log.info(f"   Relevant requests: {len(filtered)}")
    return filtered, uses_jsessionid


def llm_name_steps(requests: List[Dict[str, Any]], llm: AzureChatOpenAI, target_host: str) -> str:
    """Use LLM to generate step names and assertions."""
    log.info("🤖 LLM generating step names and assertions...")

    summary = [
        {
            "index": i + 1,
            "method": r["method"],
            "path": r["path"],
            "query_params": r["query_params"],
            "post_keys": list(r["post_data"].keys()),
            "resp_snippet": r["resp_body"][:500]
        }
        for i, r in enumerate(requests)
    ]

    response = llm.invoke([
        SystemMessage(content=SYSTEM_PROMPT),
        HumanMessage(content=f"""
Name these {len(summary)} HTTP requests from {target_host}:
{json.dumps(summary, indent=2)}

IMPORTANT:
- Return JSON array with exactly {len(summary)} items in same order
- For POST requests: only include assertions that would be in the RESPONSE data, not request body
- For login/Account post: look for "Welcome", "Sign Out", "My Account", or similar success indicators
- Use partial string matches (e.g., search for "Fish" not exact "Fish Category")
""")
    ])

    raw = response.content.strip()
    if raw.startswith("```"):
        lines = raw.split("\n")
        lines = lines[1:] if lines[0].startswith("```") else lines
        lines = lines[:-1] if lines and lines[-1].strip() == "```" else lines
        raw = "\n".join(lines).strip()

    # Post-process: Fix login assertions
    try:
        metas = json.loads(raw)
        for i, meta in enumerate(metas):
            request = requests[i] if i < len(requests) else {}
            is_login = request.get("method") == "POST" and "Account.action" in request.get("path", "")
            
            if is_login and "assert_contains" in meta:
                contains = meta.get("assert_contains", [])
                if "Welcome" in contains and "Invalid" in str(contains):
                    meta["assert_contains"] = [c for c in contains if "Invalid" not in c]
        
        raw = json.dumps(metas)
    except:
        pass

    return raw


def detect_csrf_tokens(requests: List[Dict[str, Any]]) -> Set[str]:
    """Find CSRF tokens in POST request bodies."""
    csrf_fields = set()
    for r in requests:
        for key in r["post_data"]:
            for pattern in CSRF_PATTERNS:
                if pattern.lower() in key.lower():
                    csrf_fields.add(key)
    return csrf_fields


def find_login_step(requests: List[Dict[str, Any]]) -> int:
    """
    Find the login request.
    Supports both:
    - Form-based logins: POST Account.action with signon/username
    - API logins: POST /api/login, /auth/login, /login with username/password
    """
    for i, r in enumerate(requests):
        if r["method"] == "POST":
            path = r["path"].lower()
            post_data = r["post_data"]
            
            # Form-based login (e.g., PetStore)
            if "account.action" in path and ("signon" in post_data or "username" in post_data):
                return i
            
            # API login patterns (e.g., /api/login, /auth/login, /login, /v1/login, etc.)
            if any(login_path in path for login_path in ["/login", "/signin", "/authenticate", "/auth"]):
                if "username" in post_data or "password" in post_data or "email" in post_data:
                    return i
    
    return -1


def detect_auth_token_in_response(response_body: str) -> tuple:
    """
    Detect authentication token in JSON response body.
    Looks for common token field names used in REST APIs.
    Returns (token_field_name, token_value) or (None, None).
    """
    if not response_body:
        return None, None
    
    try:
        data = json.loads(response_body)
        
        # Common token field names in REST APIs
        token_fields = [
            "access_token", "accessToken", 
            "token", 
            "jwt", 
            "auth_token", "authToken",
            "bearer_token", "bearerToken",
            "id_token", "idToken",
            "session_token", "sessionToken"
        ]
        
        for field in token_fields:
            if field in data and isinstance(data[field], str) and len(data[field]) > 0:
                return field, data[field]
        
        # Check nested data object
        if "data" in data and isinstance(data["data"], dict):
            for field in token_fields:
                if field in data["data"] and isinstance(data["data"][field], str):
                    return field, data["data"][field]
    
    except (json.JSONDecodeError, TypeError):
        pass
    
    return None, None


def build_argument(name, value):
    """Build a single HTTPArgument element."""
    return f"""              <elementProp name="{xml(name)}" elementType="HTTPArgument">
                <boolProp name="HTTPArgument.always_encode">false</boolProp>
                <stringProp name="Argument.name">{xml(name)}</stringProp>
                <stringProp name="Argument.value">{xml(value)}</stringProp>
                <stringProp name="Argument.metadata">=</stringProp>
                <boolProp name="HTTPArgument.use_equals">true</boolProp>
              </elementProp>"""


def build_regex_extractor(var_name, regex, use_headers="false"):
    return f"""          <RegexExtractor guiclass="RegexExtractorGui" testclass="RegexExtractor" testname="Extract - {xml(var_name)}" enabled="true">
            <stringProp name="RegexExtractor.useHeaders">{use_headers}</stringProp>
            <stringProp name="RegexExtractor.refname">{xml(var_name)}</stringProp>
            <stringProp name="RegexExtractor.regex">{xml(regex)}</stringProp>
            <stringProp name="RegexExtractor.template">$1$</stringProp>
            <stringProp name="RegexExtractor.default">NOT_FOUND</stringProp>
            <intProp name="RegexExtractor.match_no">1</intProp>
          </RegexExtractor>
          <hashTree/>"""


def build_jsessionid_extractor():
    return build_regex_extractor("jsessionid", r"jsessionid=([A-Fa-f0-9]+)", use_headers="true")


def build_url_rewrite_modifier():
    return """        <URLRewritingModifier guiclass="URLRewritingModifierGui" testclass="URLRewritingModifier" testname="URL Re-writing Modifier - jsessionid" enabled="true">
          <stringProp name="argument.name">jsessionid</stringProp>
          <boolProp name="argument.match_value">false</boolProp>
          <boolProp name="argument.encode">false</boolProp>
          <boolProp name="cache_value">true</boolProp>
          <boolProp name="sslSticky">false</boolProp>
        </URLRewritingModifier>
        <hashTree/>"""


def build_header_manager(headers_dict):
    """Build a HeaderManager with custom headers."""
    if not headers_dict:
        return ""
    
    header_elements = ""
    for name, value in headers_dict.items():
        header_elements += f'''            <elementProp name="{xml(name)}" elementType="Header">
              <stringProp name="Header.name">{xml(name)}</stringProp>
              <stringProp name="Header.value">{xml(value)}</stringProp>
            </elementProp>
'''
    
    return f"""        <HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="HTTP Header Manager" enabled="true">
          <collectionProp name="HeaderManager.headers">
{header_elements}          </collectionProp>
        </HeaderManager>
        <hashTree/>
"""


def build_listener(gui_class, name):
    return f"""        <ResultCollector guiclass="{gui_class}" testclass="ResultCollector" testname="{name}" enabled="true">
          <boolProp name="ResultCollector.error_logging">false</boolProp>
          <objProp name="saveConfig">
            <value class="SampleSaveConfiguration">
              <time>true</time><latency>true</latency><timestamp>true</timestamp>
              <success>true</success><label>true</label><code>true</code>
              <message>true</message><threadName>true</threadName><dataType>true</dataType>
              <encoding>false</encoding><assertions>true</assertions><subresults>true</subresults>
              <responseData>false</responseData><samplerData>false</samplerData><xml>false</xml>
              <fieldNames>true</fieldNames><responseHeaders>false</responseHeaders>
              <requestHeaders>false</requestHeaders><responseDataOnError>false</responseDataOnError>
              <saveAssertionResultsFailureMessage>true</saveAssertionResultsFailureMessage>
              <bytes>true</bytes><sentBytes>true</sentBytes><url>true</url>
              <threadCounts>true</threadCounts><idleTime>true</idleTime><connectTime>true</connectTime>
            </value>
          </objProp>
          <stringProp name="filename"></stringProp>
        </ResultCollector>
        <hashTree/>"""


def build_sampler(req, meta, csrf_fields, idx, login_step=-1, auth_token_name=None):
    """
    Build one HTTPSamplerProxy.
    req         = raw HAR data (path, method, query_params, post_data)
    meta        = LLM output (name, assert_contains, assert_not_contains)
    login_step  = index of login request (keep actual CSRF values, don't use variables)
    auth_token_name = name of auth token field (e.g., "access_token") for Bearer token APIs
    """
    name        = meta.get("name", f"Step {idx+1}")
    method      = req["method"]
    path        = req["path"]
    query       = req["query_params"]
    body        = dict(req["post_data"])  # copy
    post_raw_json = req.get("post_raw_json")  # Raw JSON if this is a JSON API request
    a_yes       = meta.get("assert_contains", [])
    a_no        = meta.get("assert_not_contains", [])

    # Replace CSRF token values with JMeter variables
    # This applies to ALL requests, including login
    # Extractors from prior steps populate these variables
    # On first iteration, they contain values from earlier GET requests
    # On subsequent iterations, they contain extracted values from prior responses
    for field in csrf_fields:
        if field in body:
            var_name = field.lstrip("_")  # _sourcePage → sourcePage
            body[field] = f"${{{var_name}}}"

    # Build path string — query params joined with & (raw, not escaped yet)
    if query:
        q_parts = "&".join(
            f"{k}={v}" if v else f"{k}=" for k, v in query.items()
        )
        full_path = f"{path}?{q_parts}"
    else:
        full_path = path

    # Build POST body XML
    # CRITICAL: For JSON API requests, send as raw body, not form-encoded
    post_body_raw = False
    custom_headers = {}  # Headers to add for this sampler
    
    # Add Authorization header for requests AFTER login (if auth token detected)
    if auth_token_name and login_step >= 0 and idx > login_step:
        custom_headers["Authorization"] = f"Bearer ${{{auth_token_name}}}"
    
    if method == "POST" and body:
        if post_raw_json:
            # JSON API request — send as raw JSON body
            post_body_raw = True
            custom_headers["Content-Type"] = "application/json"
            # In raw mode, put the JSON in a raw body element
            args_xml = f'            <elementProp name="" elementType="HTTPArgument"><boolProp name="HTTPArgument.always_encode">false</boolProp><stringProp name="Argument.value">{xml(post_raw_json)}</stringProp><stringProp name="Argument.metadata">=</stringProp><boolProp name="HTTPArgument.use_equals">true</boolProp></elementProp>'
            args_xml = f"""            <collectionProp name="Arguments.arguments">
{args_xml}
            </collectionProp>"""
        else:
            # Form-encoded or legacy request — send as individual arguments
            args_items = "\n".join(build_argument(k, v) for k, v in body.items())
            args_xml = f"""            <collectionProp name="Arguments.arguments">
{args_items}
            </collectionProp>"""
    else:
        args_xml = '            <collectionProp name="Arguments.arguments"/>'

    # Build sampler with proper raw body handling
    sampler = f"""        <HTTPSamplerProxy guiclass="HttpTestSampleGui" testclass="HTTPSamplerProxy" testname="{xml(name)}" enabled="true">
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments" guiclass="HTTPArgumentsPanel" testclass="Arguments" testname="User Defined Variables">
{args_xml}
          </elementProp>
          <stringProp name="HTTPSampler.path">{xml(full_path)}</stringProp>
          <stringProp name="HTTPSampler.method">{method}</stringProp>
          <boolProp name="HTTPSampler.follow_redirects">true</boolProp>
          <boolProp name="HTTPSampler.auto_redirects">false</boolProp>
          <boolProp name="HTTPSampler.use_keepalive">true</boolProp>
          <boolProp name="HTTPSampler.postBodyRaw">{str(post_body_raw).lower()}</boolProp>
        </HTTPSamplerProxy>"""
    
    # Build header manager XML if needed
    header_manager_xml = build_header_manager(custom_headers)

    # Assertions
    assertions = ""
    for text in a_yes:
        assertions += f"""
          <ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="Assert contains &apos;{xml(text)}&apos;" enabled="true">
            <collectionProp name="Asserion.test_strings">
              <stringProp name="49586">{xml(text)}</stringProp>
            </collectionProp>
            <stringProp name="Assertion.custom_message">Expected &apos;{xml(text)}&apos; not found in: {xml(name)}</stringProp>
            <stringProp name="Assertion.test_field">Assertion.response_data</stringProp>
            <boolProp name="Assertion.assume_success">false</boolProp>
            <intProp name="Assertion.test_type">2</intProp>
          </ResponseAssertion>
          <hashTree/>"""

    for text in a_no:
        assertions += f"""
          <ResponseAssertion guiclass="AssertionGui" testclass="ResponseAssertion" testname="Assert NOT &apos;{xml(text)}&apos;" enabled="true">
            <collectionProp name="Asserion.test_strings">
              <stringProp name="49586">{xml(text)}</stringProp>
            </collectionProp>
            <stringProp name="Assertion.custom_message">Unexpected &apos;{xml(text)}&apos; found in: {xml(name)}</stringProp>
            <stringProp name="Assertion.test_field">Assertion.response_data</stringProp>
            <boolProp name="Assertion.assume_success">false</boolProp>
            <intProp name="Assertion.test_type">6</intProp>
          </ResponseAssertion>
          <hashTree/>"""

    # Extractors
    extractor_xml = ""

    # jsessionid extractor on first step
    if idx == 0:
        extractor_xml += "\n" + build_jsessionid_extractor()

    # Auth token extractor on login step (for Bearer token authentication)
    if auth_token_name and idx == login_step:
        # Extract token from JSON response (e.g., {"access_token": "eyJ..."})
        regex = f'"{auth_token_name}"\\s*:\\s*"([^"]+)"'
        extractor_xml += "\n" + build_regex_extractor(auth_token_name, regex)

    # HYBRID FIX: Extract CSRF tokens from EVERY response
    # Login succeeds with real CSRF values from HAR
    # Then we extract fresh tokens from every response
    # So variables always stay current for next request
    for field in csrf_fields:
        var_name = field.lstrip("_")
        regex    = f'name="{re.escape(field)}"[^>]*value="([^"]+)"'
        extractor_xml += "\n" + build_regex_extractor(var_name, regex)

    # Combine sampler + header manager (if JSON request) + assertions + extractors
    hashTree_content = header_manager_xml + assertions + extractor_xml
    return f"{sampler}\n        <hashTree>{hashTree_content}\n        </hashTree>"


def build_jmx(requests, metas, uses_jsessionid, csrf_fields, login_step, target_host, auth_token_name=None):
    """Build complete JMX file."""
    samplers = "\n".join(
        build_sampler(req, meta, csrf_fields, i, login_step, auth_token_name)
        for i, (req, meta) in enumerate(zip(requests, metas))
    )

    listeners = "\n".join([
        build_listener("ViewResultsFullVisualizer", "View Results Tree"),
        build_listener("SummaryReport", "Summary Report"),
        build_listener("StatVisualizer", "Aggregate Report"),
    ])

    url_rewrite = build_url_rewrite_modifier() if uses_jsessionid else ""

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<jmeterTestPlan version="1.2" properties="5.0" jmeter="5.6.3">
  <hashTree>
    <TestPlan guiclass="TestPlanGui" testclass="TestPlan" testname="HAR Generated - {target_host}" enabled="true">
      <boolProp name="TestPlan.functional_mode">false</boolProp>
      <boolProp name="TestPlan.serialize_threadgroups">false</boolProp>
      <elementProp name="TestPlan.user_defined_variables" elementType="Arguments" guiclass="ArgumentsPanel" testclass="Arguments" testname="User Defined Variables" enabled="true">
        <collectionProp name="Arguments.arguments"/>
      </elementProp>
    </TestPlan>
    <hashTree>
      <ThreadGroup guiclass="ThreadGroupGui" testclass="ThreadGroup" testname="Users" enabled="true">
        <stringProp name="ThreadGroup.on_sample_error">continue</stringProp>
        <elementProp name="ThreadGroup.main_controller" elementType="LoopController" guiclass="LoopControlPanel" testclass="LoopController" testname="Loop Controller" enabled="true">
          <boolProp name="LoopController.continue_forever">false</boolProp>
          <stringProp name="LoopController.loops">1</stringProp>
        </elementProp>
        <intProp name="ThreadGroup.num_threads">10</intProp>
        <intProp name="ThreadGroup.ramp_time">10</intProp>
        <boolProp name="ThreadGroup.same_user_on_next_iteration">true</boolProp>
      </ThreadGroup>
      <hashTree>
        <ConfigTestElement guiclass="HttpDefaultsGui" testclass="ConfigTestElement" testname="HTTP Request Defaults" enabled="true">
          <stringProp name="HTTPSampler.domain">{target_host}</stringProp>
          <stringProp name="HTTPSampler.port">443</stringProp>
          <stringProp name="HTTPSampler.protocol">https</stringProp>
          <stringProp name="HTTPSampler.contentEncoding">UTF-8</stringProp>
          <elementProp name="HTTPsampler.Arguments" elementType="Arguments" guiclass="HTTPArgumentsPanel" testclass="Arguments" testname="User Defined Variables">
            <collectionProp name="Arguments.arguments"/>
          </elementProp>
        </ConfigTestElement>
        <hashTree/>
        <CookieManager guiclass="CookiePanel" testclass="CookieManager" testname="HTTP Cookie Manager" enabled="true">
          <collectionProp name="CookieManager.cookies"/>
          <boolProp name="CookieManager.clearEachIteration">true</boolProp>
          <boolProp name="CookieManager.controlledByThreadGroup">false</boolProp>
        </CookieManager>
        <hashTree/>
        <HeaderManager guiclass="HeaderPanel" testclass="HeaderManager" testname="HTTP Header Manager" enabled="true">
          <collectionProp name="HeaderManager.headers">
            <elementProp name="Accept" elementType="Header">
              <stringProp name="Header.name">Accept</stringProp>
              <stringProp name="Header.value">text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8</stringProp>
            </elementProp>
            <elementProp name="Accept-Language" elementType="Header">
              <stringProp name="Header.name">Accept-Language</stringProp>
              <stringProp name="Header.value">en-US,en;q=0.5</stringProp>
            </elementProp>
          </collectionProp>
        </HeaderManager>
        <hashTree/>
        {url_rewrite}
{samplers}
{listeners}
      </hashTree>
    </hashTree>
  </hashTree>
</jmeterTestPlan>"""


async def jmeter_har_combined_node(state: Dict[str, Any]) -> Dict[str, Any]:
    """
    Combined HAR Agent - Parses HAR file and generates JMX in one step.
    
    Args:
        state: LangGraph state containing:
            - har_file_path: Path to HAR file
            - output_dir: Output directory
            
    Returns:
        Dictionary with JMX file path and metadata
    """
    start_time = time.time()
    
    log.info("\n" + "=" * 80)
    log.info("#### JMETER HAR AGENT - STARTED ####")
    log.info("=" * 80)
    
    try:
        har_file_path = state.get("har_file_path", "")
        output_dir = Path(state.get("output_dir", "."))
        
        log.info(f"HAR File: {har_file_path}")
        log.info(f"Output Dir: {output_dir}")
        
        # Extract target host from HAR file
        with open(har_file_path, "r", encoding="utf-8") as f:
            har = json.load(f)
        
        entries = har.get("log", {}).get("entries", [])
        if not entries:
            raise Exception("No entries found in HAR file")
        
        first_url = entries[0].get("request", {}).get("url", "")
        parsed = urlparse(first_url)
        target_host = parsed.netloc
        log.info(f"Extracted target host: {target_host}")
        
        # Parse HAR
        requests, uses_jsessionid = parse_har(har_file_path, target_host)
        
        if not requests:
            raise Exception("No relevant requests found in HAR file")
        
        log.info(f"\n📋 Requests captured from HAR:")
        for i, r in enumerate(requests):
            body_info = f" | POST: {list(r['post_data'].keys())}" if r['post_data'] else ""
            log.info(f"   {i+1:2}. {r['method']:4} {r['path']}{body_info}")
        
        # Detect CSRF and login
        csrf_fields = detect_csrf_tokens(requests)
        login_step = find_login_step(requests)
        auth_token_name = None
        
        # Detect auth token in login response (e.g., JWT, Bearer token)
        if login_step >= 0:
            login_response = requests[login_step].get("resp_body", "")
            auth_token_name, _ = detect_auth_token_in_response(login_response)
            if auth_token_name:
                log.info(f"\n🔑 Auth token detected: {auth_token_name}")
                log.info(f"   Will extract from login response and inject into subsequent requests")
        
        if csrf_fields:
            log.info(f"\n🔐 CSRF tokens detected: {csrf_fields}")
            if login_step >= 0:
                log.info(f"   Login found at step {login_step + 1}")
        
        if uses_jsessionid:
            log.info("Adding jsessionid handling")
        
        # LLM naming
        llm = _get_llm()
        raw_json = llm_name_steps(requests, llm, target_host)
        
        # Parse LLM output
        try:
            metas = json.loads(raw_json)
            while len(metas) < len(requests):
                idx = len(metas) + 1
                metas.append({
                    "name": f"{idx:02d} - Step {idx}",
                    "assert_contains": [],
                    "assert_not_contains": []
                })
            log.info(f"   ✅ {len(metas)} step names parsed")
        except json.JSONDecodeError as e:
            log.error(f"   ❌ JSON error: {e}")
            metas = [
                {"name": f"{i+1:02d} - {r['method']} {r['path']}", "assert_contains": [], "assert_not_contains": []}
                for i, r in enumerate(requests)
            ]
        
        # Build JMX
        log.info(f"\n📝 Generating JMX file...")
        jmx_content = build_jmx(requests, metas, uses_jsessionid, csrf_fields, login_step, target_host, auth_token_name)
        
        # Save file
        jmx_filename = "har_performance_test.jmx"
        jmx_path = output_dir / jmx_filename
        output_dir.mkdir(parents=True, exist_ok=True)
        
        with open(jmx_path, 'w', encoding='utf-8') as f:
            f.write(jmx_content)
        
        log.info(f"JMX file created: {jmx_path}")
        log.info(f"File size: {jmx_path.stat().st_size:,} bytes")
        
        total_time = time.time() - start_time
        
        log.info("=" * 80)
        log.info(f"HAR AGENT COMPLETE: {len(requests)} tests in {total_time:.2f}s")
        log.info("=" * 80 + "\n")
        
        return {
            "status": "success",
            "jmx_file": str(jmx_path),
            "jmx_filename": jmx_filename,
            "test_count": len(requests),
            "base_url": f"https://{target_host}",
            "target_host": target_host,
            "uses_jsessionid": uses_jsessionid,
            "csrf_fields": list(csrf_fields),
            "login_step": login_step,
        }
    
    except Exception as e:
        log.error(f"HAR Agent error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### HAR AGENT FAILED ####")
        log.error("=" * 80 + "\n")
        return {
            "status": "failed",
            "error": str(e),
        }
