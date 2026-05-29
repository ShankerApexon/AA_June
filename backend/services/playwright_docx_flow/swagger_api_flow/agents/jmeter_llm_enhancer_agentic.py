"""
JMeter LLM Enhancer Agent

This agent takes a generated JMX file and uses LLM to populate realistic request bodies
for POST/PUT/PATCH requests based on Swagger/OpenAPI schemas.

Workflow:
1. Reads the initially generated JMX file
2. Analyzes Swagger spec to get request body schemas
3. Uses LLM to generate realistic test data conforming to schemas
4. Updates JMX with populated request bodies
5. Saves enhanced JMX with '_enhanced' suffix
"""

import logging
import json as json_lib
import xml.etree.ElementTree as ET
import copy as pycopy
from xml.dom import minidom
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime

from api.app_utils import load_config
from langchain_openai import AzureChatOpenAI
from utils.token_logging import TokenLoggingCallbackHandler
from langchain_core.messages import HumanMessage, SystemMessage

log = logging.getLogger("JMeterLLMEnhancer")


def _get_llm() -> AzureChatOpenAI:
    """Get Azure OpenAI LLM instance."""
    config = load_config()
    return AzureChatOpenAI(
        azure_deployment=config.get("Openai_Settings", {}).get("deployment_name", "gpt-4-32k"),
        openai_api_version=config.get("Openai", {}).get("API_Version"),
        azure_endpoint=config.get("Openai", {}).get("API_Base"),
        api_key=config.get("Openai", {}).get("API_Key"),
        temperature=0.7,  # Slightly creative for realistic test data
        callbacks=[TokenLoggingCallbackHandler("JMeterLLMEnhancer")],
    )


def _extract_request_body_schemas(swagger_operations: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """
    Extract request body schemas from Swagger operations.
    
    Returns:
        Dict mapping operationId to request body schema
    """
    schemas = {}
    
    for op in swagger_operations:
        operation_id = op.get("operationId")
        if not operation_id:
            continue
        
        method = op.get("method", "").upper()
        if method not in ["POST", "PUT", "PATCH"]:
            continue
        
        # OpenAPI 3.0: requestBody.content.{content-type}.schema
        request_body = op.get("requestBody")
        if request_body and isinstance(request_body, dict):
            content = request_body.get("content", {})
            for content_type, content_spec in content.items():
                schema = content_spec.get("schema")
                if schema:
                    schemas[operation_id] = {
                        "schema": schema,
                        "content_type": content_type,
                        "method": method,
                        "path": op.get("path", ""),
                        "example": content_spec.get("example"),
                        "examples": content_spec.get("examples"),
                    }
                    break
        
        # Swagger 2.0: parameters with in=body
        parameters = op.get("parameters", [])
        for param in parameters:
            if isinstance(param, dict) and param.get("in") == "body":
                schema = param.get("schema")
                if schema:
                    schemas[operation_id] = {
                        "schema": schema,
                        "content_type": "application/json",
                        "method": method,
                        "path": op.get("path", ""),
                        "example": None,
                    }
                    break
    
    log.info(f"Extracted schemas for {len(schemas)} operations requiring request bodies")
    print(f"\n🔍 Schema Extraction Results:")
    print(f"   Total operations processed: {len(swagger_operations)}")
    print(f"   Schemas found: {len(schemas)}")
    for op_id, info in schemas.items():
        log.info(f"  {op_id}: {info['method']} {info['path']}")
        print(f"   - {op_id}: {info['method']} {info['path']}")
    
    return schemas


async def _generate_request_body_with_llm(
    operation_id: str,
    schema_info: Dict[str, Any],
    llm: AzureChatOpenAI,
    previously_generated: Dict[str, Dict[str, Any]] = None,
    extracted_var_name: str = None
) -> Optional[Dict[str, Any]]:
    """
    Use LLM to generate realistic request body based on schema.
    
    Args:
        operation_id: Operation identifier (e.g., 'addPet')
        schema_info: Schema information including schema, examples, etc.
        llm: LLM instance
        previously_generated: Previously generated request bodies for context
        extracted_var_name: Actual variable name from JSONPostProcessor (e.g., 'petId', 'orderId')
    
    Returns:
        Generated request body as dict, or None if generation fails
    """
    schema = schema_info.get("schema", {})
    method = schema_info.get("method", "POST")
    path = schema_info.get("path", "")
    example = schema_info.get("example")
    
    # If we have an example, use it directly
    if example and isinstance(example, dict):
        log.info(f"  Using provided example for {operation_id}")
        return example
    
    # Build prompt for LLM
    schema_json = json_lib.dumps(schema, indent=2)
    
    system_message = """You are an expert API test data generator.
Your task is to generate realistic, valid request bodies for API testing based on OpenAPI/Swagger schemas.

Rules:
1. Follow the schema exactly (required fields, data types, formats)
2. Generate realistic, varied test data (not just "string" or "123")
3. CRITICAL ID RULE: Every field named exactly `id` must be numeric and exactly 6 digits (100000-999999).
4. For `id` fields in POST request bodies: always use "${__Random(100000,999999,)}" to ensure uniqueness per thread.
5. For `id` fields in PUT/PATCH request bodies:
   - PRIMARY id (top-level resource identifier):
       * If extracted variable provided -> use "${<extracted_var_name>}"
       * If no extracted variable -> use "${__Random(100000,999999,)}"
   - NESTED ids (category.id, tags[].id, sub-objects):
       * Always use "${__Random(100000,999999,)}" regardless of method
6. Never generate non-numeric id values and never use id values outside 6 digits.
7. For names: use realistic names (people, pets, products, etc.)
8. For emails: use valid email formats
9. For URLs: use valid URL formats
10. For dates: use ISO 8601 format (YYYY-MM-DD)
11. For enums: pick a valid value from the enum
12. DATA CONSISTENCY: For PUT/PATCH operations, when a previous POST body is provided, use IDENTICAL field values (except id and fields noted as changed)
13. Return ONLY valid JSON, no markdown or explanations

IMPORTANT: When generating id fields, use JMeter syntax exactly as shown (including quotes).
  POST example: "id": "${__Random(100000,999999,)}"
  PUT/PATCH with extracted var: "id": "${orderId}" (use the actual extracted variable name provided)
  PUT/PATCH without extracted var: "id": "${__Random(100000,999999,)}" (fallback to random)
  PUT/PATCH primary id with extracted var: "id": "${petId}"
  PUT/PATCH nested ids: "category": {"id": "${__Random(100000,999999,)}"}
"""
    
    # Check if we have context from previous POST operations (for PUT/PATCH consistency)
    context_message = ""
    prev_body_json = None  # Initialize for debug printing
    
    if method in ["PUT", "PATCH"] and previously_generated:
        # Find related POST operation (usually has same resource in operation name)
        # e.g., "updatePet" relates to "addPet"
        resource_hints = ["add", "create", "post"]
        for prev_op_name, prev_body in previously_generated.items():
            # Check if it's a related POST operation
            if any(hint in prev_op_name.lower() for hint in resource_hints):
                # Guard: Ensure prev_body is valid (not None, not empty dict)
                prev_body_valid = prev_body and isinstance(prev_body, dict) and prev_body != {}
                
                if extracted_var_name and prev_body_valid:
                    # IDEAL: Have extracted var + have valid POST body → Full context with consistency
                    prev_body_json = json_lib.dumps(prev_body, indent=2)
                    context_message = f"""
IMPORTANT CONTEXT - Use consistent data:
A previous POST operation '{prev_op_name}' created this entity with this body:

{prev_body_json}

For this {method} operation, maintain consistency:
- For the "id" field: use "${{{extracted_var_name}}}" (this is the exact variable name extracted from the POST response)
- Keep other fields IDENTICAL to the POST operation (name, category, status, etc.)
- Only modify fields that would logically change in an update (e.g., status, description)
"""
                elif extracted_var_name and not prev_body_valid:
                    # PARTIAL: Have extracted var but no POST body → Use var but generate data independently
                    context_message = f"""
PARTIAL CONTEXT:
A previous POST operation '{prev_op_name}' was found, but its request body is unavailable.

For this {method} operation:
- For the "id" field: use "${{{extracted_var_name}}}" (this is the exact variable name extracted from the POST response)
- No previous POST body available for consistency reference
- Generate realistic, independent test data
"""
                else:
                    # FALLBACK: No extracted variable found → Random ID (independent operation)
                    context_message = f"""
WARNING - No extracted variable found from preceding POST operation.
This PUT/PATCH will create a new independent entity.

For this {method} operation:
- For the "id" field: use "${{__Random(100000,999999,)}}" (no preceding POST to reference)
- Generate realistic test data as if this were a POST request
"""
                break
    
    user_message = f"""Generate a realistic request body for this API endpoint:

Operation: {operation_id}
Method: {method}
Path: {path}

Schema:
{schema_json}
{context_message}

Generate a complete, valid JSON object that conforms to this schema.
Make the data realistic and suitable for testing.
Return ONLY the JSON object, no other text."""

    print(f"Operation: {operation_id}")
    print(f"Method: {method}")
    print(f"extracted_var_name: {extracted_var_name}")
    print(f"prev_body_json: {prev_body_json}")
    print(f"context_message branch: {'full' if extracted_var_name and prev_body_json else 'partial' if extracted_var_name else 'fallback'}")
    
    try:
        log.info(f"  Generating request body for {operation_id} using LLM...")
        
        response = await llm.ainvoke([
            SystemMessage(content=system_message),
            HumanMessage(content=user_message)
        ])
        
        response_text = response.content.strip()
        
        # Remove markdown code blocks if present
        if response_text.startswith("```json"):
            response_text = response_text[7:]
        if response_text.startswith("```"):
            response_text = response_text[3:]
        if response_text.endswith("```"):
            response_text = response_text[:-3]
        
        response_text = response_text.strip()
        
        # Parse JSON
        request_body = json_lib.loads(response_text)
        
        log.info(f"  ✓ Generated body for {operation_id}: {len(json_lib.dumps(request_body))} bytes")
        return request_body
    
    except Exception as e:
        log.error(f"  ✗ Failed to generate body for {operation_id}: {e}")
        return None


def _build_pause_test_action(test_name: str, pause_ms: int = 2000) -> ET.Element:
    """Create a JMeter TestAction sampler that pauses current thread."""
    pause = ET.Element("TestAction", {
        "guiclass": "TestActionGui",
        "testclass": "TestAction",
        "testname": f"Pause {pause_ms}ms after {test_name}",
        "enabled": "true",
    })
    # 1 = pause, 0 = current thread
    ET.SubElement(pause, "intProp", {"name": "ActionProcessor.action"}).text = "1"
    ET.SubElement(pause, "intProp", {"name": "ActionProcessor.target"}).text = "0"
    ET.SubElement(pause, "stringProp", {"name": "ActionProcessor.duration"}).text = str(pause_ms)
    return pause


def _insert_pause_after_samplers(
    root: ET.Element,
    sampler_names: set[str],
    pause_ms: int = 2000
) -> int:
    """
    Insert TestAction pause samplers right after selected HTTP samplers.

    Returns:
        Number of pauses inserted.
    """
    if not sampler_names:
        return 0

    test_plan = root.find(".//TestPlan")
    if test_plan is None:
        log.warning("No TestPlan found; skipping pause insertion")
        return 0

    parent = None
    for elem in root.iter():
        for child in elem:
            if child == test_plan:
                parent = elem
                break
        if parent is not None:
            break
    if parent is None:
        log.warning("Could not locate TestPlan parent; skipping pause insertion")
        return 0

    parent_children = list(parent)
    test_plan_idx = parent_children.index(test_plan)
    if test_plan_idx + 1 >= len(parent_children) or parent_children[test_plan_idx + 1].tag != "hashTree":
        log.warning("Could not locate TestPlan hashTree; skipping pause insertion")
        return 0

    test_plan_hash = parent_children[test_plan_idx + 1]
    thread_group = test_plan_hash.find(".//ThreadGroup")
    if thread_group is None:
        log.warning("No ThreadGroup found; skipping pause insertion")
        return 0

    tg_children = list(test_plan_hash)
    try:
        tg_idx = tg_children.index(thread_group)
    except ValueError:
        log.warning("ThreadGroup not found in expected location; skipping pause insertion")
        return 0
    if tg_idx + 1 >= len(tg_children) or tg_children[tg_idx + 1].tag != "hashTree":
        log.warning("No ThreadGroup hashTree found; skipping pause insertion")
        return 0

    thread_group_hash = tg_children[tg_idx + 1]
    children = list(thread_group_hash)
    new_children = []
    inserted = 0

    i = 0
    while i < len(children):
        child = children[i]
        new_children.append(child)
        if child.tag == "HTTPSamplerProxy":
            sampler_name = child.get("testname", "")
            has_following_hash = i + 1 < len(children) and children[i + 1].tag == "hashTree"
            if has_following_hash:
                new_children.append(children[i + 1])
                i += 1
                if sampler_name in sampler_names:
                    new_children.append(_build_pause_test_action(sampler_name, pause_ms=pause_ms))
                    new_children.append(ET.Element("hashTree"))
                    inserted += 1
        i += 1

    thread_group_hash[:] = new_children
    return inserted


def _build_retry_if_controller(test_name: str, attempt: int) -> ET.Element:
    """Create IfController that runs only when previous sample was not successful."""
    ctrl = ET.Element("IfController", {
        "guiclass": "IfControllerPanel",
        "testclass": "IfController",
        "testname": f"Retry {attempt} - {test_name}",
        "enabled": "true",
    })
    ET.SubElement(ctrl, "stringProp", {"name": "IfController.condition"}).text = "${__groovy(!prev.isSuccessful(),)}"
    ET.SubElement(ctrl, "boolProp", {"name": "IfController.evaluateAll"}).text = "false"
    ET.SubElement(ctrl, "boolProp", {"name": "IfController.useExpression"}).text = "true"
    return ctrl


def _insert_retry_after_samplers(
    root: ET.Element,
    sampler_names: set[str],
    retries: int = 2,
    pause_ms: int = 2000
) -> int:
    """
    Insert conditional retries after selected samplers.

    Each retry is wrapped in an IfController that executes only if the previous
    sample failed, and includes a TestAction pause before retrying.
    """
    if not sampler_names:
        return 0

    test_plan = root.find(".//TestPlan")
    if test_plan is None:
        log.warning("No TestPlan found; skipping retry insertion")
        return 0

    parent = None
    for elem in root.iter():
        for child in elem:
            if child == test_plan:
                parent = elem
                break
        if parent is not None:
            break
    if parent is None:
        log.warning("Could not locate TestPlan parent; skipping retry insertion")
        return 0

    parent_children = list(parent)
    test_plan_idx = parent_children.index(test_plan)
    if test_plan_idx + 1 >= len(parent_children) or parent_children[test_plan_idx + 1].tag != "hashTree":
        log.warning("Could not locate TestPlan hashTree; skipping retry insertion")
        return 0

    test_plan_hash = parent_children[test_plan_idx + 1]
    thread_group = test_plan_hash.find(".//ThreadGroup")
    if thread_group is None:
        log.warning("No ThreadGroup found; skipping retry insertion")
        return 0

    tg_children = list(test_plan_hash)
    try:
        tg_idx = tg_children.index(thread_group)
    except ValueError:
        log.warning("ThreadGroup not found in expected location; skipping retry insertion")
        return 0
    if tg_idx + 1 >= len(tg_children) or tg_children[tg_idx + 1].tag != "hashTree":
        log.warning("No ThreadGroup hashTree found; skipping retry insertion")
        return 0

    thread_group_hash = tg_children[tg_idx + 1]
    children = list(thread_group_hash)
    new_children = []
    inserted = 0

    i = 0
    while i < len(children):
        child = children[i]
        new_children.append(child)
        if child.tag == "HTTPSamplerProxy":
            sampler_name = child.get("testname", "")
            has_following_hash = i + 1 < len(children) and children[i + 1].tag == "hashTree"
            sampler_hash = None
            if has_following_hash:
                sampler_hash = children[i + 1]
                new_children.append(sampler_hash)
                i += 1
            if sampler_name in sampler_names and sampler_hash is not None:
                for attempt in range(1, retries + 1):
                    if_ctrl = _build_retry_if_controller(sampler_name, attempt)
                    if_hash = ET.Element("hashTree")
                    if_hash.append(_build_pause_test_action(f"{sampler_name} retry {attempt}", pause_ms=pause_ms))
                    if_hash.append(ET.Element("hashTree"))
                    if_hash.append(pycopy.deepcopy(child))
                    if_hash.append(pycopy.deepcopy(sampler_hash))
                    new_children.append(if_ctrl)
                    new_children.append(if_hash)
                    inserted += 1
        i += 1

    thread_group_hash[:] = new_children
    return inserted


def _detect_retry_targets_from_jmx(root: ET.Element) -> set[str]:
    """
    Detect read-after-write GET samplers directly from JMX.

    Heuristics:
    - HTTP method is GET
    - and either test name suggests by-id lookup OR path uses a variable token
      (e.g., /pet/${petId})
    """
    targets: set[str] = set()
    for sampler in root.findall(".//HTTPSamplerProxy"):
        test_name = sampler.get("testname", "")
        method_elem = sampler.find(".//stringProp[@name='HTTPSampler.method']")
        path_elem = sampler.find(".//stringProp[@name='HTTPSampler.path']")
        method = (method_elem.text or "").upper() if method_elem is not None else ""
        path = (path_elem.text or "") if path_elem is not None else ""
        test_name_l = test_name.lower()
        path_l = path.lower()
        if method == "GET" and ("byid" in test_name_l or "byid" in path_l or "${" in path):
            targets.add(test_name)
    return targets


def _update_jmx_with_request_bodies(
    jmx_path: Path,
    request_bodies: Dict[str, Dict[str, Any]],
    pause_after_samplers: set[str] | None = None,
    retry_after_samplers: set[str] | None = None
) -> str:
    """Update JMX file with generated request bodies.
    
    Note: IDs are already in JMeter function syntax from LLM (e.g., ${__Random(10000,9999999,)})
    No post-processing needed - just insert the JSON as-is.
    
    Args:
        jmx_path: Path to original JMX file
        request_bodies: Dict mapping test names to request bodies
    
    Returns:
        Updated JMX content as string
    """
    log.info(f"Updating JMX file with {len(request_bodies)} request bodies...")
    
    # Parse JMX XML
    tree = ET.parse(jmx_path)
    root = tree.getroot()
    
    # Find all HTTPSamplerProxy elements
    updated_count = 0
    for http_sampler in root.findall(".//HTTPSamplerProxy"):
        test_name = http_sampler.get("testname", "")
        
        # Check if we have a request body for this test
        if test_name not in request_bodies:
            continue
        
        request_body = request_bodies[test_name]
        request_body_json = json_lib.dumps(request_body, indent=2)
        
        log.info(f"  Updating {test_name} with {len(request_body_json)} byte payload")
        
        # Find the Arguments element
        args_element = http_sampler.find(".//elementProp[@name='HTTPsampler.Arguments']")
        if args_element is None:
            log.warning(f"    No Arguments element found for {test_name}, skipping")
            continue
        
        # Find the collection
        coll_prop = args_element.find(".//collectionProp[@name='Arguments.arguments']")
        if coll_prop is None:
            log.warning(f"    No Arguments collection found for {test_name}, skipping")
            continue
        
        # Clear existing arguments
        coll_prop.clear()
        coll_prop.set("name", "Arguments.arguments")
        
        # Add new argument with generated body
        elem_prop = ET.SubElement(coll_prop, "elementProp", {
            "name": "",
            "elementType": "HTTPArgument"
        })
        ET.SubElement(elem_prop, "boolProp", {"name": "HTTPArgument.always_encode"}).text = "false"
        ET.SubElement(elem_prop, "stringProp", {"name": "Argument.value"}).text = request_body_json
        ET.SubElement(elem_prop, "stringProp", {"name": "Argument.metadata"}).text = "="
        
        # Ensure postBodyRaw is true for JSON
        post_body_raw = http_sampler.find(".//boolProp[@name='HTTPSampler.postBodyRaw']")
        if post_body_raw is not None:
            post_body_raw.text = "true"
        
        updated_count += 1
        log.info(f"    ✓ Updated {test_name}")
    
    log.info(f"Updated {updated_count} HTTP samplers with generated request bodies")

    inserted_pauses = _insert_pause_after_samplers(root, pause_after_samplers or set(), pause_ms=2000)
    if inserted_pauses:
        log.info(f"Inserted {inserted_pauses} pause samplers (2s) after create/add requests")
    detected_retry_targets = _detect_retry_targets_from_jmx(root)
    retry_targets = set(retry_after_samplers or set()) | detected_retry_targets
    inserted_retries = _insert_retry_after_samplers(root, retry_targets, retries=5, pause_ms=2000)
    if inserted_retries:
        log.info(f"Inserted {inserted_retries} conditional retry blocks for read-after-write requests")
    
    # Convert to pretty XML string
    rough_string = ET.tostring(root, encoding='unicode')
    reparsed = minidom.parseString(rough_string)
    return reparsed.toprettyxml(indent="  ")


async def process_jmeter_llm_enhancer(
    jmx_file: str,
    test_plan: Dict[str, Any],
    swagger_operations: List[Dict[str, Any]],
    output_dir: str,
) -> Dict[str, Any]:
    """
    Enhance JMX file with LLM-generated request bodies.
    
    Args:
        jmx_file: Path to original JMX file
        test_plan: Test plan with test cases
        swagger_operations: Swagger operations with schemas
        output_dir: Output directory for enhanced JMX
    
    Returns:
        Enhancement result with enhanced file path
    """
    log.info("\n" + "=" * 80)
    log.info("JMETER LLM ENHANCER - Starting")
    log.info("=" * 80)
    
    try:
        jmx_path = Path(jmx_file)
        if not jmx_path.exists():
            raise FileNotFoundError(f"JMX file not found: {jmx_file}")
        
        print(f"\n{'='*80}")
        print(f"🔧 JMeter LLM Enhancer Starting")
        print(f"{'='*80}")
        print(f"📂 Input JMX: {jmx_path}")
        print(f"📊 Test plan: {test_plan.get('total_tests', 0)} tests")
        print(f"📋 Swagger operations: {len(swagger_operations)}")
        
        log.info(f"Input JMX file: {jmx_path}")
        log.info(f"Test plan has {test_plan.get('total_tests', 0)} tests")
        log.info(f"Swagger operations: {len(swagger_operations)}")
        
        # Extract request body schemas from Swagger
        schemas = _extract_request_body_schemas(swagger_operations)
        
        print(f"🔍 Request body schemas found: {len(schemas)}")
        if schemas:
            for op_id in list(schemas.keys())[:3]:
                print(f"   - {op_id}")
        
        if not schemas:
            print(f"⚠️  No request body schemas found - skipping LLM enhancement")
            print(f"📄 Returning original file only: {jmx_file}")
            print(f"{'='*80}\n")
            log.warning("No request body schemas found - nothing to enhance")
            return {
                "status": "skipped",
                "message": "No request bodies to generate",
                "enhanced_jmx_file": jmx_file,  # Return original
            }
        
        # Initialize LLM
        llm = _get_llm()
        
        # Parse JMX structure for traversal
        jmx_path = Path(jmx_file)
        tree = ET.parse(jmx_path)
        root = tree.getroot()
        
        # Build ordered list of all HTTPSamplerProxy elements with their following hashTrees
        # JMeter structure: <HTTPSamplerProxy.../><hashTree>...</hashTree><HTTPSamplerProxy.../>...
        def get_samplers_in_order():
            """Get all HTTP samplers in execution order with their hashTrees."""
            samplers = []
            
            # Find TestPlan element and locate its following hashTree sibling
            # ElementTree doesn't support following-sibling, so we traverse manually
            test_plan = root.find(".//TestPlan")
            if test_plan is None:
                log.warning("No TestPlan element found in JMX")
                print(f"🐛 DEBUG - No TestPlan element found in JMX")
                return samplers
            
            print(f"🐛 DEBUG - TestPlan found: {test_plan.get('testname', 'N/A')}")
            
            # Get parent and find TestPlan's position
            parent = None
            for elem in root.iter():
                for child in elem:
                    if child == test_plan:
                        parent = elem
                        break
                if parent is not None:
                    break
            
            if parent is None:
                log.warning("Could not find TestPlan parent")
                print(f"🐛 DEBUG - Could not find TestPlan parent")
                return samplers
            
            print(f"🐛 DEBUG - TestPlan parent found: {parent.tag}")
            
            # Find the hashTree that follows TestPlan
            parent_children = list(parent)
            test_plan_idx = parent_children.index(test_plan)
            
            print(f"🐛 DEBUG - TestPlan is at index {test_plan_idx} of {len(parent_children)} children")
            print(f"🐛 DEBUG - Parent's children tags: {[child.tag for child in parent_children]}")
            
            # The hashTree immediately after TestPlan contains all samplers
            if test_plan_idx + 1 < len(parent_children) and parent_children[test_plan_idx + 1].tag == "hashTree":
                test_plan_hash = parent_children[test_plan_idx + 1]
                print(f"🐛 DEBUG - Found hashTree after TestPlan with {len(list(test_plan_hash))} children")
                
                # JMeter structure: TestPlan → hashTree → ThreadGroup → hashTree → samplers
                # Need to find ThreadGroup and then its hashTree
                thread_group = test_plan_hash.find(".//ThreadGroup")
                if thread_group is None:
                    print(f"🐛 DEBUG - No ThreadGroup found, trying direct children")
                    children = list(test_plan_hash)
                else:
                    print(f"🐛 DEBUG - ThreadGroup found: {thread_group.get('testname', 'N/A')}")
                    # Find ThreadGroup's position and get its following hashTree
                    tg_parent = test_plan_hash
                    tg_children = list(tg_parent)
                    try:
                        tg_idx = tg_children.index(thread_group)
                        if tg_idx + 1 < len(tg_children) and tg_children[tg_idx + 1].tag == "hashTree":
                            thread_group_hash = tg_children[tg_idx + 1]
                            children = list(thread_group_hash)
                            print(f"🐛 DEBUG - ThreadGroup's hashTree has {len(children)} children")
                            print(f"🐛 DEBUG - ThreadGroup hashTree children tags: {[child.tag for child in children[:10]]}")
                        else:
                            print(f"🐛 DEBUG - No hashTree found after ThreadGroup")
                            children = []
                    except ValueError:
                        print(f"🐛 DEBUG - ThreadGroup not in expected position")
                        children = []
                
                print(f"🐛 DEBUG - Processing {len(children)} children for HTTPSamplerProxy")
                
                for i, child in enumerate(children):
                    if child.tag == "HTTPSamplerProxy":
                        sampler_info = {
                            "element": child,
                            "testname": child.get("testname", ""),
                            "method": child.find(".//stringProp[@name='HTTPSampler.method']"),
                            "hashTree": children[i + 1] if i + 1 < len(children) and children[i + 1].tag == "hashTree" else None
                        }
                        samplers.append(sampler_info)
                        print(f"🐛 DEBUG - Found HTTPSamplerProxy: {child.get('testname', 'N/A')}")
            else:
                print(f"🐛 DEBUG - No hashTree found after TestPlan or wrong tag")
                if test_plan_idx + 1 < len(parent_children):
                    print(f"🐛 DEBUG - Next sibling tag: {parent_children[test_plan_idx + 1].tag}")
            
            return samplers
        
        samplers = get_samplers_in_order()
        log.info(f"Found {len(samplers)} HTTP samplers in JMX execution order")
        print(f"\n🔍 Found {len(samplers)} HTTP samplers in JMX execution order")
        
        # DEBUG: Print all samplers found
        print(f"\n🐛 DEBUG - All samplers in order:")
        for idx, s in enumerate(samplers):
            method_text = s["method"].text if s["method"] is not None else "None"
            has_hashtree = s["hashTree"] is not None
            has_json_proc = False
            json_proc_var = None
            if has_hashtree:
                json_proc = s["hashTree"].find(".//JSONPostProcessor")
                if json_proc is not None:
                    has_json_proc = True
                    var_elem = json_proc.find(".//stringProp[@name='JSONPostProcessor.referenceNames']")
                    json_proc_var = var_elem.text if var_elem is not None and var_elem.text else "None"
            print(f"   [{idx}] {s['testname'][:50]:50s} | Method: {method_text:6s} | HashTree: {has_hashtree} | JSONProc: {has_json_proc} | Var: {json_proc_var}")
        
        def get_extracted_var_for_sampler(test_name: str) -> str:
            """
            Find the extracted variable name for a PUT/PATCH sampler by walking backwards
            through the JMX to find the nearest preceding POST sampler's JSONPostProcessor.
            
            This is the correct structural approach—no fuzzy matching or assumptions.
            """
            # Find the current sampler by test name
            current_idx = None
            for idx, sampler in enumerate(samplers):
                if sampler["testname"] == test_name:
                    current_idx = idx
                    break
            
            if current_idx is None:
                log.warning(f"Could not find sampler with testname: {test_name}")
                print(f"   🐛 DEBUG - Could not find sampler with testname: {test_name}")
                return None
            
            print(f"   🐛 DEBUG - Walking backwards from index {current_idx} (test: {test_name})")
            
            # Walk backwards to find the nearest POST sampler
            for idx in range(current_idx - 1, -1, -1):
                prev_sampler = samplers[idx]
                method_elem = prev_sampler["method"]
                method_text = method_elem.text if method_elem is not None else "None"
                
                print(f"      Checking [{idx}]: {prev_sampler['testname'][:40]:40s} | Method: {method_text}")
                
                if method_elem is not None and method_elem.text == "POST":
                    print(f"         ✓ Found POST sampler, checking for JSONPostProcessor...")
                    # Found preceding POST—now look in its hashTree for JSONPostProcessor
                    hash_tree = prev_sampler["hashTree"]
                    if hash_tree is not None:
                        print(f"         ✓ HashTree exists, searching for JSONPostProcessor...")
                        json_processor = hash_tree.find(".//JSONPostProcessor")
                        if json_processor is not None:
                            print(f"         ✓ JSONPostProcessor found, reading referenceNames...")
                            var_name_elem = json_processor.find(".//stringProp[@name='JSONPostProcessor.referenceNames']")
                            if var_name_elem is not None and var_name_elem.text:
                                log.info(f"  Found extracted variable '{var_name_elem.text}' from POST sampler '{prev_sampler['testname']}'")
                                print(f"         ✅ SUCCESS: Found variable '{var_name_elem.text}'")
                                return var_name_elem.text
                            else:
                                print(f"         ✗ referenceNames element not found or empty")
                        else:
                            print(f"         ✗ JSONPostProcessor not found in hashTree")
                    else:
                        print(f"         ✗ HashTree is None for this POST sampler")
            
            log.warning(f"No preceding POST sampler with JSONPostProcessor found for: {test_name}")
            print(f"   ⚠️  No preceding POST with JSONPostProcessor found")
            return None
        
        # Generate request bodies using LLM
        request_bodies = {}
        pause_after_samplers = set()
        retry_after_samplers = set()
        generated_by_operation = {}  # Track bodies by operation_id for consistency
        tests = test_plan.get("tests", [])
        
        print(f"\n🧪 Processing {len(tests)} tests from test plan:")
        
        for test in tests:
            test_name = test.get("name", "")
            api_method = test.get("api_method", "").upper()
            
            print(f"\n   Test: {test_name}")
            print(f"      Method: {api_method}")
            
            # Only generate for POST/PUT/PATCH without existing bodies
            if api_method not in ["POST", "PUT", "PATCH"]:
                print(f"      ⏭️  Skipping (method not POST/PUT/PATCH)")
                continue
            
            existing_body = test.get("request_body")
            if existing_body and existing_body not in [None, "", {}]:
                print(f"      ⏭️  Skipping (already has body)")
                log.info(f"  Skipping {test_name} - already has request body")
                continue
            
            # Find matching schema by test name or operation
            # Try to extract operation from test name (e.g., "Test Case – addPet" → "addPet")
            operation_id = test.get("operation_id")
            print(f"      Operation ID from test: {operation_id}")
            op_key = (operation_id or "").lower()
            test_name_key = (test_name or "").lower()
            if api_method == "GET" and ("byid" in op_key or "byid" in test_name_key):
                retry_after_samplers.add(test_name)
            
            if not operation_id:
                # Try to extract from test name
                import re
                match = re.search(r'–\s*(\w+)', test_name)
                if match:
                    operation_id = match.group(1)
                    print(f"      Extracted from name: {operation_id}")
            
            if not operation_id or operation_id not in schemas:
                print(f"      ❌ No schema found for operation_id: {operation_id}")
                print(f"         Available schemas: {list(schemas.keys())[:5]}")
                log.warning(f"  Skipping {test_name} - no schema found")
                continue
            
            print(f"      ✅ Matched schema: {operation_id}")
            schema_info = schemas[operation_id]
            if api_method == "POST" and (
                "add" in op_key or "create" in op_key or "add" in test_name_key or "create" in test_name_key
            ):
                pause_after_samplers.add(test_name)
            
            # Generate request body using LLM (with context from previous operations)
            print(f"      🤖 Calling LLM to generate body...")
            
            # Get the actual extracted variable name by walking backwards through JMX structure
            extracted_var_name = None
            if api_method in ["PUT", "PATCH"]:
                extracted_var_name = get_extracted_var_for_sampler(test_name)
                if extracted_var_name:
                    print(f"         📋 Will use extracted variable: ${{{extracted_var_name}}} (from preceding POST sampler)")
                else:
                    print(f"         ⚠️  No extracted variable found from preceding POST—LLM may use placeholder")
            
            if api_method in ["PUT", "PATCH"] and generated_by_operation:
                print(f"         📋 Using context from {len(generated_by_operation)} previous operations for consistency")
            
            generated_body = await _generate_request_body_with_llm(
                operation_id,
                schema_info,
                llm,
                previously_generated=generated_by_operation,
                extracted_var_name=extracted_var_name
            )
            
            if generated_body:
                request_bodies[test_name] = generated_body
                generated_by_operation[operation_id] = generated_body  # Track for future consistency
                print(f"   ✓ Generated body for: {test_name}")
                if "id" in generated_body:
                    print(f"      ID used: {generated_body['id']}")
        
        if not request_bodies:
            print(f"⚠️  No request bodies were generated")
            print(f"📄 Returning original file only: {jmx_file}")
            print(f"{'='*80}\n")
            log.warning("No request bodies were generated")
            return {
                "status": "skipped",
                "message": "No request bodies generated",
                "enhanced_jmx_file": jmx_file,
            }
        
        print(f"\n✅ Generated {len(request_bodies)} request bodies")
        log.info(f"\nGenerated {len(request_bodies)} request bodies")
        
        # Update JMX file with generated bodies
        enhanced_jmx_content = _update_jmx_with_request_bodies(
            jmx_path,
            request_bodies,
            pause_after_samplers=pause_after_samplers,
            retry_after_samplers=retry_after_samplers
        )
        
        # Save enhanced JMX with different name (modified_ prefix)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        enhanced_filename = f"modified_api_test_suite_{timestamp}.jmx"
        jmeter_dir = Path(output_dir) / "jmeter"
        jmeter_dir.mkdir(parents=True, exist_ok=True)
        enhanced_jmx_path = jmeter_dir / enhanced_filename
        
        print(f"💾 Saving modified file: {enhanced_filename}")
        enhanced_jmx_path.write_text(enhanced_jmx_content, encoding='utf-8')
        print(f"✅ Modified file created: {enhanced_jmx_path}")
        print(f"{'='*80}\n")
        
        log.info(f"\n✓ Enhanced JMX saved: {enhanced_jmx_path}")
        log.info(f"  Original file: {jmx_file}")
        log.info(f"  Enhanced file: {enhanced_jmx_path}")
        log.info(f"  Request bodies generated: {len(request_bodies)}")
        
        log.info("\n" + "=" * 80)
        log.info("JMETER LLM ENHANCER - Complete")
        log.info("=" * 80)
        
        return {
            "status": "success",
            "enhanced_jmx_file": str(enhanced_jmx_path),
            "enhanced_jmx_filename": enhanced_filename,
            "original_jmx_file": jmx_file,
            "bodies_generated": len(request_bodies),
            "request_bodies": request_bodies,  # For debugging
        }
    
    except Exception as e:
        log.error(f"Enhancement failed: {e}", exc_info=True)
        return {
            "status": "failed",
            "error": str(e),
            "enhanced_jmx_file": jmx_file,  # Fallback to original
        }
