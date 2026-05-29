"""
Generic Swagger API Test System - Works with ANY API spec.

This module provides generic infrastructure for analyzing ANY Swagger/OpenAPI spec
and generating appropriate test data, fixtures, and test patterns automatically.

Key Principles:
  1. NO hardcoding of specific APIs (petstore, booking, etc.)
  2. Analyze Swagger spec to determine test data structure
  3. Detect request/response types from spec metadata
  4. Auto-generate fixtures based on endpoint descriptions
  5. Works identically for any Swagger API
"""

import json
import logging
from typing import Any, Dict, List, Optional, Tuple
from pathlib import Path

log = logging.getLogger("GenericSwaggerAnalyzer")


class SwaggerAnalyzer:
    """Analyze any Swagger spec and extract generic testing patterns."""
    
    def __init__(self, swagger_spec: Dict[str, Any]):
        """Initialize with a Swagger/OpenAPI spec."""
        self.spec = swagger_spec
        self.base_path = swagger_spec.get('basePath', '')
        self.paths = swagger_spec.get('paths', {})
        self.definitions = swagger_spec.get('definitions', {})
        self.info = swagger_spec.get('info', {})
    
    def get_api_name(self) -> str:
        """Extract generic API name from spec."""
        return self.info.get('title', 'UnknownAPI').replace(' ', '_')
    
    def analyze_endpoints(self) -> Dict[str, Any]:
        """
        Analyze all endpoints in spec to determine:
        - Request types needed (JSON, form-data, multipart, query params)
        - Response schemas
        - Required fixtures
        - CRUD patterns
        
        Returns:
            dict with structure info for all endpoints
        """
        analysis = {
            "api_name": self.get_api_name(),
            "total_endpoints": len(self.paths),
            "endpoints": {},
            "required_fixtures": set(),
            "request_types": set(),
            "data_types": set(),
        }
        
        for path, path_item in self.paths.items():
            for method, operation in path_item.items():
                if method.upper() not in ['GET', 'POST', 'PUT', 'DELETE', 'PATCH', 'HEAD']:
                    continue
                
                endpoint_analysis = self._analyze_endpoint(path, method.upper(), operation)
                endpoint_key = f"{method.upper()} {path}"
                analysis["endpoints"][endpoint_key] = endpoint_analysis
                
                # Aggregate
                if endpoint_analysis.get("request_type"):
                    analysis["request_types"].add(endpoint_analysis["request_type"])
                if endpoint_analysis.get("required_fixture"):
                    analysis["required_fixtures"].add(endpoint_analysis["required_fixture"])
        
        analysis["required_fixtures"] = list(analysis["required_fixtures"])
        analysis["request_types"] = list(analysis["request_types"])
        return analysis
    
    def _analyze_endpoint(self, path: str, method: str, operation: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze a single endpoint operation."""
        endpoint = {
            "path": path,
            "method": method,
            "summary": operation.get('summary', ''),
            "description": operation.get('description', ''),
            "request_type": None,
            "request_body_schema": None,
            "response_schemas": {},
            "required_fixture": None,
            "parameters": operation.get('parameters', []),
        }
        
        # Detect request type
        consumes = operation.get('consumes', [])
        if consumes:
            endpoint["request_type"] = self._get_request_type(consumes)
        elif method == 'POST' or method == 'PUT' or method == 'PATCH':
            endpoint["request_type"] = "application/json"
        
        # Extract request body schema
        if method in ['POST', 'PUT', 'PATCH']:
            request_body = operation.get('parameters', [])
            for param in request_body:
                if param.get('in') == 'body':
                    endpoint["request_body_schema"] = param.get('schema', {})
                    break
        
        # Extract response schemas
        responses = operation.get('responses', {})
        for status_code, response in responses.items():
            schema = response.get('schema', {})
            endpoint["response_schemas"][status_code] = self._simplify_schema(schema)
        
        # Detect fixtures from description
        description = (operation.get('description', '') + ' ' + 
                      operation.get('summary', '')).lower()
        endpoint["required_fixture"] = self._detect_fixture_type(description, path.lower())
        
        return endpoint
    
    def _get_request_type(self, consumes: List[str]) -> str:
        """Determine request type from consumes list."""
        for consume in consumes:
            if 'multipart' in consume:
                return "multipart/form-data"
            elif 'form-urlencoded' in consume:
                return "application/x-www-form-urlencoded"
            elif 'json' in consume:
                return "application/json"
        return "application/json"
    
    def _detect_fixture_type(self, description: str, path: str) -> Optional[str]:
        """Detect what kind of fixture is needed from description/path."""
        fixture_keywords = {
            "image": ["image", "photo", "picture", "jpeg", "jpg", "png"],
            "file": ["file", "upload", "document", "attachment"],
            "csv": ["csv", "import", "bulk"],
            "pdf": ["pdf", "report", "export"],
        }
        
        text = description + ' ' + path
        for fixture_type, keywords in fixture_keywords.items():
            if any(kw in text for kw in keywords):
                return fixture_type
        
        return None
    
    def _simplify_schema(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Simplify schema for easier understanding."""
        if not schema:
            return {}
        
        simplified = {
            "type": schema.get('type'),
            "properties": {},
        }
        
        if 'properties' in schema:
            for name, prop in schema['properties'].items():
                simplified["properties"][name] = {
                    "type": prop.get('type', 'unknown'),
                    "required": name in schema.get('required', []),
                }
        
        return simplified
    
    def generate_test_data(self) -> Dict[str, Any]:
        """
        Generate appropriate test data for ALL endpoints based on schemas.
        
        Returns:
            dict with generic test data structure
        """
        test_data = {
            "apiInfo": {
                "name": self.get_api_name(),
                "title": self.info.get('title', ''),
                "version": self.info.get('version', ''),
            },
            "resourceData": {},
            "credentials": {
                "username": "testuser",
                "password": "testpass123",
            }
        }
        
        # Extract primary resource from endpoints
        # Look for POST endpoint to determine resource schema
        for path, path_item in self.paths.items():
            if 'post' in path_item:
                post_op = path_item['post']
                params = post_op.get('parameters', [])
                for param in params:
                    if param.get('in') == 'body':
                        schema = param.get('schema', {})
                        resource_name = self._extract_resource_name(path)
                        create_data = self._generate_data_for_schema(schema)
                        
                        test_data["resourceData"][f"{resource_name}Create"] = create_data
                        test_data["resourceData"][f"{resource_name}Update"] = self._generate_update_data(create_data)
                        break
        
        return test_data
    
    def _extract_resource_name(self, path: str) -> str:
        """Extract resource name from path."""
        # Remove variables like {id}
        clean_path = path.split('{')[0].strip('/')
        parts = clean_path.split('/')
        # Get last part, or first if empty
        return (parts[-1] or parts[0]).lower() if parts else 'resource'
    
    def _generate_data_for_schema(self, schema: Dict[str, Any]) -> Dict[str, Any]:
        """Generate realistic test data matching a schema."""
        data = {}
        
        if 'properties' not in schema:
            return data
        
        for name, prop in schema['properties'].items():
            data[name] = self._generate_value_for_type(name, prop)
        
        return data
    
    def _generate_value_for_type(self, field_name: str, prop: Dict[str, Any]) -> Any:
        """Generate a realistic value for a schema property."""
        prop_type = prop.get('type', 'string')
        field_lower = field_name.lower()
        
        # Try intelligent guessing based on field name
        if 'id' in field_lower or 'userid' in field_lower:
            return 1
        elif 'name' in field_lower or 'title' in field_lower:
            return f"Test {field_name.title()}"
        elif 'email' in field_lower:
            return "test@example.com"
        elif 'status' in field_lower:
            return "active"
        elif 'url' in field_lower or 'uri' in field_lower:
            return "https://example.com"
        elif 'date' in field_lower or 'time' in field_lower:
            return "2024-01-01"
        elif 'price' in field_lower or 'amount' in field_lower or 'cost' in field_lower:
            return 100.00
        
        # Fallback to type-based generation
        if prop_type == 'integer':
            return 1
        elif prop_type == 'number':
            return 1.0
        elif prop_type == 'boolean':
            return True
        elif prop_type == 'array':
            return []
        elif prop_type == 'object':
            return {}
        else:
            return f"test_{field_name}"
    
    def _generate_update_data(self, create_data: Dict[str, Any]) -> Dict[str, Any]:
        """Generate update data by modifying create data."""
        update_data = create_data.copy()
        
        for key, value in update_data.items():
            if isinstance(value, str):
                update_data[key] = f"{value}_updated"
            elif isinstance(value, int):
                update_data[key] = value + 1
            elif isinstance(value, float):
                update_data[key] = value + 1.0
            elif isinstance(value, bool):
                update_data[key] = not value
        
        return update_data
    
    def get_required_fixtures(self) -> Dict[str, str]:
        """
        Determine what fixtures are needed for this API.
        
        Returns:
            dict mapping fixture type to file path
        """
        analysis = self.analyze_endpoints()
        fixtures = {}
        
        for fixture_type in analysis["required_fixtures"]:
            if fixture_type == "image":
                fixtures["image"] = "./fixtures/test-image.jpg"
            elif fixture_type == "file":
                fixtures["file"] = "./fixtures/test-file.txt"
            elif fixture_type == "csv":
                fixtures["csv"] = "./fixtures/test-data.csv"
            elif fixture_type == "pdf":
                fixtures["pdf"] = "./fixtures/test-document.pdf"
        
        return fixtures


def analyze_generic_api(swagger_spec: Dict[str, Any]) -> Dict[str, Any]:
    """
    Analyze any Swagger API spec and extract generic testing information.
    
    This function is the main entry point - works with ANY Swagger/OpenAPI spec.
    
    Args:
        swagger_spec: Swagger/OpenAPI spec dict
    
    Returns:
        dict with:
        - api_analysis: What endpoints does this API have?
        - test_data: What test data should we use?
        - fixtures: What fixtures are needed?
        - patterns: What patterns did we detect (CRUD, auth, etc.)?
    """
    analyzer = SwaggerAnalyzer(swagger_spec)
    
    log.info(f"\n{'='*80}")
    log.info(f"ANALYZING GENERIC SWAGGER API: {analyzer.get_api_name()}")
    log.info(f"{'='*80}")
    
    # Analyze all endpoints
    api_analysis = analyzer.analyze_endpoints()
    
    log.info(f"\nFound {api_analysis['total_endpoints']} endpoints:")
    for endpoint_key, endpoint_info in list(api_analysis['endpoints'].items())[:5]:
        log.info(f"  - {endpoint_key}: {endpoint_info.get('summary', 'No description')}")
    
    log.info(f"\nRequest types detected: {api_analysis['request_types']}")
    log.info(f"Fixtures needed: {api_analysis['required_fixtures']}")
    
    # Generate test data
    test_data = analyzer.generate_test_data()
    log.info(f"\nGenerated test data resources: {list(test_data['resourceData'].keys())}")
    
    # Get fixtures
    fixtures = analyzer.get_required_fixtures()
    log.info(f"Fixtures to create: {list(fixtures.keys())}")
    
    return {
        "api_name": analyzer.get_api_name(),
        "api_analysis": api_analysis,
        "test_data": test_data,
        "fixtures": fixtures,
        "analyzer": analyzer,  # Keep analyzer for later use if needed
    }


# Example usage
if __name__ == "__main__":
    # This would be called with any Swagger spec
    import requests
    
    logging.basicConfig(level=logging.INFO)
    
    # Example: Analyze Petstore (but this works with ANY Swagger API)
    petstore_spec = requests.get("https://petstore.swagger.io/v2/swagger.json").json()
    result = analyze_generic_api(petstore_spec)
    
    print(f"\nAPI Analysis Result:")
    print(f"  API Name: {result['api_name']}")
    print(f"  Endpoints: {result['api_analysis']['total_endpoints']}")
    print(f"  Request Types: {result['api_analysis']['request_types']}")
    print(f"  Fixtures Needed: {list(result['fixtures'].keys())}")
    print(f"  Test Data Keys: {list(result['test_data']['resourceData'].keys())}")
