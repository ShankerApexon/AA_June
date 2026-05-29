"""
Healer Node for Swagger API Agentic Workflow.

Responsibilities:
- Analyze test failures
- Use LLM to fix failing tests
- Iteratively heal tests up to max_iterations
- Track permanent failures
"""

print("[HEALER-IMPORT] Starting healer_agentic.py import...")

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

print("[HEALER-IMPORT] Imported standard libraries...")

from langchain_openai import AzureChatOpenAI
from utils.token_logging import TokenLoggingCallbackHandler

print("[HEALER-IMPORT] Imported AzureChatOpenAI...")

from langchain_core.messages import HumanMessage

print("[HEALER-IMPORT] Imported HumanMessage...")

log = logging.getLogger("HealerSwaggerAgentic")


def _get_llm() -> AzureChatOpenAI:
    """Get Azure OpenAI LLM instance."""
    from api.app_utils import load_config
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0,
        callbacks=[TokenLoggingCallbackHandler("HealerSwaggerAgentic")],
    )


def _sanitize_error_message(error_msg: str) -> str:
    """
    Remove problematic localhost URLs from error message to prevent LLM from copying them.
    
    The LLM sees error messages with Call logs containing URLs like:
      - → POST http://localhost/v2/pet
      - → GET http://localhost/v2/pet/123
    
    And copies those exact URLs into the "fixed" code. We need to redact them
    so the LLM doesn't use them as templates.
    """
    if not error_msg:
        return error_msg
    
    # Remove localhost URLs from call logs
    # Pattern: → METHOD http://localhost:PORT/PATH or → METHOD http://localhost/PATH
    sanitized = re.sub(
        r'(→\s+(?:GET|POST|PUT|DELETE|PATCH|HEAD)\s+)http://localhost(?::\d+)?(/\S*)',
        r'\1<INCORRECT_URL_REMOVED>\2',
        error_msg,
        flags=re.IGNORECASE
    )
    
    # Also remove http://localhost in other contexts
    sanitized = re.sub(
        r'http://localhost(?::\d+)?(?=/|$)',
        '<INCORRECT_URL_REMOVED>',
        sanitized,
        flags=re.IGNORECASE
    )
    
    # Remove old style http:// hardcoded domains
    sanitized = re.sub(
        r'(https?://[^/\s>]+)(:\d+)?(/\S+)',
        r'<INCORRECT_DOMAIN_REMOVED>\3',
        sanitized
    )
    
    return sanitized


def _sanitize_healer_output(code: str) -> str:
    """
    Sanitize healer-generated code to replace hardcoded localhost URLs with BASE_URL.
    
    This is a defense-in-depth measure to catch any localhost URLs that the healer LLM
    might have generated in the code, even after prompt guidance.
    """
    if not code:
        return code
    
    # Pattern 1: Replace hardcoded localhost URLs in await request.* calls
    # http://localhost/v2/pet → ${BASE_URL}/pet
    # http://localhost:80/v2/pet → ${BASE_URL}/pet
    sanitized = re.sub(
        r"(['\"`])http://localhost(?::\d+)?/v2(/[^'\"` ]*)",
        r"\1${BASE_URL}\2",
        code
    )
    
    # Pattern 2: Replace in string concatenation context
    # 'http://localhost' + '/v2' + '/pet' → '${BASE_URL}' + '' + '/pet'
    sanitized = re.sub(
        r"(['\"])http://localhost(?::\d+)?(['\"])",
        r"\1${BASE_URL}\2",
        sanitized
    )
    
    # Pattern 3: Replace in template literals that somehow got double-quoted
    # await request.post("http://localhost/v2/pet", ...) → await request.post(`${BASE_URL}/pet`, ...)
    # But only if it's not already a template literal
    sanitized = re.sub(
        r'await\s+request\.(get|post|put|delete|patch)\s*\(\s*["\']http://localhost(?::\d+)?/v2(/[^"\']*)',
        r'await request.\1(`${BASE_URL}\2',
        sanitized
    )
    
    return sanitized


def _extract_test_code(file_content: str, test_name: str) -> Optional[tuple[str, str]]:
    """
    Extract specific test code from spec file using position-based approach.
    This avoids regex issues with special Unicode characters (en-dash, etc).
    Returns: (actual_test_name, test_code) or (None, None)
    """
    
    def extract_all_tests():
        """Extract all test blocks from file content with their names."""
        tests_with_positions = []
        
        # Find all test( occurrences
        import re
        for match in re.finditer(r"test\s*\(", file_content):
            start_pos = match.start()
            
            # Find the opening quote
            quote_start = file_content.find("'", match.end())
            if quote_start == -1:
                quote_start = file_content.find('"', match.end())
            if quote_start == -1:
                quote_start = file_content.find("`", match.end())
            
            if quote_start == -1:
                continue
            
            quote_char = file_content[quote_start]
            quote_end = file_content.find(quote_char, quote_start + 1)
            
            if quote_end == -1:
                continue
            
            test_name_str = file_content[quote_start + 1:quote_end]
            
            # Find the function body start (after =>)
            arrow_pos = file_content.find("=>", quote_end)
            
            if arrow_pos == -1:
                continue
            
            brace_start = file_content.find("{", arrow_pos)
            if brace_start == -1:
                continue
            
            # Find matching closing brace
            brace_count = 0
            end_pos = brace_start
            for i in range(brace_start, len(file_content)):
                if file_content[i] == "{":
                    brace_count += 1
                elif file_content[i] == "}":
                    brace_count -= 1
                    if brace_count == 0:
                        end_pos = i
                        break
            
            test_code = file_content[start_pos:end_pos + 3]  # +3 for });
            tests_with_positions.append((test_name_str, test_code, start_pos))
        
        return tests_with_positions
    
    # Get all tests
    all_tests = extract_all_tests()
    
    if not all_tests:
        log.warning(f"Could not extract any tests from spec file")
        return (None, None)
    
    # If test_name is generic, try to match the first failing test
    if 'unknown' in test_name.lower() or 'failed' in test_name.lower():
        log.info(f"Generic test name: {test_name}. Found {len(all_tests)} tests in file")
        # Return the first test's code (likely to be the problematic one)
        if all_tests:
            actual_name, test_code, _ = all_tests[0]
            log.info(f"Using first test: {actual_name}")
            return (actual_name, test_code)
    else:
        # Try to find exact match
        for actual_name, test_code, _ in all_tests:
            if actual_name == test_name:
                log.info(f"Found exact match: {actual_name}")
                return (actual_name, test_code)
        
        # Try case-insensitive match
        test_name_lower = test_name.lower()
        for actual_name, test_code, _ in all_tests:
            if actual_name.lower() == test_name_lower:
                log.info(f"Found case-insensitive match: {actual_name}")
                return (actual_name, test_code)
        
        # Fallback: find best partial match
        for actual_name, test_code, _ in all_tests:
            if test_name in actual_name or actual_name in test_name:
                log.info(f"Found partial match: {actual_name}")
                return (actual_name, test_code)
    
    log.warning(f"Could not find test: {test_name}")
    return (None, None)


def _build_heal_prompt(
    test_name: str,
    test_code: str,
    error_message: str,
    test_plan: Dict[str, Any],
) -> str:
    """Build LLM prompt for test healing with DETAILED error context."""
    
    # SANITIZE ERROR MESSAGE: Remove localhost URLs so LLM doesn't copy them
    sanitized_error_msg = _sanitize_error_message(error_message)
    
    # Find matching test case in plan
    matching_case = None
    for test_case in test_plan.get("tests", []):
        if test_case.get("name") == test_name or test_case.get("description") == test_name:
            matching_case = test_case
            break
    
    case_info = json.dumps(matching_case, indent=2) if matching_case else "Not found in plan"
    
    # Parse error message for specific patterns (use original message for detection)
    has_404 = "404" in error_message or "not found" in error_message.lower()
    has_undefined = "undefined" in error_message.lower() or "Received: undefined" in error_message
    has_401 = "401" in error_message or "unauthorized" in error_message.lower()
    has_403 = "403" in error_message or "forbidden" in error_message.lower()
    has_400 = "400" in error_message or "bad request" in error_message.lower()
    has_500 = "500" in error_message or "internal server error" in error_message.lower()
    has_timeout = "timeout" in error_message.lower() or "timed out" in error_message.lower()
    has_content_type = "content-type" in error_message.lower() or "application/json" in error_message.lower()
    has_cors = "cors" in error_message.lower() or "cross-origin" in error_message.lower()
    has_status_error = "Expected:" in error_message and "Received:" in error_message
    is_json_error = "expected" in error_message.lower() and "received" in error_message.lower()
    has_network = "econnrefused" in error_message.lower() or "network" in error_message.lower() or "getaddrinfo" in error_message.lower()
    has_ssl = "ssl" in error_message.lower() or "certificate" in error_message.lower() or "https" in error_message.lower()
    
    # Build SPECIFIC guidance based on error type
    error_guidance = ""
    
    if has_401 or has_403:
        error_guidance = f"""
 CRITICAL: Authentication/Authorization Error ({error_message.split()[0] if error_message else 'Unknown'})

This means the request needs authentication or doesn't have permission.

SOLUTIONS:
1. ADD AUTHENTICATION HEADERS:
```
const response = await request.get(`${{baseURL}}/pet/12345`, {{
  headers: {{
    'Authorization': 'Bearer YOUR_TOKEN_HERE',
    'Content-Type': 'application/json'
  }}
}});
```

2. CHECK IF API NEEDS API_KEY:
```
const response = await request.get(`${{baseURL}}/pet/12345`, {{
  headers: {{
    'x-api-key': process.env.API_KEY || 'test-key',
    'Content-Type': 'application/json'
  }}
}});
```

3. VERIFY TOKEN IS VALID:
```
// Get a fresh token first
const authResp = await request.post(`${{baseURL}}/auth/login`, {{
  data: {{ username: 'test', password: 'test' }}
}});
const token = (await authResp.json()).token;

// Use the token
const petResp = await request.get(`${{baseURL}}/pet/12345`, {{
  headers: {{ 'Authorization': `Bearer ${{token}}` }}
}});
```

4. IGNORE SSL IF NEEDED (already enabled in config):
The test config has ignoreHTTPSErrors: true set, so HTTPS should work.
If still failing, verify the API is accessible.
"""
    elif has_500:
        error_guidance = """
 CRITICAL: Server Error (500 Internal Server Error)

The API server encountered an error while processing your request.

SOLUTIONS:
1. VERIFY DATA IS VALID:
```
// Check request body has all required fields
const response = await request.post(`${baseURL}/pet`, {
  data: { 
    id: 12345,           // Required: ID
    name: 'Test Pet',    // Required: Name
    status: 'available'  // Required: Status (one of: available, pending, sold)
  }
});
```

2. ADD ERROR DETAILS FOR DEBUGGING:
```
const resp = await request.post(`${baseURL}/pet`, { data: {...} });
if (!resp.ok()) {
  const errorBody = await resp.text();
  console.log('Server Error:', resp.status(), errorBody);
  throw new Error(`Server returned ${resp.status()}: ${errorBody}`);
}
```

3. WAIT FOR SERVER / RETRY:
```
let response;
for (let i = 0; i < 3; i++) {
  response = await request.post(`${baseURL}/pet`, { data: {...} });
  if (response.ok()) break;
  await new Promise(r => setTimeout(r, 1000)); // Wait 1s before retry
}
expect(response.ok()).toBeTruthy();
```

The error is on the server side, not your test. If this persists, contact API support.
"""
    elif has_timeout:
        error_guidance = """
 CRITICAL: Request Timeout

The request took too long to complete.

SOLUTIONS:
1. INCREASE TIMEOUT:
```
const response = await request.get(`${baseURL}/pet/12345`, {
  timeout: 60000  // Increase to 60 seconds
});
```

2. OPTIMIZE REQUEST (for large responses):
```
// If fetching lists, maybe filter/paginate
const response = await request.get(`${baseURL}/pets?limit=10&skip=0`);
```

3. SET GLOBAL TIMEOUT IN CONFIG:
The playwright.config.ts already has timeout set. Check if API is slow.
"""
    elif has_400:
        error_guidance = """
 CRITICAL: Bad Request (400)

The request format or data is invalid.

SOLUTIONS:
1. CHECK REQUIRED FIELDS ARE PRESENT:
```
const response = await request.post(`${baseURL}/pet`, {
  data: { 
    id: 12345,
    name: 'Valid Name',
    status: 'available'  // Check spelling of enum values
  }
});
```

2. VALIDATE DATA TYPES:
```
// Correct: number for id
data: { id: 12345, ... }
// Wrong: string for id
data: { id: '12345', ... }  // May cause 400

// Correct: string for name
data: { name: 'Pet Name', ... }
// Wrong: number for name
data: { name: 123, ... }
```

3. CHECK ENUM VALUES:
```
// Status must be one of these exact values
status: 'available'  //  Correct
status: 'pending'    //  Correct  
status: 'sold'       //  Correct
status: 'Available'  //  Wrong (case sensitive)
status: 'active'     //  Wrong (not valid)
```

4. REMOVE EXTRA FIELDS:
```
// Only send fields that API expects
data: { id: 12345, name: 'Pet', status: 'available' }
// Don't send unknown fields
data: { id: 12345, name: 'Pet', status: 'available', unknownField: 'value' }
```
"""
    elif has_content_type:
        error_guidance = """
 CRITICAL: Content-Type Mismatch

The request headers don't match the request format.

SOLUTIONS:
1. FOR JSON REQUESTS (most common):
```
const response = await request.post(`${baseURL}/pet`, {
  data: { id: 12345, name: 'Pet', status: 'available' },
  headers: { 'Content-Type': 'application/json' }  // Explicit is ok but usually auto-set
});
```

2. FOR FORM DATA:
```
const response = await request.post(`${baseURL}/pet/12345/uploadImage`, {
  form: { image: 'base64_encoded_image_here' },  // Use 'form' not 'data'
  headers: { 'Content-Type': 'application/x-www-form-urlencoded' }
});
```

3. FOR MULTIPART/FORM-DATA:
```
const response = await request.post(`${baseURL}/pet/12345/uploadImage`, {
  multipart: { 
    file: fs.createReadStream('./image.png')
  }
  // Don't set Content-Type manually - Playwright will set it
});
```

4. DEFAULT HEADERS IN CONFIG:
Check playwright.config.ts for extraHTTPHeaders that might conflict.
"""
    elif has_cors:
        error_guidance = """
 CRITICAL: CORS Error

The browser/client isn't allowed to make requests to this origin.

SOLUTIONS:
1. VERIFY BASE URL IS CORRECT:
```
// Should match the API server origin
baseURL: '<YOUR_API_BASE_URL>'
// Not a different port or hostname
```

2. USE SAME PROTOCOL:
```
// Both should be https or both http
baseURL: 'https://api.example.com'
// Not mixing https://api.example.com with http://api.example.com
```

3. ADD REQUIRED HEADERS:
```
const response = await request.get(`${baseURL}/pet/12345`, {
  headers: {
    'Origin': '<YOUR_API_BASE_URL>',
    'Access-Control-Request-Method': 'GET'
  }
});
```

This is usually NOT a test code problem - it's a server configuration issue.
The test config already has ignoreHTTPSErrors: true which helps.
"""
    elif has_ssl:
        error_guidance = """
 CRITICAL: SSL/TLS Certificate Error

The HTTPS connection has a certificate issue.

SOLUTIONS:
1. THE CONFIG ALREADY HANDLES THIS:
```
// playwright.config.ts already has:
use: { ignoreHTTPSErrors: true }
// This ignores certificate errors
```

2. IF STILL FAILING, VERIFY URL:
```
// Check baseURL uses correct protocol
baseURL: '<YOUR_API_BASE_URL>'  //  HTTPS
// Not HTTP
baseURL: 'http://...'  //  HTTP (not secure)
```

3. FOR SELF-SIGNED CERTIFICATES:
Playwright is already configured to ignore SSL errors, so this should work.

If persistent, the API server's TLS configuration may be broken.
"""
    elif has_network:
        error_guidance = """
 CRITICAL: Network/Connection Error

Cannot reach the API server.

SOLUTIONS:
1. VERIFY SERVER IS RUNNING:
```
// Check the baseURL is accessible
baseURL: '<YOUR_API_BASE_URL>'
// Can you reach this in a browser? Try accessing it manually.
```

2. VERIFY BASEURL FORMAT:
```
// Correct
baseURL: '<YOUR_API_BASE_URL>'
// Wrong
baseURL: '<YOUR_API_BASE_URL>/'  // Extra slash
baseURL: '<YOUR_API_BASE_URL>'  // Missing https://
```

3. CHECK ENVIRONMENT:
```
// Is the API accessible from your network?
// Any firewalls or proxies blocking the connection?
// Are you behind a corporate proxy?
```

4. PING THE SERVER:
```
// Use a simple GET first to verify connectivity
const response = await request.get(baseURL);
console.log('Server response:', response.status());
```

This is a connectivity issue, not a test code problem.
"""
    elif has_undefined:
        error_guidance = """
 CRITICAL: Value is UNDEFINED

This means a variable or field is not being set properly. DIAGNOSIS:
- If it's "data.id is undefined": The response JSON doesn't have an "id" field
- If it's "updateResp is undefined": The request failed or response is null
- If it's in an expect: The variable wasn't extracted from response

FIX CHECKLIST:
1.  Make sure the API response contains the expected field (id, name, etc.)
2.  Use await before calling response.json()
3.  Check that response.ok() is true before parsing JSON
4.  Log or console.log the actual response to see what you're getting
5.  Don't assume the response structure - validate it exists

EXAMPLE FIX:
```
const updateResp = await request.put(`${baseURL}/pet`, {
  data: { id: 12345, name: 'Updated Dog', status: 'sold' }
});

// ALWAYS check response is ok first
expect(updateResp.ok()).toBeTruthy();  // Make sure request succeeded

// THEN parse JSON
const data = await updateResp.json();

// THEN access fields - but FIRST check they exist
console.log('Response data:', data);  // Debug: what did we actually get?
expect(data).toBeDefined();           // Does response have content?
expect(data.id).toBeDefined();        // Does id field exist?
if (data.id !== undefined) {
  expect(data.id).toBe(12345);        // NOW check the value
}
```
"""
    elif has_404:
        error_guidance = """
 CRITICAL: 404 Error - Resource Not Found

The endpoint or resource doesn't exist. SOLUTIONS:

1. CREATE RESOURCE IN SAME TEST (SIMPLEST):
```
test('Test Case – updatePetWithForm', async ({ request, baseURL }) => {
  // Create the pet first
  const createResp = await request.post(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Test Pet', status: 'available' }
  });
  expect(createResp.ok()).toBeTruthy();
  
  // THEN update it
  const updateResp = await request.put(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Updated', status: 'sold' }
  });
  expect(updateResp.ok()).toBeTruthy();
  const data = await updateResp.json();
  expect(data.id).toBe(12345);
});
```

2. Check endpoint path is EXACT (copy from Swagger spec):
   -  `/pet` not `/pets` or `/pet/` (extra slash)
   -  `/pet/{petId}` uses ACTUAL ID like `/pet/12345`
   -  Path parameters are filled in: `${baseURL}/pet/12345`

3. Create shared pet data in beforeAll (module-level):
```
// TOP OF FILE - BEFORE test() calls
let createdPetId = 12345;

test.beforeAll(async ({ request, baseURL }) => {
  const resp = await request.post(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Shared Pet', status: 'available' }
  });
  const data = await resp.json();
  createdPetId = data.id;
});

test('Use that pet in other tests', async ({ request, baseURL }) => {
  const resp = await request.get(`${baseURL}/pet/${createdPetId}`);
  expect(resp.ok()).toBeTruthy();
});
```
"""
        error_guidance = """
 CRITICAL: Value is UNDEFINED

This means a variable or field is not being set properly. DIAGNOSIS:
- If it's "data.id is undefined": The response JSON doesn't have an "id" field
- If it's "updateResp is undefined": The request failed or response is null
- If it's in an expect: The variable wasn't extracted from response

FIX CHECKLIST:
1.  Make sure the API response contains the expected field (id, name, etc.)
2.  Use await before calling response.json()
3.  Check that response.ok() is true before parsing JSON
4.  Log or console.log the actual response to see what you're getting
5.  Don't assume the response structure - validate it exists

EXAMPLE FIX:
```
const updateResp = await request.put(`${baseURL}/pet`, {
  data: { id: 12345, name: 'Updated Dog', status: 'sold' }
});

// ALWAYS check response is ok first
expect(updateResp.ok()).toBeTruthy();  // Make sure request succeeded

// THEN parse JSON
const data = await updateResp.json();

// THEN access fields - but FIRST check they exist
console.log('Response data:', data);  // Debug: what did we actually get?
expect(data).toBeDefined();           // Does response have content?
expect(data.id).toBeDefined();        // Does id field exist?
if (data.id !== undefined) {
  expect(data.id).toBe(12345);        // NOW check the value
}
```
"""
    elif has_404:
        error_guidance = """
 CRITICAL: 404 Error - Resource Not Found

The endpoint or resource doesn't exist. SOLUTIONS:

1. CREATE RESOURCE IN SAME TEST (SIMPLEST):
```
test('Test Case – updatePetWithForm', async ({ request, baseURL }) => {
  // Create the pet first
  const createResp = await request.post(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Test Pet', status: 'available' }
  });
  expect(createResp.ok()).toBeTruthy();
  
  // THEN update it
  const updateResp = await request.put(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Updated', status: 'sold' }
  });
  expect(updateResp.ok()).toBeTruthy();
  const data = await updateResp.json();
  expect(data.id).toBe(12345);
});
```

2. Check endpoint path is EXACT (copy from Swagger spec):
   -  `/pet` not `/pets` or `/pet/` (extra slash)
   -  `/pet/{petId}` uses ACTUAL ID like `/pet/12345`
   -  Path parameters are filled in: `${baseURL}/pet/12345`

3. Create shared pet data in beforeAll (module-level):
```
// TOP OF FILE - BEFORE test() calls
let createdPetId = 12345;

test.beforeAll(async ({ request, baseURL }) => {
  const resp = await request.post(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Shared Pet', status: 'available' }
  });
  const data = await resp.json();
  createdPetId = data.id;
});

test('Use that pet in other tests', async ({ request, baseURL }) => {
  const resp = await request.get(`${baseURL}/pet/${createdPetId}`);
  expect(resp.ok()).toBeTruthy();
});
```
"""
    else:
        error_guidance = """
COMPREHENSIVE CRUD TEST HEALING GUIDE:

═══ CREATE (POST) OPERATIONS ═══
 Use POST to create new resources: request.post(`${baseURL}/pet`, { data: {...} })
 Always include all REQUIRED fields in the body
 Accept 200, 201, or 202 as success states
 Extract created resource ID from response for later use
 Example:
  const createResp = await request.post(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Test Pet', status: 'available' }
  });
  expect([200, 201].includes(createResp.status())).toBeTruthy();
  const createdData = await createResp.json();
  expect(createdData.id).toBeDefined();

═══ READ (GET) OPERATIONS ═══
 Use GET to fetch resources: request.get(`${baseURL}/pet/12345`)
 Always include path parameters: /pet/{id} becomes /pet/12345
 Handle 404 if resource doesn't exist
 Validate response.ok() before parsing JSON
 Example:
  const getResp = await request.get(`${baseURL}/pet/${petId}`);
  expect(getResp.ok()).toBeTruthy();
  const data = await getResp.json();
  expect(data.id).toBe(petId);

═══ UPDATE (PUT/PATCH) OPERATIONS ═══
 Use PUT for full updates: request.put(`${baseURL}/pet`, { data: {...} })
 Use PATCH for partial updates (if API supports)
 NEVER use POST for updates - this is the most common mistake!
 Include the resource ID in the request body
 Example (CORRECT):
  const updateResp = await request.put(`${baseURL}/pet`, {
    data: { id: 12345, name: 'Updated Name', status: 'sold' }
  });
  expect(updateResp.ok()).toBeTruthy();

═══ DELETE (DELETE) OPERATIONS ═══
 Use DELETE for resources: request.delete(`${baseURL}/pet/12345`)
 DELETE by ID in URL path, not in body
 Accept 200, 204 (no content), or other success codes
 Verify deletion by attempting to GET the resource (should 404)
 Example:
  const deleteResp = await request.delete(`${baseURL}/pet/${petId}`);
  expect([200, 204].includes(deleteResp.status())).toBeTruthy();
  
  // Verify it's gone
  const getResp = await request.get(`${baseURL}/pet/${petId}`);
  expect(getResp.status()).toBe(404);

═══ COMMON MISTAKES TO FIX ═══
1.  POST instead of PUT for updates → FIX: Use request.put()
2.  Wrong endpoint path (/pets instead of /pet) → FIX: Copy exact path from Swagger
3.  Missing path parameters (/pet instead of /pet/12345) → FIX: Include IDs
4.  Accessing undefined fields → FIX: Check response.ok() before parsing JSON
5.  Not creating dependent resources → FIX: Create resource in test first
6.  Wrong HTTP status expectations → FIX: Accept 200, 201, 204 as success
7.  Mixing request body formats → FIX: Use { data: {...} } for JSON, { form: {...} } for form data

═══ VALIDATION CHECKLIST ═══
□ response.ok() returns true (or check specific status code)
□ response.status() is in acceptable range (200, 201, 202, 204)
□ response.json() parses without error (use await)
□ Response contains expected fields (id, name, status, etc.)
□ Field values match what was sent (or API defaults)
□ No undefined errors when accessing response fields
"""

    
    return f"""You are an expert Playwright API test engineer fixing BROKEN tests.

️  CRITICAL: BASE_URL IS AVAILABLE
The test file has this at the top (you will use it):
```typescript
const BASE_URL = '<YOUR_API_BASE_URL>';
```

ALWAYS use this BASE_URL variable in ALL requests. DO NOT hardcode localhost or any domain.
Use template literals: `${{BASE_URL}}/path`

FAILING TEST: {test_name}

CURRENT TEST CODE:
```typescript
const BASE_URL = '<YOUR_API_BASE_URL>';
{test_code}
```

API SPEC FROM DOCX:
{case_info}

ERROR DETAILS (FULL):
{sanitized_error_msg}

{error_guidance}

YOUR TASK:
1. Analyze the error and current test code
2. Identify the ROOT CAUSE
3. Generate FIXED test code that passes
4. Make minimal changes - don't rewrite everything
5. Return ONLY the fixed test code (full test function - NO const BASE_URL line needed)

IMPORTANT:
- Match the original test name exactly
- Fix the specific error, don't guess
- Use actual values, not placeholders
- Include all necessary assertions
- Handle both success and error cases
-  ALWAYS use `${{BASE_URL}}/path` in requests
-  NEVER hardcode localhost, http://, or any domain

RETURN: Fixed TypeScript test code ONLY (no explanations, no markdown)
The test code should NOT include const BASE_URL - that's already in the file.
"""
    
    crud_guidance = ""
    if has_404 and not is_first_test:
        crud_guidance = """
 CRITICAL: 404 Error Detected (Resource Not Found)

This error means the endpoint or resource doesn't exist. SOLUTION:

OPTION 1 (SIMPLEST): Create the pet IN THE SAME TEST before updating it
```
test('Test Case – updatePetWithForm', async ({ request }) => {
  const BASE_URL = '<YOUR_API_BASE_URL>';
  
  // STEP 1: Create a pet - post can return 200 or 201
  const createResp = await request.post(`${BASE_URL}/pet`, {
    data: { id: 12345, name: 'Test Pet', status: 'available' }
  });
  expect(createResp.ok()).toBeTruthy();
  expect([200, 201].includes(createResp.status())).toBeTruthy();
  
  // STEP 2: Update the pet we just created (use PUT /pet with JSON body)
  const updateResp = await request.put(`${BASE_URL}/pet`, {
    data: { id: 12345, name: 'Updated Pet', status: 'sold' }
  });
  expect(updateResp.ok()).toBeTruthy();
  expect([200, 201].includes(updateResp.status())).toBeTruthy();
  const data = await updateResp.json();
  expect(data.id).toBe(12345);
});
```

OPTION 2: Use test.beforeAll (MUST be at FILE/MODULE level, NOT in test)
️  CRITICAL: beforeAll must be OUTSIDE all test() functions
️  It can ONLY be at the very top of the file, after imports
️  DO NOT put it inside test() function - that causes the error you're seeing

```
// TOP OF FILE (module level)
const BASE_URL = '<YOUR_API_BASE_URL>';
let createdPetId: number;

test.beforeAll(async ({ request }) => {
  const response = await request.post(`${BASE_URL}/pet`, { 
    data: { id: 12345, name: 'Test Pet', status: 'available' }
  });
  const created = await response.json();
  createdPetId = created.id;
});

test('Test Case – updatePetWithForm', async ({ request }) => {
  // Update using PUT /pet with JSON body
  const response = await request.put(`${BASE_URL}/pet`, {
    data: { id: createdPetId, name: 'Updated Name', status: 'sold' }
  });
});
```

CRITICAL RULES:
 DO NOT put test.beforeAll() inside any test() function
 DO NOT put test.beforeAll() inside test.describe() 
 DO put test.beforeAll() at the FILE/MODULE level only
 Place it AFTER imports, BEFORE first test() call
"""
    else:
        crud_guidance = """
HANDLING TEST FAILURES - Test Data Chain:

If test is failing because resource doesn't exist:

SIMPLEST FIX: Create the resource within the same test before using it:
```
test('Test Case – updatePetWithForm', async ({ request, baseURL }) => {
  // STEP 1: Create the resource
  const createResp = await request.post(`${baseURL}/resource`, {
    data: { id: 12345, name: 'Test Resource', status: 'available' }
  });
  expect(createResp.ok()).toBeTruthy();
  
  // STEP 2: Now update/operate on the resource we just created
  const updateResp = await request.put(`${baseURL}/resource`, {
    data: { id: 12345, name: 'Updated', status: 'sold' }
  });
  expect(updateResp.ok()).toBeTruthy();
  const data = await updateResp.json();
  expect(data.id).toBe(12345);
});
```

This works because:
1. Resource is created first 
2. Resource now exists with proper id
3. Subsequent operations can now find the resource
4. Test validates operations in sequence

This is simpler than beforeAll and doesn't require managing module-level state.

KEY PRINCIPLES FOR ANY API:
- Create dependencies WITHIN the same test, not in beforeAll
- Use actual HTTP methods specified in API spec (GET, POST, PUT, DELETE, PATCH)
- Match request body format to API spec (JSON vs form data)
- Handle both successful and edge case status codes
- Always validate response structure matches API spec
"""
    
    return f"""You are an expert Playwright API test engineer debugging test failures.

️  CRITICAL URL RULE - MUST FOLLOW:
 ALWAYS use the BASE_URL variable with full URL: `${{BASE_URL}}/pet`
 ALWAYS use template literals with BASE_URL: `${{BASE_URL}}/pet/{{petId}}`  
 If BASE_URL not defined, add: const BASE_URL = '<YOUR_API_BASE_URL>';
 NEVER use bare relative paths like /pet (they default to localhost)
 NEVER use hardcoded URLs like http://localhost/pet, http://petstore.local/pet
 NEVER use environment variables: process.env.API_BASE_URL, process.env.API_URL

The request context requires FULL URLs with BASE_URL variable - not relative paths.

Examples:
 const BASE_URL = '<YOUR_API_BASE_URL>';
 const response = await request.get(`${{BASE_URL}}/pet/123`);
 const response = await request.post(`${{BASE_URL}}/pet`, {{ data: {...} }});
 const response = await request.put(`${{BASE_URL}}/pet`, {{ data: {...} }});
 const response = await request.delete(`${{BASE_URL}}/pet/123`);

 const response = await request.get(`/pet/123`);  // WRONG - defaults to localhost
 const response = await request.get(`http://localhost/pet/123`);  // WRONG - hardcoded
 const response = await request.get(`${{process.env.API_URL}}/pet`);  // WRONG - env var

FAILING TEST: {test_name}

TEST SPECIFICATION (from DOCX):
{case_info}

ERROR DETAILS:
{error_message}

CURRENT TEST CODE:
{test_code}

{crud_guidance}

COMMON API ISSUES & FIXES:

1. **"Playwright Test did not expect test.beforeAll() to be called here"**:
   - ERROR: beforeAll is inside test() function or wrong location
   - FIX: Use the simpler approach - create resource IN the same test, not beforeAll
   - Example: Create pet → Update same pet → Validate, all in one test

2. **404 Not Found**:
   - Resource doesn't exist - create it first in same test
   - Wrong endpoint - check against Swagger spec
   - Missing path parameter - use actual ID value, not placeholder

2. **400 Bad Request**:
   - Invalid request body - check JSON structure
   - Missing required fields - include all mandatory fields
   - Wrong Content-Type header - use 'application/json' or 'application/x-www-form-urlencoded'

3. **Status Code Mismatch (Expected 201, got 200)**:
   - POST/PUT operations can return EITHER 200 or 201
   - Use: `expect([200, 201].includes(response.status())).toBeTruthy()`
   - Do NOT hard-code `expect(response.status()).toBe(201)` - APIs vary
   - Accept both: Create/Update can return 200 (OK) or 201 (Created)

4. **Response validation errors**:
   - Response structure doesn't match expectations - validate actual response structure
   - Missing properties - API may not return all fields
   - Type mismatches - convert to correct type

4. **Form-based endpoints** (application/x-www-form-urlencoded):
   - Use 'form' parameter: {{ form: {{ name: 'value', status: 'value' }} }}
   - NOT 'data' parameter
   - Set proper Content-Type header

5. **JSON-based endpoints**:
   - Use 'data' parameter: {{ data: {{ id: 123, name: 'value' }} }}
   - Set Content-Type: application/json
   - Must include all required fields from spec

REQUEST METHOD PATTERNS & EXPECTED STATUS CODES:
- POST (Create): Status [200, 201] OK ← Accept both!
- PUT (Update): Status [200, 201] OK ← Accept both!
- GET (Read): Status [200] OK
- DELETE (Delete): Status [200, 204] OK ← Accept both!

CRITICAL: Don't hard-code single status codes. Use arrays:
 WRONG: expect(response.status()).toBe(201)
 RIGHT: expect([200, 201].includes(response.status())).toBeTruthy()

REQUEST METHOD PATTERNS:

RESPONSE VALIDATION:
- POST/PUT: Check response.ok() first
- Validate status: expect([200, 201].includes(response.status()))
- Parse JSON: const data = await response.json()
- Validate content: expect(data.id).toBe(expectedId)
- Handle missing fields: Use optional chaining or type guards

CRITICAL RULES FOR FIXES:
 DO:
  - Return ONLY the test function (start with test(', end with }});)
  - Use baseURL and build URLs: `${{baseURL}}/endpoint`
  - Create resources within the test if needed (don't use beforeAll)
  - Use proper async/await syntax
  - Validate response structure before accessing properties
  - Use proper headers (Content-Type application/json or x-www-form-urlencoded)

 DON'T:
  - Include imports, describe blocks, or module-level code
  - Use hardcoded URLs - always use baseURL
  - Call test.beforeAll() - it must be in separate code
  - Use test.describe() blocks
  - Mix JSON and form data formats
  - Fork control flow or use extra logic outside test body

MOST IMPORTANT:
- Return a SINGLE test() function only
- The function starts with: test('
- The function ends with: }});
- Everything the test needs should be INSIDE the function
- NO beforeAll, NO describe, NO imports, NO module-level variables

FIX STRATEGY:
1. First check: Is this operation trying to use a non-existent resource? → Create it first
2. Second check: Is the endpoint/method correct? → Compare with Swagger spec
3. Third check: Is the request body valid? → Match API requirements
4. Fourth check: Is response validation correct? → Validate actual response structure
5. Last: Run test to verify fix works

OUTPUT: Return the complete, fixed test function only. No explanations.
"""


async def _heal_test_with_llm(
    test_name: str,
    test_code: str,
    error_message: str,
    test_plan: Dict[str, Any],
) -> str:
    """Use LLM to fix a failing test."""
    try:
        llm = _get_llm()
        prompt = _build_heal_prompt(test_name, test_code, error_message, test_plan)
        
        log.info(f"Healing test: {test_name}")
        
        response = await llm.ainvoke([HumanMessage(content=prompt)])
        healed_code = response.content.strip()
        
        # Remove markdown if present
        if healed_code.startswith("```"):
            healed_code = re.sub(r"^```.*?\n", "", healed_code)
            healed_code = re.sub(r"\n```$", "", healed_code)
        
        # CRITICAL: Remove any imports or test.use that LLM might have added
        # The test file already has imports at the top, so we only want the test function
        healed_code = re.sub(r"^import\s+.*?;\n", "", healed_code, flags=re.MULTILINE)
        healed_code = re.sub(r"^test\.use\(.*?\);\n", "", healed_code, flags=re.MULTILINE)
        healed_code = healed_code.strip()
        
        # CRITICAL: Sanitize healer output - replace any hardcoded localhost URLs with BASE_URL
        healed_code = _sanitize_healer_output(healed_code)
        
        log.info(f"Healed test code length: {len(healed_code)} chars")
        return healed_code
    
    except Exception as e:
        log.error(f"Error healing {test_name}: {e}")
        return test_code  # Return original if healing fails


async def _update_test_in_file(
    spec_file_path: str,
    test_name: str,
    new_code: str,
) -> bool:
    """Replace test code in spec file by matching test name."""
    try:
        with open(spec_file_path, "r", encoding="utf-8") as f:
            content = f.read()
        
        # Find and replace the test with improved regex
        # Pattern: test('EXACT_TEST_NAME', async (...) => { ... });
        escaped_name = re.escape(test_name)
        
        # More flexible pattern that handles multiline test bodies
        pattern = (
            r"test\(\s*['\"`]" + escaped_name + r"['\"`]\s*,\s*async\s*\(\s*\{[^}]*\}\s*\)\s*=>\s*\{.*?^\}\);"
        )
        
        # Try to find the test
        match = re.search(pattern, content, re.MULTILINE | re.DOTALL)
        
        if match:
            old_test = match.group(0)
            new_content = content.replace(old_test, new_code, 1)
            
            with open(spec_file_path, "w", encoding="utf-8") as f:
                f.write(new_content)
            
            log.info(f"Successfully updated test in file: {test_name}")
            return True
        
        log.warning(f"Could not find test pattern for: {test_name}")
        return False
    
    except Exception as e:
        log.error(f"Error updating test in file: {e}")
        return False


async def _run_single_test(
    output_dir: str,
    test_name: str,
    base_url: str = "",
) -> Dict[str, Any]:
    """
    Run a single test and return result with detailed error info.
    Extracts full error context from Playwright output.
    """
    try:
        # Use test name as-is without modification to ensure grep matches correctly
        cmd = f'npx playwright test --grep "{test_name}"'
        
        import subprocess
        import os
        
        # Set up environment with API_BASE_URL
        env = os.environ.copy()
        if base_url:
            env["API_BASE_URL"] = base_url
            log.info(f"Set API_BASE_URL={base_url} for healer test execution")
        
        result = subprocess.run(
            cmd,
            cwd=output_dir,
            shell=True,
            capture_output=True,
            timeout=60,
            text=True,
            env=env,
        )
        
        # Check if test passed
        passed = result.returncode == 0
        
        # Extract FULL error details from Playwright output
        full_output = result.stdout + "\n" + result.stderr
        error_details = ""
        http_status = None
        
        if not passed:
            # Extract the error block from Playwright output
            lines = full_output.split('\n')
            in_error_block = False
            error_block = []
            
            for i, line in enumerate(lines):
                # Start capturing error block when we see common error indicators
                if any(x in line for x in ['Error:', 'Expected:', 'Received:', 'at ', '[chromium]']):
                    in_error_block = True
                
                if in_error_block:
                    error_block.append(line)
                    # Stop capturing after 30 lines to get full error context
                    if len(error_block) > 30:
                        break
            
            error_details = "\n".join(error_block)  # Get FULL error context
            if not error_details:
                error_details = full_output[-500:]  # Fallback to last 500 chars
            
            # Try to extract HTTP status code
            status_match = re.search(r'(40[0-9]|50[0-9]|20[0-9])', error_details)
            if status_match:
                http_status = status_match.group(1)
        
        log.info(f"  Test execution: return_code={result.returncode}, passed={passed}")
        if error_details:
            log.info(f"  Error details:\n{error_details[:500]}")
        if http_status:
            log.info(f"  HTTP Status: {http_status}")
        
        return {
            "passed": passed,
            "stdout": result.stdout,
            "stderr": result.stderr,
            "error_details": error_details,
            "http_status": http_status,
            "command": cmd,
            "return_code": result.returncode,
        }
    
    except asyncio.TimeoutError:
        return {
            "passed": False,
            "error": "Test execution timeout (60s)",
        }
    except Exception as e:
        log.error(f"Error running test: {e}")
        return {
            "passed": False,
            "error": str(e),
        }


async def process_healer(
    output_dir: str,
    test_plan: Dict[str, Any],
    execution_results: List[Dict[str, Any]],
    failed_tests: List[str],
    max_iterations: int = 3,
    base_url: str = "",
    generated_tests_code: str = "",  # In-memory test code from generator
    artifacts_path: str = "",  # NEW: Path to artifacts folder
) -> Dict[str, Any]:
    """
    Main healer node processor - ENHANCED WITH ROBUST RETRY LOGIC.
    
    Heals failing tests using LLM with up to max_iterations retries.
    
    Inputs: Output directory, test plan, execution results, failed tests list, base_url
    Outputs: Healed tests list, permanent failures
    """
    log.info("\n" + "=" * 80)
    log.info("#### HEALER PROCESSING STARTED (LLM-based test healing) ####")
    log.info("=" * 80)
    log.info(f"Healer Node: Starting with {len(failed_tests)} failed tests (max {max_iterations} retries)")
    
    import tempfile
    import shutil
    from pathlib import Path
    
    test_temp_dir = None  # Temp directory for running healed tests
    
    try:
        if not failed_tests:
            log.info("No failed tests to heal")
            return {
                "status": "completed",
                "healed_tests": [],
                "permanent_failures": [],
                "healer_iterations": 0,
                "log": "No tests required healing"
            }
        
        # Create temp directory for running healed tests (or use artifacts folder)
        if artifacts_path:
            test_temp_dir = artifacts_path
            log.info(f"Using artifacts folder for healer: {test_temp_dir}")
        else:
            test_temp_dir = tempfile.mkdtemp(prefix="healer_tests_")
            log.info(f"Created healer temp directory: {test_temp_dir}")
        
        # Set up test files in directory
        tests_subdir = Path(test_temp_dir) / "tests"
        tests_subdir.mkdir(parents=True, exist_ok=True)
        
        # Write playwright config
        # CRITICAL: Use base_url from state, never hardcode defaults
        final_base_url = base_url
        if not final_base_url:
            log.error("CRITICAL: base_url is not provided to healer! Tests will fail without valid API base URL.")
        log.info(f"Healer: Creating config with baseURL={final_base_url if final_base_url else '(empty - will fail)'}")
        config_content = f"""import {{ defineConfig, devices }} from '@playwright/test';
export default defineConfig({{
  testDir: './tests',
  testMatch: '**/*.spec.ts',
  timeout: 30000,
  outputDir: './test-results',
  reporters: [['json', {{ outputFile: '../playwright-results.json' }}]],
  use: {{
    baseURL: '{final_base_url}',
    ignoreHTTPSErrors: true,
  }},
  projects: [{{
    name: 'chromium',
    use: {{ ...devices['Desktop Chrome'] }},
  }}],
}});"""
        
        config_file = Path(test_temp_dir) / "playwright.config.ts"
        with open(config_file, "w", encoding="utf-8") as f:
            f.write(config_content)
        log.info(f"Wrote playwright.config.ts to healer temp: {config_file}")
        
        # Write package.json
        package_json = {
            "name": "healer-tests",
            "version": "1.0.0",
            "scripts": {"test": "playwright test"},
            "devDependencies": {"@playwright/test": "^1.40.0"}
        }
        package_file = Path(test_temp_dir) / "package.json"
        with open(package_file, "w", encoding="utf-8") as f:
            import json
            json.dump(package_json, f, indent=2)
        log.info(f"Wrote package.json to healer temp: {package_file}")
        
        # Install dependencies (CRITICAL - needed for npx playwright test to work)
        log.info("Installing Playwright dependencies in healer temp directory...")
        import subprocess
        try:
            result = subprocess.run(
                "npm install",
                cwd=test_temp_dir,
                shell=True,
                capture_output=True,
                timeout=120,
                text=True,
            )
            if result.returncode == 0:
                log.info(f" npm install completed successfully")
            else:
                log.error(f"npm install failed: {result.stderr}")
                raise Exception(f"npm install failed: {result.stderr}")
        except subprocess.TimeoutExpired:
            log.error("npm install timed out (120s)")
            raise Exception("npm install timed out")
        except Exception as e:
            log.error(f"Error installing dependencies: {e}")
            raise
        # This is critical for finding test code in the spec file
        test_id_to_name = {}
        for result in execution_results:
            test_id = result.get("test_id", "")
            test_name = result.get("test_name", "")
            if test_id and test_name:
                test_id_to_name[test_id] = test_name
                log.info(f"Mapped: {test_id} → {test_name}")
        
        spec_file_path = os.path.join(output_dir, "tests", "api.spec.ts")
        
        # Use in-memory test code if available, otherwise try to read from disk (fallback)
        if generated_tests_code:
            log.info("Using in-memory generated test code (no disk read)")
            spec_content = generated_tests_code
        else:
            # Fallback to disk read for backward compatibility
            if not os.path.exists(spec_file_path):
                log.error(f"Spec file not found: {spec_file_path} and no in-memory test code provided")
                return {
                    "status": "failed",
                    "error": f"Spec file not found: {spec_file_path}",
                    "healed_tests": [],
                    "permanent_failures": failed_tests,
                }
            with open(spec_file_path, "r", encoding="utf-8") as f:
                spec_content = f.read()
        
        healed_tests = []
        permanent_failures = []
        healer_iteration = 0
        
        # CRITICAL: Filter to ONLY heal 5XX server errors
        # Skip non-5XX errors (4XX, connection errors, auth issues, etc.)
        five_xx_tests = []  # Tests with 5XX errors only
        non_five_xx_tests = []  # Tests with other errors - mark as permanent failures
        
        for test_id in failed_tests:
            # Find error message for this test
            error_msg_for_test = ""
            actual_test_name = test_id_to_name.get(test_id, test_id)
            for result in execution_results:
                result_test_name = result.get("test_name", "")
                if (actual_test_name in result_test_name or 
                    result_test_name in actual_test_name or 
                    test_id in result.get("test_id", "")):
                    error_msg_for_test = result.get("error_message", "")
                    break
            
            # Check if it's a 5XX error (server error only)
            is_5xx = error_msg_for_test and any(code in error_msg_for_test for code in ["500", "502", "503", "504", "505"])
            
            if is_5xx:
                five_xx_tests.append(test_id)
                log.info(f"  [5XX Server Error] Will heal: {actual_test_name}")
            else:
                non_five_xx_tests.append(test_id)
                log.warning(f"  [Non-5XX Error] Skipping heal (not a server issue): {actual_test_name}")
        
        # Mark non-5XX as permanent failures (not healer's responsibility)
        if non_five_xx_tests:
            log.warning(f"Skipping {len(non_five_xx_tests)} non-5XX errors (not server issues) - these should be fixed by test generation")
            permanent_failures.extend([
                {"name": t, "reason": "Not a 5XX server error - generator should fix"} 
                for t in non_five_xx_tests
            ])
        
        # Healing iterations - up to max_iterations (ONLY for 5XX errors)
        while five_xx_tests and healer_iteration < max_iterations:
            healer_iteration += 1
            log.info(f" Healing iteration {healer_iteration}/{max_iterations} - {len(five_xx_tests)} 5XX server errors to heal")
            
            tests_to_heal = five_xx_tests.copy()
            five_xx_tests = []
            
            # Use in-memory spec_content directly (already loaded above)
            # No need to re-read from disk
            
            for test_id in tests_to_heal:
                # MAP TEST ID TO ACTUAL TEST NAME
                actual_test_name = test_id_to_name.get(test_id, test_id)
                log.info(f"  Attempting to heal: {test_id} (actual: {actual_test_name})")
                
                # Extract test code using the actual test name
                extracted_name, test_code = _extract_test_code(spec_content, actual_test_name)
                
                if not extracted_name or not test_code:
                    log.error(f"   Could not extract code for: {actual_test_name}")
                    permanent_failures.append({
                        "name": test_id,
                        "reason": "Could not extract test code from spec file"
                    })
                    continue
                
                log.info(f"  Found test: {actual_test_name}, size: {len(test_code)} chars")
                
                # Find error message from execution results
                error_msg = "Test failed (details not available)"
                for result in execution_results:
                    # Try to match by test name (exact or partial)
                    result_test_name = result.get("test_name", "")
                    if (actual_test_name in result_test_name or 
                        result_test_name in actual_test_name or
                        test_id in result.get("test_id", "")):
                        error_msg_found = result.get("error_message")
                        if error_msg_found:
                            error_msg = error_msg_found
                        if error_msg and error_msg != "Test failed (details not available)":
                            log.info(f"  Found error details: {error_msg[:100]}...")
                        break
                
                # Heal the test with LLM
                log.info("  Calling LLM to heal test...")
                healed_code = await _heal_test_with_llm(
                    actual_test_name, test_code, error_msg, test_plan
                )
                
                if not healed_code:
                    log.error(f"   LLM could not generate fix for: {actual_test_name}")
                    permanent_failures.append({
                        "name": test_id,
                        "reason": "LLM could not generate fix"
                    })
                    continue
                
                log.info(f"  Generated fix: {len(healed_code)} chars")
                
                # Update in-memory spec content with healed code
                log.info("  Updating test in memory...")
                # Use in-memory update instead of disk write
                escaped_name = re.escape(actual_test_name)
                pattern = (
                    r"test\(\s*['\"`]" + escaped_name + r"['\"`]\s*,\s*async\s*\(\s*\{[^}]*\}\s*\)\s*=>\s*\{.*?^\}\);"
                )
                match = re.search(pattern, spec_content, re.MULTILINE | re.DOTALL)
                
                if match:
                    # Update in-memory content
                    spec_content = spec_content.replace(match.group(0), healed_code, 1)
                    log.info(f"   Updated test in memory: {actual_test_name}")
                else:
                    log.error(f"   Could not find test pattern for: {actual_test_name}")
                    permanent_failures.append({
                        "name": test_id,
                        "reason": "Could not find test pattern in code"
                    })
                    continue
                
                # Write updated test code to healer temp directory
                spec_file_in_temp = Path(test_temp_dir) / "tests" / "api.spec.ts"
                with open(spec_file_in_temp, "w", encoding="utf-8") as f:
                    f.write(spec_content)
                
                # Run the healed test to verify in temp directory
                log.info("  Testing healed version...")
                test_result = await _run_single_test(test_temp_dir, actual_test_name, base_url=base_url)
                
                if test_result.get("passed"):
                    log.info(f"   5XX server error FIXED: {actual_test_name}")
                    healed_tests.append({
                        "name": actual_test_name,
                        "healed_on_iteration": healer_iteration,
                    })
                else:
                    # Build fresh error message from this iteration's test run
                    fresh_error_details = test_result.get("error_details", "Test failed")
                    http_status = test_result.get("http_status")
                    
                    # Build comprehensive error message for next iteration
                    fresh_error_msg = f"TEST EXECUTION FAILED\n\n"
                    if http_status:
                        fresh_error_msg += f"HTTP Status: {http_status}\n"
                    fresh_error_msg += f"\nError Details:\n{fresh_error_details}\n"
                    fresh_error_msg += f"\nTest Output:\n{test_result.get('stdout', '')}"
                    
                    # Update execution_results with fresh error so next iteration gets FULL context
                    for result in execution_results:
                        result_test_name = result.get("test_name", "")
                        if (actual_test_name in result_test_name or 
                            result_test_name in actual_test_name or
                            test_id in result.get("test_id", "")):
                            result["error_message"] = fresh_error_msg  # FULL error message, no limit
                            break
                    
                    log.warning(f"  ️  5XX Healing iteration {healer_iteration} failed, will retry: {actual_test_name}")
                    log.info(f"  Fresh 5XX error for next iteration: {fresh_error_msg[:300]}...")
                    five_xx_tests.append(test_id)  # Retry only 5XX tests
            
            log.info(f"  5XX Healing iteration {healer_iteration} summary: {len(tests_to_heal) - len(five_xx_tests)} fixed, {len(five_xx_tests)} to retry")
        
        # Remaining 5XX failures after all iterations
        if five_xx_tests:
            permanent_failures.extend([
                {"name": t, "reason": f"5XX error - exceeded max healing iterations ({max_iterations})"}
                for t in five_xx_tests
            ])
        
        log.info(f" Healing complete: {len(healed_tests)} healed, {len(permanent_failures)} permanent failures")
        log.info("\n" + "=" * 80)
        log.info("#### HEALER PROCESSING COMPLETED ####")
        log.info("=" * 80 + "\n")
        
        return {
            "status": "completed",
            "healed_tests": healed_tests,
            "permanent_failures": permanent_failures,
            "healer_iterations": healer_iteration,
            "healed_tests_code": spec_content,  # Return updated test code in memory
            "log": f"Healed {len(healed_tests)} tests in {healer_iteration} iterations"
        }
    
    except Exception as e:
        log.error(f"Healer error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### HEALER PROCESSING FAILED ####")
        log.error("=" * 80 + "\n")
        return {
            "status": "failed",
            "error": str(e),
            "healed_tests": [],
            "permanent_failures": failed_tests,
            "healer_iterations": 0,
        }
    
    finally:
        # Clean up healer temp directory (but only if it's a temp dir, not artifacts)
        if test_temp_dir and not artifacts_path:  # Only delete if not using artifacts
            try:
                shutil.rmtree(test_temp_dir, ignore_errors=True)
                log.info(f"Cleaned up healer temp directory: {test_temp_dir}")
            except Exception as e:
                log.warning(f"Could not clean up healer temp directory: {e}")
