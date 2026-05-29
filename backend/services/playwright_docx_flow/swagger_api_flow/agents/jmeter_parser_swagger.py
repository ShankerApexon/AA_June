import json
import logging
import tempfile
from typing import List, Dict, Any, Tuple
from urllib.parse import urljoin

import requests
import yaml

log = logging.getLogger("parser_swagger")


def _fetch_spec(uri: str) -> Dict[str, Any]:
    """Fetch and parse Swagger/OpenAPI spec from URI or file path."""
    
    # If it's a file path, load from file
    if not uri.startswith(("http://", "https://")):
        try:
            with open(uri, 'r') as f:
                if uri.endswith('.json'):
                    return json.load(f)
                else:
                    return yaml.safe_load(f)
        except Exception as e:
            log.error(f"Failed to load spec from file {uri}: {e}")
            raise
    
    # List of common spec endpoints to try
    spec_endpoints = [
        uri,  # Try as-is first
        urljoin(uri if uri.endswith('/') else uri + '/', 'swagger.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', 'v2/swagger.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', 'api/swagger.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', 'openapi.json'),
        urljoin(uri if uri.endswith('/') else uri + '/', '.well-known/openapi.json'),
    ]
    
    last_error = None
    for endpoint in spec_endpoints:
        try:
            log.info(f"Trying to fetch spec from: {endpoint}")
            resp = requests.get(endpoint, timeout=10, verify=True)
            resp.raise_for_status()
            
            # Check if response is actually a spec (not HTML)
            content_type = resp.headers.get('content-type', '').lower()
            
            # Try to parse as JSON or YAML
            try:
                if 'json' in content_type or endpoint.endswith('.json'):
                    spec = resp.json()
                    log.info(f"Successfully fetched spec from {endpoint}")
                    return spec
                elif 'yaml' in content_type or endpoint.endswith(('.yaml', '.yml')):
                    spec = yaml.safe_load(resp.text)
                    if isinstance(spec, dict) and ('swagger' in spec or 'openapi' in spec):
                        log.info(f"Successfully fetched spec from {endpoint}")
                        return spec
                else:
                    # Try JSON first
                    try:
                        spec = resp.json()
                        if 'swagger' in spec or 'openapi' in spec:
                            log.info(f"Successfully fetched spec from {endpoint}")
                            return spec
                    except json.JSONDecodeError:
                        # Try YAML
                        spec = yaml.safe_load(resp.text)
                        if isinstance(spec, dict) and ('swagger' in spec or 'openapi' in spec):
                            log.info(f"Successfully fetched spec from {endpoint}")
                            return spec
            except Exception as e:
                log.debug(f"Failed to parse response from {endpoint}: {e}")
                last_error = e
                continue
                
        except requests.exceptions.SSLError:
            # Retry without SSL verification
            try:
                log.info(f"Retrying {endpoint} without SSL verification")
                resp = requests.get(endpoint, verify=False, timeout=10)
                resp.raise_for_status()
                
                try:
                    spec = resp.json()
                    if 'swagger' in spec or 'openapi' in spec:
                        log.info(f"Successfully fetched spec from {endpoint}")
                        return spec
                except json.JSONDecodeError:
                    spec = yaml.safe_load(resp.text)
                    if isinstance(spec, dict) and ('swagger' in spec or 'openapi' in spec):
                        log.info(f"Successfully fetched spec from {endpoint}")
                        return spec
            except Exception as e:
                log.debug(f"Failed with {endpoint} even without SSL: {e}")
                last_error = e
                continue
        except Exception as e:
            log.debug(f"Failed to fetch {endpoint}: {e}")
            last_error = e
            continue
    
    # If we got here, we couldn't find the spec
    error_msg = f"Failed to fetch OpenAPI/Swagger spec from {uri}. Tried endpoints: {spec_endpoints}"
    if last_error:
        error_msg += f"\nLast error: {last_error}"
    log.error(error_msg)
    raise ValueError(error_msg)


def parse_swagger(uri: str) -> Tuple[List[Dict[str, Any]], str]:
    """Parse Swagger/OpenAPI spec and extract operations + base path.
    
    Returns: (operations_list, base_url)
    """
    
    spec = _fetch_spec(uri)
    log.info(f"\n{'='*80}")
    log.info("SWAGGER SPEC PARSING")
    log.info(f"{'='*80}")
    
    # Extract base URL from spec (Swagger 2.0 or OpenAPI 3.0)
    base_url = ""
    
    # OpenAPI 3.0: servers array
    if "servers" in spec:
        servers = spec.get("servers", [])
        if servers:
            base_url = servers[0].get("url", "").rstrip('/')
            log.info(f" OpenAPI 3.0: Extracted base_url from servers[0].url: '{base_url}'")
            log.info(f"   Type: {type(base_url)}, Length: {len(base_url)}, Empty: {not base_url}")
    
    # Swagger 2.0: host + basePath + schemes
    if not base_url and "host" in spec:
        scheme = spec.get("schemes", ["https"])[0]
        host = spec.get("host", "")
        base_path = spec.get("basePath", "")
        base_url = f"{scheme}://{host}{base_path}"
        log.info(f" Swagger 2.0: Extracted base_url from host+basePath: '{base_url}'")
        log.info(f"   scheme={scheme}, host={host}, basePath={base_path}")
        log.info(f"   Type: {type(base_url)}, Length: {len(base_url)}, Empty: {not base_url}")
    
    # SMART FALLBACK: If still empty, infer from Swagger URI
    if not base_url:
        # URI format: https://petstore.swagger.io/v2/swagger.json
        # Extract: https://petstore.swagger.io/v2
        if uri:
            # Remove the /swagger.json or /openapi.json part
            base_url = uri.rsplit('/', 1)[0]  # Remove /swagger.json
            log.info(f" SMART FALLBACK: Inferred base_url from URI: '{base_url}'")
            log.info(f"   Original URI: {uri}")
            log.info(f"   Extracted base_url: {base_url}")
        else:
            log.warning(f"️ No base_url found in spec AND no URI provided!")
            base_url = ""
    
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
            
            # Extract content type information
            # Swagger 2.0: "consumes" field
            # OpenAPI 3.0: "requestBody.content" keys
            content_types = []
            
            # Check OpenAPI 3.0 requestBody
            request_body = op.get("requestBody")
            if request_body and isinstance(request_body, dict):
                content = request_body.get("content", {})
                if content:
                    content_types = list(content.keys())
            
            # Check Swagger 2.0/OpenAPI consumes field (operation-level)
            if not content_types and "consumes" in op:
                content_types = op.get("consumes", [])
            
            # Check Swagger 2.0 global consumes (spec-level fallback)
            if not content_types and "consumes" in spec:
                content_types = spec.get("consumes", [])
            
            # Default to JSON if not specified
            if not content_types:
                content_types = ["application/json"]
            
            operation = {
                "method": method.upper(),
                "path": path,
                "operationId": operation_id,
                "summary": summary,
                "parameters": op.get("parameters", []),
                "requestBody": request_body,
                "responses": responses,
                "contentTypes": content_types,  # NEW: content types this endpoint accepts
            }
            ops.append(operation)
            
            # Log each operation found
            content_type_str = content_types[0] if len(content_types) == 1 else f"{len(content_types)} types"
            log.info(f"   {method.upper():6} {path:30} | operationId: {operation_id:30} | content: {content_type_str:30} | responses: {response_codes}")
    
    log.info(f"\nTotal operations parsed: {len(ops)}")
    log.info(f"\n PARSER RETURN VALUE:")
    log.info(f"   base_url = '{base_url}'")
    log.info(f"   Type: {type(base_url).__name__}")
    log.info(f"   Length: {len(base_url)} chars")
    log.info(f"   Empty: {not base_url}")
    log.info(f"   repr: {repr(base_url)}")
    log.info(f"{'='*80}\n")
    return ops, base_url