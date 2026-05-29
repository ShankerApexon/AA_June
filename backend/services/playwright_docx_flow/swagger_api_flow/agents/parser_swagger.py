import json
import logging
import os
import tempfile
from typing import List, Dict, Any, Tuple, Optional
from urllib.parse import urljoin

import requests
import yaml
import traceback

log = logging.getLogger("parser_swagger")


def _fetch_spec(uri: str) -> Tuple[Optional[Dict[str, Any]], str]:
    """Fetch and parse Swagger/OpenAPI spec from URI or file path.
    
    Intelligently handles both Swagger spec URLs and API base URLs.
    
    Returns: (spec dict or None, detected_base_url)
    """
    
    if not uri or not uri.strip():
        log.info(" No URL provided - DOCX-only mode")
        return None, ""
    
    uri = uri.strip()
    detected_base_url = uri.rstrip('/')  # Use URL as base by default
    
    log.info(f"\n{'='*80}")
    log.info(f"PARSER: _fetch_spec() ENTRY")
    log.info(f"{'='*80}")
    log.info(f"Input URI: {uri}")
    log.info(f"Detected base_url: {detected_base_url}")
    
    # List of common spec endpoints to try
    spec_endpoints = [
        uri,  # Try as-is first
        urljoin(uri if uri.endswith('/') else uri + '/', 'v2/swagger.json'),  # Try /v2/swagger.json early (Petstore pattern)
        urljoin(uri if uri.endswith('/') else uri + '/', 'swagger.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', 'api/swagger.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', 'openapi.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', 'v2/openapi.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', '.well-known/openapi.json'),
    ]
    
    log.info(f"Will try {len(spec_endpoints)} spec endpoints:")
    for i, endpoint in enumerate(spec_endpoints, 1):
        log.info(f"  {i}. {endpoint}")
    
    last_error = None
    for endpoint in spec_endpoints:
        try:
            log.info(f"\n▶ Attempting to fetch spec from: {endpoint}")
            
            # Try with SSL verification first
            try:
                resp = requests.get(endpoint, timeout=10, verify=True)
                resp.raise_for_status()
            except requests.exceptions.SSLError as ssl_err:
                log.info(f"⚠️  SSL error on {endpoint}, retrying without verification")
                resp = requests.get(endpoint, verify=False, timeout=10)
                resp.raise_for_status()
            
            log.debug(f"   Response status: {resp.status_code}, Content-Type: {resp.headers.get('content-type', 'unknown')}")
            log.debug(f"   Response length: {len(resp.text)} chars")
            
            # Try to parse as JSON
            try:
                spec = resp.json()
                if isinstance(spec, dict) and ('swagger' in spec or 'openapi' in spec):
                    log.info(f"✅ SUCCESS: Fetched valid Swagger spec from {endpoint}")
                    log.info(f"   Spec version: {spec.get('swagger') or spec.get('openapi')}")
                    log.info(f"   Spec title: {spec.get('info', {}).get('title', 'unknown')}")
                    log.info(f"   Total paths: {len(spec.get('paths', {}))}")
                    return spec, detected_base_url
                else:
                    log.debug(f"   Response was JSON but not a valid Swagger/OpenAPI spec (keys: {list(spec.keys()) if isinstance(spec, dict) else 'N/A'})")
            except json.JSONDecodeError as e:
                log.debug(f"   Failed to parse as JSON: {e}")
                pass
            except Exception as e:
                log.debug(f"   Error parsing JSON: {e}")
                pass
            
            # Try to parse as YAML
            try:
                spec = yaml.safe_load(resp.text)
                if isinstance(spec, dict) and ('swagger' in spec or 'openapi' in spec):
                    log.info(f"✅ SUCCESS: Fetched valid Swagger spec (YAML) from {endpoint}")
                    log.info(f"   Spec version: {spec.get('swagger') or spec.get('openapi')}")
                    log.info(f"   Spec title: {spec.get('info', {}).get('title', 'unknown')}")
                    log.info(f"   Total paths: {len(spec.get('paths', {}))}")
                    return spec, detected_base_url
                else:
                    log.debug(f"   YAML response not a valid Swagger/OpenAPI spec")
            except Exception as e:
                log.debug(f"   Failed to parse as YAML: {e}")
                pass
                
        except Exception as e:
            log.warning(f"❌ Failed to fetch {endpoint}: {e}")
            last_error = e
            continue
    
    # If we got here, we couldn't find the spec - use URL as API base (DOCX-only mode)
    log.warning(f"\n{'='*80}")
    log.warning(f"⚠️  NO SWAGGER SPEC FOUND")
    log.warning(f"{'='*80}")
    log.warning(f"Could not fetch a valid Swagger/OpenAPI spec from ANY of these endpoints:")
    for i, endpoint in enumerate(spec_endpoints, 1):
        log.warning(f"  {i}. {endpoint}")
    log.info(f"\n▶ ENTERING DOCX-ONLY MODE")
    log.info(f"Using URL as API base for DOCX-only mode: {detected_base_url}")
    log.info(f"{'='*80}\n")
    return None, detected_base_url  # Return None for spec, but keep base_url


def parse_swagger(uri: str) -> Tuple[List[Dict[str, Any]], str]:
    """Parse Swagger/OpenAPI spec and extract operations + base path.
    
    HYBRID MODE: Accepts either:
    - Swagger spec URL (e.g., https://api.example.com/v2/swagger.json)
    - API base URL (e.g., https://api.example.com)
    
    If Swagger spec found: Extract operations from spec
    If no Swagger spec: Use DOCX-only mode with URL as base_url
    
    Returns: (operations_list, base_url)
    """
    
    # CRITICAL DEBUG: Show what swagger URI is being loaded
    log.info(f"\n{'='*80}")
    log.info(f"CRITICAL: parse_swagger() INPUT")
    log.info(f"{'='*80}")
    log.info(f"URI provided: {uri}")
    if uri and '://' in uri:
        domain = uri.split('/')[2]
        log.info(f"Domain: {domain}")
        log.info(f"Domain is Petstore? {('petstore' in domain.lower() or 'swagger.io' in domain.lower())}")
        log.info(f"Domain is Restful Booker? {'restful-booker' in domain.lower()}")
    log.info(f"{'='*80}\n")
    
    spec, detected_base_url = _fetch_spec(uri)
    
    # HYBRID MODE: If no Swagger spec, use DOCX-only with URL as base
    if spec is None:
        log.info(f"\n{'='*80}")
        log.info("HYBRID MODE: DOCX-ONLY")
        log.info(f"{'='*80}")
        log.info(f"No Swagger spec available")
        log.info(f"Will extract test cases from DOCX file only")
        log.info(f"API Base URL: {detected_base_url}")
        log.info(f"{'='*80}\n")
        
        # Return empty operations (DOCX will provide test cases) and detected base_url
        # CRITICAL: Return 5 values consistently for unpacking in orchestrator
        return [], detected_base_url, {}, None, []
    
    log.info(f"\n{'='*80}")
    log.info("SWAGGER SPEC PARSING")
    log.info(f"{'='*80}")
    log.info(f"\n{'='*80}")
    log.info("HYBRID MODE: SWAGGER SPEC PARSING")
    log.info(f"{'='*80}")
    
    # Extract base URL: Try from spec first, fall back to detected_base_url
    base_url = ""
    
    # OpenAPI 3.0: servers array
    if "servers" in spec:
        servers = spec.get("servers", [])
        if servers:
            base_url = servers[0].get("url", "").rstrip('/')
            log.info(f" OpenAPI 3.0: Extracted base_url from servers[0].url: '{base_url}'")
    
    # Swagger 2.0: host + basePath + schemes
    if not base_url and "host" in spec:
        scheme = spec.get("schemes", ["https"])[0]
        host = spec.get("host", "")
        base_path = spec.get("basePath", "")
        base_url = f"{scheme}://{host}{base_path}"
        log.info(f" Swagger 2.0: Extracted base_url from host+basePath: '{base_url}'")
    
    # SMART FALLBACK: Use detected_base_url if not found in spec
    if not base_url:
        base_url = detected_base_url
        log.info(f" Using detected base_url: '{base_url}'")
    
    log.info(f"Final base_url: {base_url}")
    log.info(f"{'='*80}\n")
    
    ops = []
    for path, methods in spec.get("paths", {}).items():
        for method, op in methods.items():
            if not isinstance(op, dict):
                continue
            
            # Skip non-HTTP methods
            if method.lower() not in ['get', 'post', 'put', 'delete', 'patch', 'options', 'head']:
                continue

            operation_id = op.get("operationId")
            summary = op.get("summary")
            responses = op.get("responses", {})
            response_codes = list(responses.keys())
            
            operation = {
                "method": method.upper(),
                "path": path,
                "operationId": operation_id,
                "summary": summary,
                "parameters": op.get("parameters", []),
                "requestBody": op.get("requestBody"),
                "responses": responses,
            }
            ops.append(operation)
            
            # Log each operation found
            log.info(f"   {method.upper():6} {path:30} | operationId: {operation_id:30} | responses: {response_codes}")
    
    log.info(f"\nTotal operations parsed: {len(ops)}")
    
    # CRITICAL: Identify API type from endpoints
    log.info(f"\n{'='*80}")
    log.info("CRITICAL: ENDPOINT ANALYSIS")
    log.info(f"{'='*80}")
    paths_summary = [op['path'] for op in ops]
    log.info(f"Extracted paths: {paths_summary[:10]}")  # Show first 10
    
    is_petstore = any('/v2/pet' in p or '/v2/store' in p for p in paths_summary)
    is_booking = any('/booking' in p for p in paths_summary)
    
    if is_petstore:
        log.warning(f"⚠️ PETSTORE API DETECTED (/v2/pet, /v2/store endpoints)")
    if is_booking:
        log.info(f"✓ RESTFUL BOOKER API DETECTED (/booking endpoints)")
    if not is_petstore and not is_booking:
        log.info(f"ℹ️ Other API detected (neither Petstore nor Booking)")
    
    log.info(f"{'='*80}\n")
    
    # EXTRACT SECURITY INFORMATION
    log.info(f"\n{'='*80}")
    log.info("SECURITY SCHEME EXTRACTION")
    log.info(f"{'='*80}")
    
    security_schemes = spec.get("securitySchemes", {})
    global_security = spec.get("security", [])
    
    log.info(f"\nSecuritySchemes found: {list(security_schemes.keys())}")
    log.info(f"Global security requirements: {global_security}")
    
    # Add security info to each operation
    for operation in ops:
        # Check operation-level security first, then global
        op_security = operation.get("security", global_security)
        
        # Extract auth scheme names
        auth_schemes = []
        for sec_item in op_security:
            auth_schemes.extend(list(sec_item.keys()))
        
        operation["requires_auth"] = bool(auth_schemes)
        operation["auth_schemes"] = auth_schemes
        
        # Get security scheme details for this operation
        operation["security_details"] = {}
        for scheme_name in auth_schemes:
            if scheme_name in security_schemes:
                operation["security_details"][scheme_name] = security_schemes[scheme_name]
        
        log.info(f"  {operation['method']:6} {operation['path']:30} | requires_auth={operation['requires_auth']} | schemes={auth_schemes}")
    
    # Extract auth endpoint (looks for /auth, /login, /token endpoints)
    log.info(f"\nFinding auth endpoint...")
    auth_endpoint = None
    auth_keywords = ["auth", "login", "token", "authenticate"]
    
    for path, methods in spec.get("paths", {}).items():
        if any(kw in path.lower() for kw in auth_keywords):
            if "post" in methods:
                auth_op = methods["post"]
                auth_endpoint = {
                    "path": path,
                    "method": "POST",
                    "operationId": auth_op.get("operationId"),
                    "parameters": auth_op.get("parameters", []),
                    "requestBody": auth_op.get("requestBody"),
                }
                log.info(f"  ✓ Found auth endpoint: POST {path}")
                break
    
    if not auth_endpoint:
        log.warning(f"  ⚠️  No auth endpoint found in spec")
    
    log.info(f"{'='*80}\n")
    
    return ops, base_url, security_schemes, auth_endpoint, global_security