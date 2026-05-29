"""
JMeter Planner Node for JMeter Performance Test Generation

This is the JMeter-specific planner used exclusively by the JMeter workflow.
Separate from the Playwright planner to ensure complete workflow isolation.

Key features:
- Extracts test cases from DOCX files
- Reads Swagger/OpenAPI specifications
- Creates test execution plan with proper dependencies
- Merges document-based tests with Swagger API operations
- Allows multiple tests per endpoint (different test scenarios)

Responsibilities:
- Extract test cases from DOCX files
- Read Swagger API specification
- Create test execution plan with dependencies
- Merge document-based tests with Swagger API operations
"""

import json
import logging
from typing import Any, Dict, List, Optional
from pathlib import Path
import re

from api.app_utils import load_config
from langchain_openai import AzureChatOpenAI
from langchain_core.messages import HumanMessage

log = logging.getLogger("JMeterPlanner")


# def _get_llm() -> AzureChatOpenAI:
#     """Get Azure OpenAI LLM instance."""
#     config = load_config()
#     return AzureChatOpenAI(
#         azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
#         openai_api_version=config.get("Openai", {}).get("API_Version"),
#         azure_endpoint=config.get("Openai", {}).get("API_Base"),
#         api_key=config.get("Openai", {}).get("API_Key"),
#         temperature=0,
#     )


def _extract_assertions_from_document(
    test_name: str,
    method: str,
    steps: List[str],
    expected_results: List[str],
    swagger_operation: Optional[Dict[str, Any]] = None,
    response_schema: Optional[Dict[str, Any]] = None
) -> List[Dict[str, Any]]:
    """
    Extract structured assertions from document test case content.
    Uses Swagger spec to get actual response codes, NOT hardcoded defaults.
    
    CRITICAL: Handles incomplete Swagger specs by assuming REST API standards:
    - POST/PUT should return 200 (even if Swagger only shows errors)
    - DELETE should return 200/204 (even if Swagger only shows errors)
    - GET should return 200 (even if Swagger only shows errors)
    
    CRITICAL: Only extract field assertions if endpoint has response body schema.
    This prevents contradictory assertions (e.g., asserting properties on empty response).
    
    Prioritizes successful response codes (2xx) for CUD operations (POST/PUT/DELETE),
    but includes error codes (4xx) when Swagger defines them.
    """
    assertions = []
    
    # Extract actual response codes from Swagger operation (if available)
    expected_codes = [200]  # Safe default
    
    if swagger_operation and "responses" in swagger_operation:
        # Extract all response codes from Swagger spec
        response_codes = list(swagger_operation.get("responses", {}).keys())
        try:
            # Convert string codes to integers
            all_codes = []
            for code in response_codes:
                if isinstance(code, str) and (code.isdigit() or code == 'default'):
                    if code != 'default':
                        all_codes.append(int(code))
                elif isinstance(code, int):
                    all_codes.append(code)
            
            if all_codes:
                # Prioritize by status:
                # - For POST/PUT (create/update): Prefer 2xx codes, include 4xx if explicitly in Swagger
                # - For GET (read): Prefer 200, add 404 ONLY if in Swagger
                # - For DELETE: Use ONLY what's in Swagger, don't add defaults
                
                successful_codes = [c for c in all_codes if 200 <= c < 300]
                client_error_codes = [c for c in all_codes if 400 <= c < 500]
                
                if method in ["POST", "PUT"]:
                    # Create/Update: REST standard = should return 200/201
                    # If Swagger spec is incomplete and shows no 2xx, assume 200 is valid
                    if successful_codes:
                        expected_codes = successful_codes
                    else:
                        # Incomplete spec - assume standard REST behavior
                        log.warning(f"  ️  {method} {test_name}: Swagger shows no 2xx response - assuming REST standard 200")
                        expected_codes = [200]
                    
                    # Add error codes only if explicitly in Swagger spec
                    if client_error_codes:
                        expected_codes.extend(client_error_codes)
                
                elif method == "GET":
                    # Read: 200 is primary, add 404 ONLY if in Swagger
                    if successful_codes:
                        expected_codes = successful_codes
                    else:
                        # Incomplete spec - assume standard REST behavior
                        log.warning(f"  ️  {method} {test_name}: Swagger shows no 2xx response - assuming REST standard 200")
                        expected_codes = [200]
                    
                    if 404 in all_codes:
                        expected_codes.append(404)
                
                elif method == "DELETE":
                    # Delete: Can return 2xx (success, already deleted, etc) or 4xx (error)
                    # REST standard = 200, 204, 400, 404
                    if successful_codes:
                        expected_codes = successful_codes
                    else:
                        # Incomplete spec - assume standard REST behavior
                        log.warning(f"  ️  {method} {test_name}: Swagger shows no 2xx response - assuming REST standard [200, 204]")
                        expected_codes = [200, 204]
                    
                    # Add error codes from Swagger
                    if client_error_codes:
                        expected_codes.extend(client_error_codes)
                
                else:
                    # Fallback: use all codes from Swagger, default to 200
                    expected_codes = all_codes if all_codes else [200]
                
                log.info(f"  Response codes from Swagger ({method}): {all_codes}")
                log.info(f"  → Using codes: {expected_codes}")
        except (ValueError, TypeError) as e:
            log.warning(f"  Failed to extract codes from Swagger: {e}")
            expected_codes = [200]
    else:
        log.info(f"  No Swagger operation for {method}, using default [200]")
    
    status_assertion = {
        "type": "status_code",
        "expected_codes": sorted(set(expected_codes)),  # Remove duplicates, sort
    }
    assertions.append(status_assertion)
    
    # Parse expected results for specific validations
    expected_text = " ".join(expected_results).lower()
    
    # CRITICAL FIX: Only extract field assertions if endpoint returns response body
    # This prevents contradictory assertions (asserting properties on empty responses)
    has_response_body = response_schema.get("has_response_body", True) if response_schema else True
    
    if has_response_body:
        # Field validations - only if response actually contains data
        if "id" in expected_text:
            assertions.append({"type": "field_match", "field": "id", "description": "ID must match request"})
        
        if "name" in expected_text:
            assertions.append({"type": "field_match", "field": "name", "description": "Name must match request"})
        
        if "status" in expected_text:
            assertions.append({"type": "field_match", "field": "status", "description": "Status must match request"})
        
        # Response structure validation - only for endpoints with bodies
        if method in ["GET", "POST"]:
            assertions.append({"type": "json_response", "description": "Response must be valid JSON"})
    else:
        # No response body - log that we're skipping field assertions
        log.info("  Endpoint has no response body schema - skipping field_match assertions")
        log.info(f"     Document expects: {[f for f in ['id', 'name', 'status'] if f in expected_text]}")
        log.info(f"     But endpoint returns empty body - assertions would fail")
    
    # For delete operations
    if method == "DELETE":
        assertions.append({"type": "deletion_verification", "description": "Verify resource is deleted"})
    
    return assertions


def _extract_response_schema_info(swagger_operation: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Extract response body schema information from Swagger operation.
    
    CRITICAL: Handles incomplete Swagger specs intelligently:
    - If no schema found but method is POST/PUT/GET, assume it returns JSON
    - Only set has_response_body=false for DELETE or when explicitly no schema
    
    Returns dict with:
    - has_response_body: bool - whether endpoint returns JSON body
    - response_properties: list - properties in the response (if schema available)
    - response_status_codes: list - HTTP status codes that return responses
    - notes: str - human-readable info about response format
    """
    schema_info = {
        "has_response_body": False,
        "response_properties": [],
        "response_status_codes": [],
        "notes": "No schema info available"
    }
    
    if not swagger_operation:
        schema_info["notes"] = "No Swagger operation provided"
        return schema_info
    
    try:
        method = (swagger_operation.get("method") or swagger_operation.get("api_method", "")).upper()
        responses = swagger_operation.get("responses", {})
        
        if not responses:
            schema_info["notes"] = "No responses defined in Swagger spec"
            # Assume standard REST behavior if spec is incomplete
            if method in ["POST", "PUT", "GET"]:
                schema_info["has_response_body"] = True
                schema_info["notes"] = f"No responses in spec - assuming {method} returns JSON (REST standard)"
            return schema_info
        
        # Check each response to see if it has a body schema
        for status_code, response_def in responses.items():
            if status_code == "default":
                continue
            
            # Check if response has a schema
            if isinstance(response_def, dict):
                schema = response_def.get("schema")
                
                if schema:
                    # Has explicit schema - means it returns a body
                    schema_info["has_response_body"] = True
                    code_int = int(status_code) if isinstance(status_code, str) and status_code.isdigit() else status_code
                    schema_info["response_status_codes"].append(code_int)
                    
                    # Try to extract property names from schema
                    if isinstance(schema, dict):
                        if schema.get("type") == "object" and "properties" in schema:
                            props = list(schema.get("properties", {}).keys())
                            schema_info["response_properties"].extend(props)
        
        # Determine final response body status
        if not schema_info["has_response_body"]:
            # No schema found in responses - but check if operation type suggests body should exist
            if method in ["POST", "PUT", "GET"]:
                # These methods typically return response bodies in REST APIs
                # If Swagger spec is incomplete, assume body exists
                log.warning(f"    ️  {method} operation has no documented schema - assuming REST standard (returns JSON body)")
                schema_info["has_response_body"] = True
                schema_info["notes"] = f"No response schema in spec - assuming {method} returns JSON body (REST standard)"
            elif method == "DELETE":
                # DELETE operations often don't return bodies
                schema_info["has_response_body"] = False
                schema_info["notes"] = "DELETE operation - assuming no response body"
        
        # Generate notes based on what we found
        if not schema_info["notes"] or "No schema" in schema_info["notes"]:
            if schema_info["has_response_body"]:
                if schema_info["response_properties"]:
                    props_str = ", ".join(schema_info["response_properties"][:5])
                    schema_info["notes"] = f"Returns JSON with properties: {props_str}"
                else:
                    schema_info["notes"] = f"Returns JSON body (status codes: {schema_info['response_status_codes']})"
            else:
                schema_info["notes"] = "Returns status code only (no response body)"
        
        # Remove duplicates
        schema_info["response_status_codes"] = sorted(list(set(schema_info["response_status_codes"])))
        schema_info["response_properties"] = sorted(list(set(schema_info["response_properties"])))
        
    except Exception as e:
        log.warning(f"Error extracting response schema: {e}")
        schema_info["notes"] = f"Error parsing schema: {type(e).__name__}"
    
    return schema_info


def _extract_test_cases_from_docx(docx_path: str) -> List[Dict[str, Any]]:
    """
    V1 FIX: Extract ALL test cases from DOCX without strict CRUD filtering.
    Extract HTTP method from request URL in steps (e.g., "Send POST request to...").
    
    Document-only mode: Extract EXACTLY what's in document, no filtering.
    """
    try:
        from docx import Document
        
        doc = Document(docx_path)
        test_cases = []
        
        log.info("=== [JMeter] DOCX EXTRACTION (ALL TEST CASES, NO FILTERING) ===")
        
        i = 0
        while i < len(doc.paragraphs):
            para = doc.paragraphs[i]
            text = para.text.strip()
            
            # Skip if no "Test Case" marker
            if not text or 'Test Case' not in text:
                i += 1
                continue
            
            # Extract: "Test Case – NAME" format
            test_match = re.match(r'^Test\s+Case\s*[–:\-]\s*(.+?)(?:\s*\(([A-Z]+)\))?\s*$', text, re.IGNORECASE)
            if not test_match:
                i += 1
                continue
            
            extracted_name = test_match.group(1).strip()
            explicit_method = test_match.group(2) if test_match.group(2) else None
            
            log.info(f"[JMeter] Found test case: '{extracted_name}'")
            
            # Extract detailed test case content
            steps = []
            expected_results = []
            request_body = None
            response_fields = []
            
            i += 1
            
            # Collect all lines until next "Test Case" or end of document
            while i < len(doc.paragraphs):
                next_para = doc.paragraphs[i]
                next_text = next_para.text.strip()
                
                # Stop if we hit the next test case
                if next_text and 'Test Case' in next_text:
                    break
                
                # Extract numbered steps (1. 2. 3. etc.)
                step_match = re.match(r'^(\d+)\.\s+(.+)$', next_text)
                if step_match:
                    steps.append(next_text)
                    i += 1
                    continue
                
                # Extract "Expected Result:" or "Expected Results:" sections
                if 'Expected Result' in next_text:
                    expected_results.append(next_text)
                    i += 1
                    # Continue collecting indented lines as part of expected results
                    while i < len(doc.paragraphs):
                        result_para = doc.paragraphs[i]
                        result_text = result_para.text.strip()
                        if not result_text or 'Test Case' in result_text or re.match(r'^(\d+)\.\s+', result_text):
                            break
                        if 'Expected' not in result_text:
                            expected_results.append(result_text)
                        i += 1
                    continue
                
                # FIX: Extract request body - look for "Request Body:" section
                if 'Request Body' in next_text or ('{' in next_text and not request_body):
                    try:
                        # Collect all subsequent lines that might contain JSON
                        json_lines = []
                        json_started = False
                        brace_count = 0
                        
                        # Start from current line
                        for j in range(i, min(i + 50, len(doc.paragraphs))):  # Look ahead max 50 lines
                            line = doc.paragraphs[j].text.strip()
                            
                            # Stop at next test case or numbered step
                            if 'Test Case' in line or (re.match(r'^(\d+)\.\s+', line) and brace_count == 0):
                                break
                            
                            # Count braces to find complete JSON object
                            for char in line:
                                if char == '{':
                                    json_started = True
                                    brace_count += 1
                                elif char == '}':
                                    brace_count -= 1
                            
                            if json_started:
                                json_lines.append(line)
                            
                            # Complete JSON when brace count returns to 0
                            if json_started and brace_count == 0:
                                break
                        
                        # Join and validate JSON
                        if json_lines:
                            potential_json = ' '.join(json_lines)
                            # Try to parse to validate
                            import json as json_lib
                            try:
                                parsed = json_lib.loads(potential_json)
                                request_body = potential_json  # Store raw JSON string
                                log.info(f"[JMeter] ✓ Extracted request body: {len(potential_json)} chars")
                            except json_lib.JSONDecodeError:
                                # If parsing fails, try cleaning up common issues
                                # Remove "Request Body:" prefix if present
                                cleaned = re.sub(r'.*Request\s+Body\s*:?\s*', '', potential_json, flags=re.IGNORECASE)
                                try:
                                    parsed = json_lib.loads(cleaned)
                                    request_body = cleaned
                                    log.info(f"[JMeter] ✓ Extracted request body (cleaned): {len(cleaned)} chars")
                                except:
                                    log.warning(f"[JMeter] ⚠ Failed to parse JSON body")
                    except Exception as e:
                        log.warning(f"[JMeter] Request body extraction error: {e}")
                
                i += 1
            
            # V1 FIX: Extract HTTP method from steps or explicit method in test name
            extracted_method = explicit_method if explicit_method else None
            
            # If no explicit method, try to detect from steps
            if not extracted_method:
                for step in steps:
                    # Look for "Send POST request to" patterns
                    method_match = re.search(r'Send\s+(POST|GET|PUT|DELETE|PATCH)\s+request', step, re.IGNORECASE)
                    if method_match:
                        extracted_method = method_match.group(1).upper()
                        log.info(f"[JMeter] Detected method from steps: {extracted_method}")
                        break
            
            # Default to POST if still not found
            if not extracted_method:
                extracted_method = "POST"
                log.warning(f"[JMeter] No method found, defaulting to POST for: {extracted_name}")
            
            # Use extracted_name as operation_id (will be matched in merge phase)
            operation_id_hint = extracted_name
            
            # Create detailed test case
            # NOTE: DO NOT extract assertions here - we don't have Swagger operation yet!
            # Assertions will be created in the MERGE phase with actual Swagger response codes
            test_case = {
                "name": f"Test Case – {extracted_name}",
                "operation_id": operation_id_hint,
                "description": extracted_name,
                "api_method": extracted_method,
                "api_path": None,  # Will be filled from Swagger
                "steps": steps if steps else [f"Execute {extracted_method} operation"],
                "expected_results": expected_results if expected_results else ["Status code is 200 OK"],
                "request_body": request_body,
                "response_fields": response_fields,
                "assertions": [],  # SET TO EMPTY - will be populated in merge phase with Swagger
            }
            test_cases.append(test_case)
            log.info(f"[JMeter] ✓ {extracted_name} → {extracted_method}")
        
        log.info(f"=== [JMeter] EXTRACTED {len(test_cases)} TESTS (ALL TEST CASES, NO FILTERING) ===")
        return test_cases
    
    except Exception as e:
        log.error(f"Error extracting from DOCX: {e}", exc_info=True)
        return []


def _parse_swagger_ops_to_test_cases(
    swagger_ops: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """Convert Swagger operations to test case formats."""
    test_cases = []
    
    for i, op in enumerate(swagger_ops):
        test_case = {
            "name": op.get("operationId") or f"{op['method']} {op['path']}",
            "operationId": op.get("operationId", ""),  # V1 FIX: PRESERVE operationId for indexing!
            "description": op.get("summary", ""),
            "steps": [
                f"Send {op['method']} request to {op['path']}",
                "Verify response status code",
                "Validate response structure",
            ],
            "expected_result": f"Response status should be 2xx or acceptable error code",
            "api_method": op["method"],  # V1 FIX: Ensure this matches what index expects
            "method": op["method"],  # Keep both for compatibility
            "api_path": op["path"],
            "path": op["path"],  # Keep both for compatibility
            "parameters": op.get("parameters", []),
            "request_body": op.get("requestBody"),
            "responses": op.get("responses", {}),
            "contentTypes": op.get("contentTypes", ["application/json"]),  # NEW: Content types from parser
        }
        test_cases.append(test_case)
    
    return test_cases


def _build_swagger_operation_index(
    swagger_operations: List[Dict[str, Any]]
) -> Dict[str, Dict[str, Any]]:
    """
    PHASE 1 FIX: Build comprehensive index of Swagger operations for exact matching.
    
    Returns dictionary with multiple lookup keys:
    - By operationId (exact match): "addPet" → operation
    - By method+path: "POST:/pet" → operation  
    - By method+path_pattern: "POST:/pet/{id}" → operation
    - By canonical name: "create_pet" → operation
    """
    index = {
        "by_operation_id": {},  # operationId-based lookup (exact)
        "by_method_path": {},   # "METHOD:/path" lookup
        "by_canonical_name": {},  # Normalized name lookup
        "by_method": {},  # Just method lookup (last resort)
    }
    
    for op in swagger_operations:
        operation_id = op.get("operationId", "")
        # Handle both "method" and "api_method" keys (test cases use api_method)
        method = (op.get("method") or op.get("api_method", "")).upper()
        path = op.get("path") or op.get("api_path")
        summary = op.get("summary", "")
        
        # Index 1: By operationId (EXACT MATCH - highest priority)
        if operation_id:
            index["by_operation_id"][operation_id.lower()] = op
        
        # Index 2: By method + path
        if method and path:
            key = f"{method}:{path.lower()}"
            index["by_method_path"][key] = op
        
        # Index 3: By canonical name (normalized operationId or summary)
        canonical_name = (operation_id or summary or "").lower()
        if canonical_name:
            # Remove underscores, CamelCase, etc.
            canonical_name = re.sub(r'([a-z])([A-Z])', r'\1_\2', canonical_name).lower()
            canonical_name = canonical_name.replace(" ", "_")
            if canonical_name:
                index["by_canonical_name"][canonical_name] = op
        
        # Index 4: By method (for fallback)
        if method not in index["by_method"]:
            index["by_method"][method] = []
        index["by_method"][method].append(op)
    
    log.info(f" Built Swagger operation index:")
    log.info(f"    - {len(index['by_operation_id'])} by operationId")
    log.info(f"    - {len(index['by_method_path'])} by method:path")
    log.info(f"    - {len(index['by_canonical_name'])} by canonical name")
    log.info(f"    - {sum(len(v) for v in index['by_method'].values())} by method")
    
    return index


def _find_swagger_operation_exact_match(
    doc_test: Dict[str, Any],
    swagger_index: Dict[str, Any]
) -> Optional[Dict[str, Any]]:
    """
    PHASE 1 FIX: Find exact matching Swagger operation using multi-tier matching.
    
    Matching priority:
    1. Exact operationId match (with aliases for common mismatches)
    2. Exact method+path match
    3. Canonical name match
    4. Preferred path match (e.g., /pet before /pet/{id})
    5. Fallback to first operation with same method
    """
    doc_op_id = doc_test.get("operation_id", "").lower()
    doc_method = doc_test.get("api_method", "").upper()
    doc_path = doc_test.get("api_path", "").lower() if doc_test.get("api_path") else ""
    doc_name = doc_test.get("name", "").lower()
    
    # V1 CRITICAL: Extract resource hint ONCE at the top for reuse across ALL tiers
    # Priority order: specific resource keywords found in test name or operation_id
    analysis_name = (doc_op_id or doc_name or "").lower()
    analysis_name = re.sub(r'[\s\-_]', '', analysis_name)  # Remove separators
    
    resource_hints = ["pet", "user", "product", "order", "store", "inventory", "customer", "account", "item", "cart"]
    resource_hint = None
    for hint in resource_hints:
        if hint in analysis_name:
            resource_hint = hint
            break
    
    # V1 OPERATIONID ALIASES: Map common document operationId mismatches to actual Swagger operationIds
    # This handles cases where document uses different names than Swagger spec
    # NOTE: Petstore v2 uses "uploadFile" not "uploadImage" - no alias needed!
    operationid_aliases = {
        # "uploadfile": "uploadimage",  # REMOVED - Petstore uses "uploadFile" as actual operationId
        # Add aliases only for actual mismatches between document and Swagger
    }
    
    # TIER 1: Exact operationId match (HIGHEST PRIORITY) with alias resolution
    if doc_op_id:
        # Try with alias first
        lookup_id = operationid_aliases.get(doc_op_id, doc_op_id)
        
        if lookup_id in swagger_index["by_operation_id"]:
            op = swagger_index["by_operation_id"][lookup_id]
            swagger_method = (op.get('method') or op.get('api_method', '')).upper()
            swagger_path = op.get('path') or op.get('api_path', '')
            
            # V1 FIX: Validate method matches
            if swagger_method == doc_method:
                if lookup_id != doc_op_id:
                    log.info(f"   Tier 1 ✓ (alias): '{doc_op_id}' → '{lookup_id}' → {doc_method} {swagger_path}")
                else:
                    log.info(f"   Tier 1 ✓ (exact): '{doc_op_id}' → {doc_method} {swagger_path}")
                return op
            else:
                log.warning(f"   Tier 1 ✗ (method mismatch): '{doc_op_id}' found but {doc_method} != {swagger_method}")
        else:
            log.warning(f"   Tier 1 ✗: operationId '{doc_op_id}' NOT in swagger_index")
            log.warning(f"   Available: {list(swagger_index['by_operation_id'].keys())[:15]}")
    
    # TIER 1.5: Fuzzy match test name to operationId (NEW - for DOCX without operationId)
    # Try to find Swagger operation whose operationId matches the test name (case-insensitive, spaces/underscores)
    if doc_name:
        # CRITICAL FIX: Extract ONLY the operation name, not the full test case text
        # "Test Case – updatePetWithForm" → "updatePetWithForm"
        operation_name_only = doc_name
        if 'Test Case' in doc_name:
            # Remove "Test Case –" or "Test Case:" prefix to get just the operation
            operation_name_only = re.sub(r'^Test\s+Case\s*[–:\-]\s*', '', doc_name, flags=re.IGNORECASE)
        
        # Normalize operation name: "updatePetWithForm" -> "updatepetwithform"
        normalized_test_name = re.sub(r'[\s\-_]', '', operation_name_only).lower()
        
        for swagger_op_id, swagger_op in swagger_index["by_operation_id"].items():
            normalized_swagger_id = re.sub(r'[\s\-_]', '', swagger_op_id).lower()
            
            if normalized_swagger_id == normalized_test_name:
                path = swagger_op.get("path") or swagger_op.get("api_path", "")
                method = (swagger_op.get("method") or swagger_op.get("api_method", "")).upper()
                
                # V1 FIX: Validate method matches to prevent wrong-method matches
                if method == doc_method:
                    return swagger_op
    
    # TIER 2: Exact method+path match
    if doc_method and doc_path:
        key = f"{doc_method}:{doc_path}"
        if key in swagger_index["by_method_path"]:
            op = swagger_index["by_method_path"][key]
            log.info(f"   Tier 2 match (method:path): '{key}'")
            return op
    
    # TIER 3: Canonical name matching
    if doc_op_id:
        # Normalize operationId to canonical form
        canonical = re.sub(r'([a-z])([A-Z])', r'\1_\2', doc_op_id).lower()
        canonical = canonical.replace(" ", "_")
        
        if canonical in swagger_index["by_canonical_name"]:
            op = swagger_index["by_canonical_name"][canonical]
            path = op.get("path") or op.get("api_path", "")  # Try both keys
            log.info(f"   Tier 3 match (canonical): '{canonical}' → {doc_method} {path}")
            return op
    
    # TIER 3.5: Smart operation pattern matching (API-AGNOSTIC)
    # Analyzes test name characteristics to guide endpoint selection
    if doc_name or doc_op_id:
        # Determine operation characteristics from test name/operationId
        has_form_hint = any(word in analysis_name for word in ["form", "formdata", "urlencoded"])
        has_param_hint = any(word in analysis_name for word in ["byid", "withid", "bykey", "byname", "get", "fetch"])
        has_update_hint = "update" in analysis_name
        has_create_hint = any(word in analysis_name for word in ["create", "add", "insert", "post"])
        
        log.info(f"  Tier 3.5: Analyzing pattern - form={has_form_hint}, param={has_param_hint}, update={has_update_hint}, resource='{resource_hint}'")
        
        # Rule 1: Form-based operations typically use POST/PUT with a resource ID parameter
        # Examples: updatePetWithForm (POST/PUT /pet/{id}), updateUserWithForm (POST/PUT /user/{id})
        if has_form_hint and doc_method in ["POST", "PUT"]:
            log.info(f"  Tier 3.5: Form-based operation ({doc_method}) detected - preferring parameterized endpoint")
            if doc_method in swagger_index["by_method"]:
                # V1 FIX: If resource hint exists, ONLY match endpoints with that resource - NO FALLBACK
                if resource_hint:
                    for op in swagger_index["by_method"][doc_method]:
                        path = (op.get("path") or op.get("api_path", "")).lower()
                        if "{" in path and resource_hint in path:  # Has parameter AND matches resource
                            log.info(f"   Tier 3.5 match (form-based {doc_method} + param + resource '{resource_hint}'): {doc_method} {path}")
                            return op
                    # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                    log.warning(f"   Tier 3.5: Resource '{resource_hint}' specified but no matching {doc_method} endpoint found - NO FALLBACK")
                    return None
                
                # No resource hint - return first parameterized endpoint
                for op in swagger_index["by_method"][doc_method]:
                    path = (op.get("path") or op.get("api_path", "")).lower()
                    if "{" in path:  # Has parameter
                        log.info(f"   Tier 3.5 match (form-based {doc_method} + param, no resource validation): {doc_method} {path}")
                        return op
        
        # Rule 2: Get/fetch operations with ID hints need parameterized endpoints
        # Examples: getPetById, getUserById, fetchProductById
        if (has_param_hint or "id" in analysis_name) and doc_method == "GET":
            log.info(f"  Tier 3.5: GET with ID hint detected - preferring parameterized endpoint")
            if doc_method in swagger_index["by_method"]:
                # V1 FIX: If resource hint exists, ONLY match endpoints with that resource - NO FALLBACK
                if resource_hint:
                    for op in swagger_index["by_method"][doc_method]:
                        path = (op.get("path") or op.get("api_path", "")).lower()
                        if "{" in path and resource_hint in path:  # Has parameter AND matches resource
                            log.info(f"   Tier 3.5 match (GET by ID + param + resource '{resource_hint}'): GET {path}")
                            return op
                    # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                    log.warning(f"   Tier 3.5: Resource '{resource_hint}' specified but no matching GET endpoint found - NO FALLBACK")
                    return None
                
                # No resource hint - return first parameterized endpoint
                for op in swagger_index["by_method"][doc_method]:
                    path = (op.get("path") or op.get("api_path", "")).lower()
                    if "{" in path:  # Has parameter
                        log.info(f"   Tier 3.5 match (GET by ID + param, no resource validation): GET {path}")
                        return op
        
        # Rule 3: Generic Create/Add operations use non-parameterized endpoints
        # Examples: createPet (POST /pet), addUser (POST /user)
        if has_create_hint and doc_method == "POST" and not has_form_hint:
            log.info(f"  Tier 3.5: Create/Add operation detected - preferring non-parameterized endpoint")
            if doc_method in swagger_index["by_method"]:
                # V1 FIX: If resource hint exists, ONLY match endpoints with that resource - NO FALLBACK
                if resource_hint:
                    for op in swagger_index["by_method"][doc_method]:
                        path = (op.get("path") or op.get("api_path", "")).lower()
                        if "{" not in path and resource_hint in path:  # No parameter AND matches resource
                            log.info(f"   Tier 3.5 match (create POST no-param + resource '{resource_hint}'): POST {path}")
                            return op
                    # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                    log.warning(f"   Tier 3.5: Resource '{resource_hint}' specified but no matching POST create endpoint found - NO FALLBACK")
                    return None
                
                # No resource hint - return first non-parameterized endpoint
                for op in swagger_index["by_method"][doc_method]:
                    path = (op.get("path") or op.get("api_path", "")).lower()
                    if "{" not in path:  # No parameter
                        log.info(f"   Tier 3.5 match (create POST no-param, no resource validation): POST {path}")
                        return op
        
        # NOTE: Generic Update operations (Rule 4) removed - TIER 4 handles smart PUT endpoint selection
        # This allows TIER 4 to intelligently choose between parameterized and non-parameterized endpoints
        # based on REST API conventions (prefer {id} for updates)
    
    # TIER 4: Preferred endpoint path match (API-AGNOSTIC)
    # Uses heuristics to prefer the right endpoint type
    if doc_method and doc_method in swagger_index["by_method"]:
        candidates = swagger_index["by_method"][doc_method]
        
        # For PUT/POST: Need to be smarter about which endpoint to use
        # Don't just default to non-parameterized - analyze the operation
        if doc_method in ["POST", "PUT"]:
            has_parameterized = any("{" in (op.get("path") or op.get("api_path", "")).lower() for op in candidates)
            has_non_parameterized = any("{" not in (op.get("path") or op.get("api_path", "")).lower() for op in candidates)
            
            # CRITICAL FIX: If both parameterized and non-parameterized endpoints exist,
            # prefer parameterized for PUT/POST since most updates need a resource ID
            # (e.g., PUT /pet/{id} vs PUT /pet)
            if doc_method == "PUT" and has_parameterized and has_non_parameterized:
                log.info(f"  Tier 4 PUT: Both parameterized and non-parameterized endpoints exist - preferring parameterized")
                
                # V1 FIX: Use global resource_hint (already extracted at top of function)
                if resource_hint:
                    # Pass 1: Try to match with resource type
                    for op in candidates:
                        path = (op.get("path") or op.get("api_path", "")).lower()
                        if "{" in path and resource_hint in path:
                            log.info(f"   Tier 4 match (PUT + param + resource '{resource_hint}'): {doc_method} {path}")
                            return op
                    # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                    log.warning(f"   Tier 4: Resource '{resource_hint}' specified but no matching PUT endpoint found - NO FALLBACK")
                    return None
                
                # Pass 2: No resource hint - return first parameterized endpoint
                for op in candidates:
                    path = (op.get("path") or op.get("api_path", "")).lower()
                    if "{" in path:
                        log.info(f"   Tier 4 match (PUT + param, no resource validation): {doc_method} {path}")
                        return op
            
            # First, try parameterized endpoints if the test suggests it
            # (This handles form-based updates, partial updates, etc.)
            # V1 FIX: Use global resource_hint (already extracted at top of function)
            for op in candidates:
                path = (op.get("path") or op.get("api_path", "")).lower()
                if "{" in path:  # Has parameter
                    op_name = op.get("operationId", "").lower()
                    # Prefer parameterized if operation has form/update hints AND matches resource
                    if any(hint in op_name for hint in ["form", "update", "patch", "partial"]):
                        if resource_hint and resource_hint in path:
                            log.info(f"   Tier 4 match (POST/PUT + form/update + resource '{resource_hint}'): {doc_method} {path}")
                            return op
                        elif not resource_hint:
                            # No resource hint in test name, accept any form/update operation
                            log.info(f"   Tier 4 match (POST/PUT with form/update hints): {doc_method} {path}")
                            return op
            
            # V1 FIX: If resource hint exists, ONLY match endpoints with that resource
            if resource_hint:
                for op in candidates:
                    path = (op.get("path") or op.get("api_path", "")).lower()
                    if "{" not in path and resource_hint in path:  # No parameter AND matches resource
                        log.info(f"   Tier 4 match (POST/PUT non-param + resource '{resource_hint}'): {doc_method} {path}")
                        return op
                # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                log.warning(f"   Tier 4: Resource '{resource_hint}' specified but no matching POST/PUT endpoint found - NO FALLBACK")
                return None
            
            # No resource hint - try non-parameterized
            for op in candidates:
                path = (op.get("path") or op.get("api_path", "")).lower()
                if "{" not in path:  # No path parameters
                    log.info(f"   Tier 4 match (POST/PUT non-param endpoint, no resource validation): {doc_method} {path}")
                    return op
            
            # If only parameterized endpoints exist, use first one
            if candidates:
                op = candidates[0]
                path = op.get("path") or op.get("api_path", "")
                log.warning(f"   Tier 4 fallback (POST/PUT, no resource hint): {doc_method} {path}")
                return op
        
        elif doc_method == "GET":
            # For GET: prefer endpoints WITH {id} if test name suggests it needs one
            # E.g., "getPetById" should match "/pet/{petId}" not "/pet/findByStatus"
            test_name_lower = doc_name.lower() if doc_name else ""
            
            # Check if test name mentions "id", "by id", "byid" etc
            has_id_hint = any(hint in test_name_lower for hint in ["byid", "by id", "id", "getbyid"])
            
            if has_id_hint:
                log.info(f"  Tier 4 GET: Test name '{doc_name}' suggests looking for {{id}} endpoints")
                
                # V1 FIX: Use global resource_hint (already extracted at top of function)
                # Pass 1: Try to match both param and resource type
                if resource_hint:
                    for op in candidates:
                        path = op.get("path") or op.get("api_path", "")
                        if "{" in path and resource_hint in path.lower():
                            log.info(f"   Tier 4 match (GET + id + resource '{resource_hint}'): {doc_method} {path}")
                            return op
                    # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                    log.warning(f"   Tier 4: Resource '{resource_hint}' specified but no matching GET endpoint found - NO FALLBACK")
                    return None
                
                # Pass 2: No resource hint - match just param endpoints
                for op in candidates:
                    path = op.get("path") or op.get("api_path", "")
                    if "{" in path:
                        log.info(f"   Tier 4 match (GET + id, no resource validation): {doc_method} {path}")
                        return op
            else:
                # No ID hint - prefer simple endpoints without parameters
                log.info(f"  Tier 4 GET: Test name '{doc_name}' doesn't need {{id}} - looking for simple endpoints")
                
                # V1 FIX: If resource hint exists, ONLY match endpoints with that resource
                if resource_hint:
                    for op in candidates:
                        path = (op.get("path") or op.get("api_path", "")).lower()
                        if "{" not in path and resource_hint in path:
                            log.info(f"   Tier 4 match (GET no-param + resource '{resource_hint}'): {doc_method} {path}")
                            return op
                    # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                    log.warning(f"   Tier 4: Resource '{resource_hint}' specified but no matching GET endpoint found - NO FALLBACK")
                    return None
                
                # No resource hint - prefer simple endpoints
                for op in candidates:
                    path = (op.get("path") or op.get("api_path", "")).lower()
                    if "{" not in path:
                        log.info(f"   Tier 4 match (GET no-param endpoint, no resource validation): {doc_method} {path}")
                        return op
                # If no simple endpoint found, use first one
                if candidates:
                    op = candidates[0]
                    path = op.get("path") or op.get("api_path", "")
                    log.warning(f"   Tier 4 fallback (first GET, no resource hint): {doc_method} {path}")
                    return op
        
        elif doc_method == "DELETE":
            # For DELETE: prefer endpoints WITH {id} (most deletes need a resource ID)
            log.info(f"  Tier 4 DELETE: Preferring endpoints with {{id}}")
            
            # V1 FIX: Use global resource_hint (already extracted at top of function)
            # Pass 1: Try to match both param and resource type
            if resource_hint:
                for op in candidates:
                    path = op.get("path") or op.get("api_path", "")
                    if "{" in path and resource_hint in path.lower():
                        log.info(f"   Tier 4 match (DELETE + param + resource '{resource_hint}'): {doc_method} {path}")
                        return op
                # V1 CRITICAL: If resource hint exists but no match, return None (no fallback to wrong resource)
                log.warning(f"   Tier 4: Resource '{resource_hint}' specified but no matching DELETE endpoint found - NO FALLBACK")
                return None
            
            # Pass 2: No resource hint - try parameterized endpoints
            for op in candidates:
                path = op.get("path") or op.get("api_path", "")
                if "{" in path:
                    log.info(f"   Tier 4 match (DELETE + param, no resource validation): {doc_method} {path}")
                    return op
            
            # Fallback to first
            if candidates:
                op = candidates[0]
                path = op.get("path") or op.get("api_path", "")
                log.warning(f"   Tier 4 fallback (first DELETE, no resource hint): {doc_method} {path}")
                return op
        
        # Generic fallback
        if candidates:
            op = candidates[0]
            path = op.get("path") or op.get("api_path", "")
            log.info(f"   Tier 4 fallback (generic): {doc_method} {path}")
            return op
    
    # TIER 5: Absolute fallback
    if doc_method and doc_method in swagger_index["by_method"]:
        candidates = swagger_index["by_method"][doc_method]
        if candidates:
            op = candidates[0]
            path = op.get("path") or op.get("api_path", "")  # Try both keys
            log.info(f"   Tier 5 match (last resort): {doc_method} → {path}")
            return op
    
    return None


def _build_planning_prompt(
    swagger_ops: List[Dict[str, Any]],
    document_tests: List[Dict[str, Any]],
) -> str:
    """Build LLM prompt for test planning."""
    swagger_json = json.dumps(swagger_ops[:5], indent=2)  # First 5 for context
    doc_json = json.dumps(document_tests[:5], indent=2)
    
    return f"""You are an expert API test strategist.

Given the Swagger API specification and document-based test cases, create a comprehensive test plan.

SWAGGER OPERATIONS (sample):
{swagger_json}

DOCUMENT TEST CASES (sample):
{doc_json}

YOUR TASK:
1. Identify which Swagger operations MUST be tested (critical CRUD operations)
2. Map document test cases to corresponding API operations
3. Define test execution order based on dependencies:
   - Create operations before Read/Update/Delete
   - Setup data before assertions on it
4. Group related tests (e.g., all Pet operations together)
5. Identify test data dependencies

RESPOND WITH ONLY A JSON OBJECT (no markdown):
{{
  "test_groups": [
    {{
      "group_name": "Pet CRUD Operations",
      "tests": [
        {{
          "id": "test_1",
          "name": "Create Pet",
          "method": "POST",
          "path": "/pet",
          "priority": "critical",
          "depends_on": []
        }}
      ]
    }}
  ],
  "execution_order": ["test_1", "test_2", "test_3"],
  "notes": "Execution strategy notes"
}}
"""


# async def _plan_with_llm(
#     swagger_ops: List[Dict[str, Any]],
#     document_tests: List[Dict[str, Any]],
# ) -> Dict[str, Any]:
#     """Use LLM to create intelligent test plan."""
#     try:
#         llm = _get_llm()
#         prompt = _build_planning_prompt(swagger_ops, document_tests)
        
#         response = await llm.ainvoke([HumanMessage(content=prompt)])
#         response_text = response.content.strip()
        
#         # Extract JSON from response
#         json_match = re.search(r'\{.*\}', response_text, re.DOTALL)
#         if json_match:
#             plan = json.loads(json_match.group())
#             log.info(f"LLM Planning Response:\n{json.dumps(plan, indent=2)}")
#             return plan
        
#         return {"test_groups": [], "execution_order": []}
    
#     except Exception as e:
#         log.error(f"Error in LLM planning: {e}")
#         return {"test_groups": [], "execution_order": []}


def _merge_test_cases(
    swagger_test_cases: List[Dict[str, Any]],
    document_test_cases: List[Dict[str, Any]],
) -> tuple[List[Dict[str, Any]], Dict[str, List[str]]]:
    """
    DOCUMENT-FIRST: Use document tests, fill missing paths from Swagger.
    NO Swagger tests are added - only document tests.
    
    PHASE 1 IMPROVEMENT: Use exact Swagger operation index for precise matching.
    """
    merged_tests = []
    dependencies = {}
    test_id_counter = 0
    
    log.info(f"\n{'='*80}")
    log.info("PHASE 1: MERGE TEST CASES (Document-First with Exact Matching)")
    log.info(f"{'='*80}")
    
    # CRITICAL: Check inputs
    log.info(f"Swagger test cases available: {len(swagger_test_cases)}")
    if not swagger_test_cases:
        log.error(" CRITICAL BUG: No Swagger test cases provided! Merge will fail for all tests!")
    
    log.info(f"Document tests to merge: {len(document_test_cases)}")
    for i, t in enumerate(document_test_cases, 1):
        log.info(f"  {i}. {t.get('name')} | Method: {t.get('api_method')} | operation_id: {t.get('operation_id')} | Path: {t.get('api_path')}")
    
    # BUILD SWAGGER INDEX (Phase 1 Fix)
    log.info(f"\nBuilding Swagger operation index for exact matching...")
    log.info(f"Total Swagger operations available: {len(swagger_test_cases)}")
    swagger_index = _build_swagger_operation_index(swagger_test_cases)
    
    # Log what methods are available
    methods_available = list(swagger_index["by_method"].keys())
    log.info(f"HTTP Methods found in Swagger: {methods_available}")
    
    if not swagger_index["by_method"]:
        log.error(f"️  CRITICAL: Swagger index is EMPTY! No operations found!")
        log.error(f"    This means swagger_test_cases is empty or has no methods")
    else:
        for method, ops in swagger_index["by_method"].items():
            log.info(f"  {method}: {len(ops)} operations")
            for op in ops:
                path = op.get("path") or op.get("api_path", "UNKNOWN")
                op_id = op.get("operationId", "NO_ID")
                log.info(f"      - {path} | operationId: {op_id}")
    
    # V1 FIX: Track test names to allow multiple tests per endpoint
    # Only skip if EXACT SAME test name for same endpoint (true duplicate from document)
    seen_test_names = set()
    
    # Process ONLY document tests
    for doc_test in document_test_cases:
        api_method = doc_test.get("api_method", "").upper()
        api_path = doc_test.get("api_path")
        doc_name = doc_test.get("name", "")
        
        log.info(f"\n{'█'*80}")
        log.info(f"[JMeter] Processing document test: {doc_name}")
        log.info(f"  - Extracted method: '{api_method}'")
        log.info(f"  - Extracted path: '{api_path}'")
        log.info(f"{'█'*80}")
        
        # Method is required
        if not api_method:
            log.error(f" [JMeter] SKIP: {doc_name} (NO METHOD EXTRACTED - something is wrong with DOCX extraction!)")
            continue
        
        # V1 FIX: Only skip if exact same test name already processed (true duplicate)
        if doc_name in seen_test_names:
            log.warning(f"[JMeter] SKIP: {doc_name} (EXACT DUPLICATE test name already processed)")
            continue
        seen_test_names.add(doc_name)
        
        log.info(f"\n[JMeter] Processing: {doc_name}")
        log.info(f"  Document method: {api_method}, path: {api_path}")
        
        # Track which swagger operation we matched to
        matched_swagger_operation = None
        
        # Path is optional - try to fill from Swagger
        if not api_path:
            log.info(f"  Path missing, searching Swagger index...")
            
            # Use EXACT MATCHING (Phase 1 Fix)
            matched_op = _find_swagger_operation_exact_match(doc_test, swagger_index)
            
            if matched_op:
                api_path = matched_op.get("path") or matched_op.get("api_path", "")  # Try both keys
                matched_swagger_operation = matched_op
                log.info(f"   ✓ Matched to: {api_method} {api_path}")
            else:
                log.warning(f"   ⚠ No exact match found in Swagger index")
                
                # V1 ENHANCED FALLBACK: Smart fallback with resource hints and fuzzy operationId matching
                log.info(f"  [JMeter] ENHANCED FALLBACK for {doc_name}...")
                
                # Extract operation_id and name for fuzzy matching
                doc_op_id = doc_test.get("operation_id", "").lower()
                doc_name_lower = doc_name.lower()
                
                # Extract resource hint from test name (same logic as in _find_swagger_operation_exact_match)
                analysis_name = re.sub(r'[\s\-_]', '', doc_name_lower)
                resource_hints = ["pet", "user", "product", "order", "store", "inventory", "customer", "account", "item", "cart"]
                resource_hint = None
                for hint in resource_hints:
                    if hint in analysis_name:
                        resource_hint = hint
                        break
                
                # Extract operation name from test name (remove "Test Case –" prefix)
                operation_name_from_test = doc_name
                if 'Test Case' in doc_name:
                    operation_name_from_test = re.sub(r'^Test\s+Case\s*[–:\-]\s*', '', doc_name, flags=re.IGNORECASE)
                normalized_test_op = re.sub(r'[\s\-_]', '', operation_name_from_test).lower()
                
                if api_method in swagger_index["by_method"]:
                    ops_for_method = swagger_index["by_method"][api_method]
                    
                    # FALLBACK PASS 1: Fuzzy operationId match with resource validation
                    for op in ops_for_method:
                        swagger_op_id = op.get("operationId", "")
                        swagger_path = (op.get("path") or op.get("api_path", "")).lower()
                        normalized_swagger_op = re.sub(r'[\s\-_]', '', swagger_op_id).lower()
                        
                        # Check if operationIds are similar (even if not exact)
                        # E.g., "uploadFile" should fuzzy match "uploadImage"
                        if normalized_swagger_op and normalized_test_op:
                            # Calculate similarity - if first 6+ chars match, consider it a fuzzy match
                            min_len = min(len(normalized_swagger_op), len(normalized_test_op))
                            if min_len >= 4:  # At least 4 chars to compare
                                # Check if they start with same prefix (at least 60% match)
                                match_length = 0
                                for i in range(min_len):
                                    if normalized_swagger_op[i] == normalized_test_op[i]:
                                        match_length += 1
                                    else:
                                        break
                                
                                match_ratio = match_length / min_len
                                if match_ratio >= 0.6:  # 60% prefix match
                                    # Found fuzzy match - validate resource if hint exists
                                    if resource_hint:
                                        if resource_hint in swagger_path:
                                            api_path = op.get("path") or op.get("api_path", "")
                                            matched_swagger_operation = op
                                            log.info(f"    [JMeter] Pass 1 ✓: Fuzzy '{normalized_test_op}' ~≈~ '{normalized_swagger_op}' + resource '{resource_hint}'")
                                            break
                                    else:
                                        # No resource hint - accept fuzzy match
                                        api_path = op.get("path") or op.get("api_path", "")
                                        matched_swagger_operation = op
                                        log.info(f"    [JMeter] Pass 1 ✓: Fuzzy '{normalized_test_op}' ~≈~ '{normalized_swagger_op}'")
                                        break
                    
                    # FALLBACK PASS 2: Exact operationId substring match with resource validation
                    if not matched_swagger_operation:
                        for op in ops_for_method:
                            swagger_op_id = op.get("operationId", "").lower()
                            swagger_path = (op.get("path") or op.get("api_path", "")).lower()
                            
                            # Check if test name contains swagger operationId or vice versa
                            if (swagger_op_id and normalized_test_op and 
                                (swagger_op_id in normalized_test_op or normalized_test_op in swagger_op_id)):
                                # Found substring match - validate resource if hint exists
                                if resource_hint:
                                    if resource_hint in swagger_path:
                                        api_path = op.get("path") or op.get("api_path", "")
                                        matched_swagger_operation = op
                                        log.info(f"    [JMeter] Pass 2 ✓: Substring + resource '{resource_hint}'")
                                        break
                                else:
                                    # No resource hint - accept substring match
                                    api_path = op.get("path") or op.get("api_path", "")
                                    matched_swagger_operation = op
                                    log.info(f"    [JMeter] Pass 2 ✓: Substring match")
                                    break
                    
                    # FALLBACK PASS 3: Resource-validated endpoint (if resource hint exists)
                    if not matched_swagger_operation and resource_hint:
                        for op in ops_for_method:
                            swagger_path = (op.get("path") or op.get("api_path", "")).lower()
                            if resource_hint in swagger_path:
                                api_path = op.get("path") or op.get("api_path", "")
                                matched_swagger_operation = op
                                log.info(f"    [JMeter] Pass 3 ✓: Resource '{resource_hint}' match")
                                break
                    
                    # FALLBACK PASS 4: Last resort - first endpoint (NO RESOURCE VALIDATION)
                    if not matched_swagger_operation and ops_for_method:
                        first_op_for_method = ops_for_method[0]
                        api_path = first_op_for_method.get("path") or first_op_for_method.get("api_path", "")
                        matched_swagger_operation = first_op_for_method
                        log.warning(f"    [JMeter] Pass 4 ⚠: Last resort - first {api_method} endpoint (may be incorrect!)")
                else:
                    log.error(f"    [JMeter] ERROR: {api_method} NOT in swagger_index!")
        
        # Path is now required (must come from Swagger if not in document)
        if not api_path:
            log.error(f" [JMeter] SKIP: {doc_name} ({api_method} - NO PATH FOUND in Swagger)")
            log.error(f"     This means Swagger index lookup failed for {api_method}")
            continue
        
        # V1 FIX: REMOVED aggressive duplicate detection
        # Allow multiple tests for the same endpoint (different test scenarios)
        # Only true duplicates (same test name) are filtered above
        log.info(f"[JMeter] Proceeding with {doc_name} for {api_method} {api_path}")
        
        test_id = f"test_{test_id_counter}"
        test_id_counter += 1
        
        # Use matched swagger operation directly (already found above)
        swagger_operation = matched_swagger_operation
        
        # CRITICAL LOGGING: Show which Swagger operation was matched
        if swagger_operation:
            swagger_responses = swagger_operation.get("responses", {})
            log.info(f"\n   MATCHED SWAGGER OPERATION:")
            log.info(f"     Swagger method: {swagger_operation.get('method', 'UNKNOWN')}")
            log.info(f"     Swagger path: {swagger_operation.get('path', swagger_operation.get('api_path', 'UNKNOWN'))}")
            log.info(f"     Swagger operationId: {swagger_operation.get('operationId', 'UNKNOWN')}")
            log.info(f"     Swagger responses: {list(swagger_responses.keys())}")
        else:
            log.warning(f"  ️  NO SWAGGER OPERATION MATCHED FOR {api_method} {api_path}")
        
        # CRITICAL FIX: Extract response schema information BEFORE extracting assertions
        response_schema = _extract_response_schema_info(swagger_operation)
        
        # Extract assertions WITH actual Swagger response codes AND schema awareness
        assertions = _extract_assertions_from_document(
            doc_test.get("name", ""),
            api_method,
            doc_test.get("steps", []),
            doc_test.get("expected_results", []),
            swagger_operation=swagger_operation,  # For response codes
            response_schema=response_schema  # ← NEW: For schema-aware field assertions
        )
        
        # Extract contentTypes from matched swagger operation
        content_types = ["application/json"]  # Default
        operation_id = None  # For LLM enhancer to match schemas
        if swagger_operation:
            content_types = swagger_operation.get("contentTypes", ["application/json"])
            operation_id = swagger_operation.get("operationId")  # Extract operationId for LLM enhancer
        
        merged_test = {
            "id": test_id,
            "name": doc_test.get("name", ""),
            "description": doc_test.get("description", ""),
            "api_method": api_method,
            "api_path": api_path,
            "operation_id": operation_id,  # ADD: For LLM enhancer to match request body schemas
            "request_body": doc_test.get("request_body"),
            "expected_status": 200,
            "assertions": assertions,  # Now schema-aware!
            "steps": doc_test.get("steps", []),
            "expected_results": doc_test.get("expected_results", []),
            "source": "document",
            "response_schema": response_schema,  # ← Schema info for generator
            "contentTypes": content_types,  # NEW: Content types from swagger operation
        }
        
        merged_tests.append(merged_test)
        dependencies[test_id] = []
        
        # CRITICAL VALIDATION: Log endpoint matching and assertion details
        log.info(f"\n{''*40} ENDPOINT MATCHING VALIDATION {''*40}")
        log.info(f"Document test: {doc_test.get('name')}")
        log.info(f"  Final endpoint: {api_method} {api_path}")
        if swagger_operation:
            swagger_op_id = swagger_operation.get('operationId', 'UNKNOWN')
            swagger_method = (swagger_operation.get('method') or swagger_operation.get('api_method', 'UNKNOWN')).upper()
            swagger_path = swagger_operation.get('path') or swagger_operation.get('api_path', 'UNKNOWN')
            log.info(f"  Matched Swagger: {swagger_op_id} ({swagger_method} {swagger_path})")
            
            # VERIFY: Document and Swagger methods match
            if api_method != swagger_method:
                log.warning(f"  ️  METHOD MISMATCH: Document={api_method} vs Swagger={swagger_method}")
        else:
            log.warning(f"   NO SWAGGER ENDPOINT MATCHED!")
        
        log.info(f"\nAssertion Generation:")
        log.info(f"  Response schema has_body: {response_schema.get('has_response_body')}")
        for i, assertion in enumerate(assertions):
            if assertion.get('type') == 'status_code':
                log.info(f"   Status code assertion: {assertion.get('expected_codes')}")
            elif assertion.get('type') == 'field_match':
                log.info(f"   Field assertion: {assertion.get('field')}")
            else:
                log.info(f"   {assertion.get('type')}: {assertion.get('description')}")
        
        if response_schema.get('has_response_body'):
            log.info(f"  → Will assert body properties: {response_schema.get('response_properties', [])}")
        else:
            log.info(f"  → Will only assert status code (no response body)")
        
        log.info(f"{''*40}\n")
        
        # DETAILED LOGGING FOR DEBUGGING
        log.info(f"\n   SUCCESS: {test_id} - {doc_test.get('name', '')}")
        log.info(f"     Endpoint: {api_method} {api_path}")
        log.info(f"     Request body: {doc_test.get('request_body')}")
        log.info(f"     Expected results from DOCX: {doc_test.get('expected_results', [])}")
        
        # CRITICAL: Log what Swagger operation was matched
        if swagger_operation:
            log.info(f"      Matched Swagger Operation: {swagger_operation.get('method', '?')} {swagger_operation.get('path', swagger_operation.get('api_path', '?'))}")
            log.info(f"        Swagger response codes: {list(swagger_operation.get('responses', {}).keys())}")
            log.info(f"        Response schema: {response_schema['notes']}")
            log.info(f"        Has response body: {response_schema['has_response_body']}")
            if response_schema['response_properties']:
                log.info(f"        Response properties: {response_schema['response_properties']}")
        else:
            log.warning(f"      NO SWAGGER OPERATION MATCHED - assertions will use defaults!")
        
        # Log assertions in detail
        for i, assertion in enumerate(assertions):
            if assertion.get('type') == 'status_code':
                log.info(f"     ️  ASSERTION {i}: Status code → Expected: {assertion.get('expected_codes')}")
                log.info(f"         ^^^ THIS IS WHAT WILL BE USED IN TEST ^^^")
            else:
                log.info(f"     Assertion {i}: {assertion.get('type')} → {assertion.get('description', '')}")
    
    log.info(f"\n{'='*80}")
    log.info(f"MERGE COMPLETE: {len(merged_tests)} tests (document-only, paths filled from Swagger)")
    log.info(f"{'='*80}")
    
    # Log summary of all merged tests
    log.info("\nMERGED TEST SUMMARY:")
    for test in merged_tests:
        status_codes = [a.get('expected_codes') for a in test.get('assertions', []) if a.get('type') == 'status_code']
        log.info(f"  • {test['id']:10} | {test['api_method']:6} {test['api_path']:20} | Expected: {status_codes}")
    log.info(f"{'='*80}\n")
    
    return merged_tests, dependencies


def _get_preferred_endpoints(method: str, doc_name: str) -> List[str]:
    """
     DEPRECATED: This was Petstore-specific.
    
    Should not be used anymore. Instead, derive paths from Swagger spec dynamically.
    Kept for backward compatibility but returns empty list.
    """
    log.warning("_get_preferred_endpoints() is deprecated. Use Swagger spec paths instead.")
    return []


def _find_matching_swagger_test(
    doc_test: Dict[str, Any],
    swagger_tests: List[Dict[str, Any]]
) -> Optional[Dict[str, Any]]:
    """Find swagger test that matches document test by method+path or operation ID."""
    doc_method = doc_test.get("api_method", "").upper()
    doc_path = doc_test.get("api_path", "")
    doc_op_id = doc_test.get("operation_id", "").lower()
    
    # Try matching by method + path (if both available)
    if doc_method and doc_path:
        for swagger_test in swagger_tests:
            if (swagger_test.get("api_method", "").upper() == doc_method and
                swagger_test.get("api_path") == doc_path):
                return swagger_test
    
    # Try matching by operation ID
    if doc_op_id:
        for swagger_test in swagger_tests:
            if swagger_test.get("operationId", "").lower() == doc_op_id:
                return swagger_test
    
    return None


def _extract_assertions(test_case: Dict[str, Any]) -> List[str]:
    """Extract assertion requirements from test case."""
    assertions = []
    
    # Status code assertion
    expected_status = test_case.get("expected_status", 200)
    assertions.append(f"response.status() == {expected_status}")
    
    # Expected result assertions
    if test_case.get("expected_result"):
        assertions.append(f"verify: {test_case['expected_result']}")
    
    # Response structure assertions
    if test_case.get("responses"):
        assertions.append("response_body_structure_valid")
    
    return assertions


def _auto_detect_dependencies(merged_tests: List[Dict[str, Any]]) -> Dict[str, List[str]]:
    """
    Automatically detect dependencies based on HTTP methods and path parameters.
    
    Rules:
    1. POST requests (create) should run before PUT/PATCH/DELETE (modify/delete)
    2. Requests with path params (e.g., /pet/{petId}) depend on POST requests that create them
    3. DELETE requests should run last
    
    Returns:
        Dict mapping test_id to list of dependency test_ids
    """
    dependencies = {}
    
    # Categorize tests by resource and method
    resource_creators = {}  # {resource_name: [test_ids]}
    resource_users = {}     # {resource_name: [test_ids]}
    
    for test in merged_tests:
        test_id = test.get("id")
        method = test.get("api_method", "GET").upper()
        path = test.get("api_path", "")
        
        # Extract resource name from path (e.g., /pet/{petId} → pet)
        path_parts = [p for p in path.split("/") if p and not p.startswith("{")]
        resource = path_parts[0] if path_parts else "unknown"
        
        # Initialize dependencies
        dependencies[test_id] = []
        
        # Categorize: POST creates resources, others use them
        if method == "POST" and "{" not in path:
            # This is a CREATE operation (no path params)
            if resource not in resource_creators:
                resource_creators[resource] = []
            resource_creators[resource].append(test_id)
        elif method in ["PUT", "PATCH", "DELETE", "GET"] and "{" in path:
            # This operation needs an existing resource (has path params)
            if resource not in resource_users:
                resource_users[resource] = []
            resource_users[resource].append(test_id)
    
    # Create dependencies: users depend on creators
    for resource, user_ids in resource_users.items():
        creator_ids = resource_creators.get(resource, [])
        if creator_ids:
            # All users of this resource depend on at least one creator
            for user_id in user_ids:
                dependencies[user_id] = creator_ids[:1]  # Depend on first creator
    
    # Log detected dependencies
    if any(deps for deps in dependencies.values()):
        log.info("\n🔗 Auto-Detected Dependencies:")
        for test_id, deps in dependencies.items():
            if deps:
                test = next((t for t in merged_tests if t["id"] == test_id), None)
                if test:
                    log.info(f"  {test_id} ({test['api_method']} {test['api_path']}) ← depends on {deps}")
    
    return dependencies


def _create_execution_order(
    merged_tests: List[Dict[str, Any]],
    dependencies: Dict[str, List[str]]
) -> List[str]:
    """
    Create optimal test execution order respecting dependencies.
    Uses topological sort.
    """
    from collections import deque, defaultdict
    
    # Build graph
    in_degree = defaultdict(int)
    graph = defaultdict(list)
    
    test_ids = [t["id"] for t in merged_tests]
    
    for test_id in test_ids:
        if test_id not in in_degree:
            in_degree[test_id] = 0
    
    for test_id, deps in dependencies.items():
        for dep in deps:
            graph[dep].append(test_id)
            in_degree[test_id] += 1
    
    # Topological sort
    queue = deque([t_id for t_id in test_ids if in_degree[t_id] == 0])
    execution_order = []
    
    while queue:
        current = queue.popleft()
        execution_order.append(current)
        
        for neighbor in graph[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)
    
    # Fallback if cycle exists
    if len(execution_order) != len(test_ids):
        log.warning("Circular dependency detected, returning as-is")
        execution_order = test_ids
    
    return execution_order


async def process_planner(
    swagger_operations: List[Dict[str, Any]],
    docx_path: str,
) -> Dict[str, Any]:
    """
    Main planner node processor - DOCUMENT-ONLY MODE.
    
    STRICT RULE: Only generate tests from document. NO hallucination.
    Inputs: Swagger operations (for path filling only), document path
    Outputs: EXACTLY the tests from document (no additions)
    """
    import time
    
    log.info("\n" + "=" * 80)
    log.info("#### PLANNER PROCESSING STARTED (extract & plan tests) ####")
    log.info("=" * 80)
    log.info("Planner Node: Starting (DOCUMENT-ONLY MODE)")
    
    total_start = time.time()
    
    try:
        # Extract from document - this is REQUIRED
        log.info("Step 1: Extracting test cases from DOCX...")
        step1_start = time.time()
        document_tests = _extract_test_cases_from_docx(docx_path)
        step1_time = time.time() - step1_start
        log.info(f"  Step 1 took {step1_time:.2f}s")
        
        if not document_tests:
            log.error("NO TESTS FOUND IN DOCUMENT - cannot proceed")
            return {
                "status": "failed",
                "error": "Document extraction returned 0 tests",
                "test_plan": {"test_name": "", "total_tests": 0, "tests": [], "dependencies": {}},
                "test_execution_order": [],
            }
        
        log.info(f" Found {len(document_tests)} tests in document:")
        for i, t in enumerate(document_tests, 1):
            log.info(f"  {i}. Name: {t.get('name')}")
            log.info(f"     - operation_id: {t.get('operation_id')}")
            log.info(f"     - api_method: {t.get('api_method')}")
            log.info(f"     - api_path: {t.get('api_path')}")
        
        # Convert swagger to test cases - ONLY for path filling
        log.info("Step 2: Loading Swagger operations (for path filling only)...")
        log.info(f"  Raw swagger_operations received: {len(swagger_operations)} items")
        if not swagger_operations:
            log.error(" CRITICAL: swagger_operations is EMPTY! No Swagger spec provided!")
        else:
            log.info(f"  First swagger op: {swagger_operations[0].get('operationId')} {swagger_operations[0].get('method')} {swagger_operations[0].get('path')}")
        
        step2_start = time.time()
        swagger_tests = _parse_swagger_ops_to_test_cases(swagger_operations)
        step2_time = time.time() - step2_start
        log.info(f"   Converted to {len(swagger_tests)} swagger test cases")
        log.info(f"  Step 2 took {step2_time:.2f}s")
        
        # Merge: Fill paths from Swagger but keep EXACTLY document tests
        log.info("Step 3: Filling missing paths from Swagger...")
        step3_start = time.time()
        merged_tests, manual_dependencies = _merge_test_cases(swagger_tests, document_tests)
        
        # Auto-detect additional dependencies based on HTTP methods and path params
        log.info("\n🔍 Auto-detecting dependencies from API structure...")
        auto_dependencies = _auto_detect_dependencies(merged_tests)
        
        # Merge manual and auto-detected dependencies
        dependencies = {}
        all_test_ids = set(manual_dependencies.keys()) | set(auto_dependencies.keys())
        for test_id in all_test_ids:
            manual_deps = manual_dependencies.get(test_id, [])
            auto_deps = auto_dependencies.get(test_id, [])
            # Combine and deduplicate
            dependencies[test_id] = list(set(manual_deps + auto_deps))
        
        log.info(f"  Manual dependencies: {sum(1 for d in manual_dependencies.values() if d)} tests")
        log.info(f"  Auto-detected dependencies: {sum(1 for d in auto_dependencies.values() if d)} tests")
        log.info(f"  Total dependencies: {sum(1 for d in dependencies.values() if d)} tests have dependencies")
        
        step3_time = time.time() - step3_start
        log.info(f"  Step 3 took {step3_time:.2f}s")
        
        # STRICT CHECK: merged count must NOT exceed document count
        # (but can be less if document has duplicate endpoints)
        if len(merged_tests) > len(document_tests):
            log.error(f"Merge failed: document has {len(document_tests)} but merged has {len(merged_tests)}")
            return {
                "status": "failed",
                "error": f"Merge added extra tests: {len(document_tests)} doc → {len(merged_tests)} merged",
                "test_plan": {"test_name": "", "total_tests": 0, "tests": [], "dependencies": {}},
                "test_execution_order": [],
            }
        
        if len(merged_tests) < len(document_tests):
            log.warning(f"️  Some document tests were skipped (likely duplicates)")
            log.warning(f"   Document tests: {len(document_tests)}, Merged: {len(merged_tests)}")
            log.warning(f"   This is OK if multiple document tests map to the same API endpoint")
        
        if len(merged_tests) == 0:
            log.error(f"Merge failed: NO tests merged from {len(document_tests)} document tests")
            return {
                "status": "failed",
                "error": f"No tests merged: {len(document_tests)} doc → 0 merged",
                "test_plan": {"test_name": "", "total_tests": 0, "tests": [], "dependencies": {}},
                "test_execution_order": [],
            }
        
        log.info(f" Merged {len(merged_tests)} tests (document-only, no additions)")
        
        # Create execution order
        log.info("Step 4: Determining execution order...")
        step4_start = time.time()
        execution_order = _create_execution_order(merged_tests, dependencies)
        step4_time = time.time() - step4_start
        log.info(f"  Execution order: {' -> '.join(execution_order)}")
        log.info(f"  Step 4 took {step4_time:.2f}s")
        
        total_time = time.time() - total_start
        log.info("\nTIMING BREAKDOWN:")
        log.info(f"  Step 1 (DOCX extraction): {step1_time:.2f}s")
        log.info(f"  Step 2 (Swagger parse): {step2_time:.2f}s")
        log.info(f"  Step 3 (Merge): {step3_time:.2f}s")
        log.info(f"  Step 4 (Execution order): {step4_time:.2f}s")
        log.info(f"  TOTAL: {total_time:.2f}s")
        
        test_plan = {
            "test_name": "Swagger API Test Suite (DOCUMENT-ONLY)",
            "total_tests": len(merged_tests),
            "tests": merged_tests,
            "dependencies": dependencies,
        }
        
        # V1 DEBUG: Save comprehensive JSON output for debugging
        try:
            import json as json_lib
            from pathlib import Path
            
            # Create debug output directory
            debug_dir = Path("planner_v1_debug")
            debug_dir.mkdir(exist_ok=True)
            
            # Save swagger index for debugging (operationIds available)
            swagger_index_file = debug_dir / "0_swagger_index.json"
            swagger_index = _build_swagger_operation_index(swagger_tests)
            index_summary = {
                "by_operation_id": {op_id: {"method": op.get("method") or op.get("api_method"), "path": op.get("path") or op.get("api_path")} 
                                    for op_id, op in swagger_index["by_operation_id"].items()},
                "total_operations": len(swagger_index["by_operation_id"])
            }
            with open(swagger_index_file, 'w', encoding='utf-8') as f:
                json_lib.dump(index_summary, f, indent=2, ensure_ascii=False)
            
            # Save document tests extracted
            doc_tests_file = debug_dir / "1_document_tests_extracted.json"
            with open(doc_tests_file, 'w', encoding='utf-8') as f:
                json_lib.dump({
                    "total": len(document_tests),
                    "tests": document_tests
                }, f, indent=2, ensure_ascii=False)
            
            # Save final test plan
            plan_file = debug_dir / "2_final_test_plan.json"
            with open(plan_file, 'w', encoding='utf-8') as f:
                json_lib.dump(test_plan, f, indent=2, ensure_ascii=False)
            
            # Save test summary (names and paths)
            summary_file = debug_dir / "3_test_summary.json"
            summary = []
            for test in merged_tests:
                summary.append({
                    "id": test.get("id"),
                    "name": test.get("name"),
                    "method": test.get("api_method"),
                    "path": test.get("api_path"),
                    "source": test.get("source"),
                })
            with open(summary_file, 'w', encoding='utf-8') as f:
                json_lib.dump({
                    "total_tests": len(summary),
                    "execution_order": execution_order,
                    "tests": summary
                }, f, indent=2, ensure_ascii=False)
            
            log.info(f"\n[JMeter] Debug JSON files saved to: {debug_dir.absolute()}")
            log.info(f"[JMeter]   - 0_swagger_index.json (operationIds in Swagger)")
            log.info(f"[JMeter]   - 1_document_tests_extracted.json ({len(document_tests)} tests)")
            log.info(f"[JMeter]   - 2_final_test_plan.json ({len(merged_tests)} tests)")
            log.info(f"[JMeter]   - 3_test_summary.json (readable summary)")
            
        except Exception as json_error:
            log.warning(f"[JMeter] Failed to save debug JSON: {json_error}")
        
        log.info(f"=== PLANNER COMPLETE: {len(merged_tests)} TESTS in {total_time:.2f}s ===")
        log.info("\n" + "=" * 80)
        log.info("#### PLANNER PROCESSING COMPLETED ####")
        log.info("=" * 80 + "\n")
        
        return {
            "status": "completed",
            "test_plan": test_plan,
            "test_execution_order": execution_order,
            "document_test_cases": document_tests,
            "swagger_test_cases": swagger_tests,
            "merged_test_count": len(merged_tests),
            "execution_time_seconds": total_time,
            "log": f"Document-only: {len(merged_tests)} tests from DOCX with paths from Swagger (took {total_time:.2f}s)"
        }
    
    except Exception as e:
        log.error(f"Planner error: {e}", exc_info=True)
        log.error("\n" + "=" * 80)
        log.error("#### PLANNER PROCESSING FAILED ####")
        log.error("=" * 80 + "\n")
        return {
            "status": "failed",
            "error": str(e),
            "test_plan": {"test_name": "", "total_tests": 0, "tests": [], "dependencies": {}},
            "test_execution_order": [],
        }

