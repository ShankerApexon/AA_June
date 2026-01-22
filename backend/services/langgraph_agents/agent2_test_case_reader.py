import os
import re
import sys
from typing import Dict, List

from logger import putlog

os.environ["PYTHONUNBUFFERED"] = "1"
(
    sys.stdout.reconfigure(line_buffering=True)
    if hasattr(sys.stdout, "reconfigure")
    else None
)
log = putlog("Agent2TestCaseReader")


async def process_agent2(agent1_output: Dict) -> Dict:
    print("   Processing test cases from document...", flush=True)
    log.info("Agent 2: Test Case Reader & Flow Generator started")
    try:
        document_content = agent1_output.get("document_content", {})
        matches = document_content.get("matches", [])
        text = document_content.get("text", "")
        application_url = agent1_output.get("application_url", "")
        print(f"   Processing {len(matches)} document matches...", flush=True)
        if not matches:
            error_msg = "No test cases found in document content"
            print(f"   ERROR: {error_msg}", flush=True)
            raise ValueError(error_msg)
        test_cases = []
        flow_map = {}
        dependencies = []
        scenarios = []
        for idx, match in enumerate(matches):
            if not match or len(match.strip()) < 10:
                continue
            test_case = extract_test_case_structure(match, idx)
            if test_case and validate_test_case(test_case):
                test_cases.append(test_case)
                scenario = {
                    "id": test_case.get("id", f"SCENARIO_{idx}"),
                    "name": test_case.get("name", ""),
                    "steps": test_case.get("steps", []),
                    "expected_results": test_case.get("expected_results", []),
                    "preconditions": test_case.get("preconditions", []),
                }
                scenarios.append(scenario)
            elif test_case:
                log.warning(
                    f"Skipping invalid test case {idx}: missing required fields"
                )
                print(
                    f"   WARNING: Skipping test case {idx} - missing required fields (name or steps)",
                    flush=True,
                )
        print(f"   Extracted {len(test_cases)} valid test cases", flush=True)
        if not test_cases:
            error_msg = "No valid test cases found after validation. Test cases must have at least a name and steps."
            print(f"   ERROR: {error_msg}", flush=True)
            raise ValueError(error_msg)
        bdd_mode = agent1_output.get("bdd_mode", False)
        print(f"   BDD Mode status: {bdd_mode}", flush=True)
        if bdd_mode:
            print(
                "   BDD Mode enabled. Test cases will include .feature file in output.",
                flush=True,
            )
            for tc in test_cases:
                tc["is_bdd"] = True
        print("   Building flow map...", flush=True)
        flow_map = build_flow_map(test_cases, application_url)
        print("   Identifying dependencies...", flush=True)
        dependencies = identify_dependencies(test_cases)
        print(f"   Found {len(dependencies)} dependencies", flush=True)
        output = {
            "test_cases": test_cases,
            "flow_map": flow_map,
            "dependencies": dependencies,
            "scenarios": scenarios,
            "application_url": application_url,
            "auth_credentials": agent1_output.get("auth_credentials"),
            "total_test_cases": len(test_cases),
            "bdd_mode": bdd_mode,
        }
        print(
            f"   Agent 2 completed: {len(test_cases)} test cases, {len(scenarios)} scenarios",
            flush=True,
        )
        log.info(
            f"Agent 2 completed. Generated {len(test_cases)} test cases, {len(scenarios)} scenarios"
        )
        return output
    except Exception as e:
        print(f"   ERROR: Agent 2 error: {str(e)}", flush=True)
        log.error(f"Error in Agent 2: {e}")
        raise


def extract_test_case_structure(match: str, index: int) -> Dict:
    lines = [line.strip() for line in match.split("\n") if line.strip()]
    test_case = {
        "id": f"TC_{index + 1:03d}",
        "name": "",
        "description": "",
        "steps": [],
        "expected_results": [],
        "preconditions": [],
        "test_data": {},
    }
    current_section = None
    for line in lines:
        line_lower = line.lower()
        if "user story" in line_lower or "test case" in line_lower:
            test_case["name"] = line
            test_case["description"] = match[:200]
        elif "precondition" in line_lower or "prerequisite" in line_lower:
            current_section = "preconditions"
        elif "step" in line_lower and (
            "description" in line_lower or "action" in line_lower
        ):
            current_section = "steps"
        elif "expected" in line_lower or "result" in line_lower:
            current_section = "expected_results"
        elif "input data" in line_lower or "test data" in line_lower:
            current_section = "test_data"
        elif current_section == "steps":
            step_match = re.search(
                "step\\s*\\d+[:\\-]?\\s*(.+)", line_lower, re.IGNORECASE
            )
            if step_match:
                step_text = step_match.group(1).strip()
                step_with_placeholders = create_placeholders_in_step(step_text)
                test_case["steps"].append(step_with_placeholders)
            elif line and len(line) > 5:
                step_with_placeholders = create_placeholders_in_step(line)
                test_case["steps"].append(step_with_placeholders)
        elif current_section == "expected_results":
            test_case["expected_results"].append(line)
        elif current_section == "preconditions":
            test_case["preconditions"].append(line)
    if not test_case["name"]:
        test_case["name"] = lines[0] if lines else f"Test Case {index + 1}"
    if not test_case["steps"]:
        test_case["steps"] = [line for line in lines[1:6] if line]
    return test_case


def build_flow_map(test_cases: List[Dict], application_url: str) -> Dict:
    flow_map = {"application_url": application_url, "flows": []}
    for test_case in test_cases:
        flow = {
            "test_case_id": test_case.get("id"),
            "test_case_name": test_case.get("name"),
            "steps": test_case.get("steps", []),
            "flow_type": "sequential",
        }
        flow_map["flows"].append(flow)
    return flow_map


def identify_dependencies(test_cases: List[Dict]) -> List[Dict]:
    dependencies = []
    for i, test_case in enumerate(test_cases):
        test_case_id = test_case.get("id")
        preconditions = test_case.get("preconditions", [])
        for precondition in preconditions:
            for j, other_case in enumerate(test_cases):
                if i != j:
                    other_id = other_case.get("id")
                    other_name = other_case.get("name", "")
                    if (
                        other_name.lower() in precondition.lower()
                        or other_id in precondition
                    ):
                        dependencies.append(
                            {
                                "from": test_case_id,
                                "to": other_id,
                                "type": "precondition",
                            }
                        )
    return dependencies


def validate_test_case(test_case: Dict) -> bool:
    if not test_case:
        return False
    name = test_case.get("name", "").strip()
    if not name:
        return False
    steps = test_case.get("steps", [])
    if not steps or len(steps) == 0:
        return False
    valid_steps = [s for s in steps if isinstance(s, str) and s.strip()]
    if not valid_steps:
        return False
    return True


def create_placeholders_in_step(step_text: str) -> str:
    if not isinstance(step_text, str) or not step_text.strip():
        return step_text
    step_lower = step_text.lower()
    if "[LOCATOR:" in step_text:
        return step_text
    placeholder_patterns = [
        ("\\b(username|user\\s*name|user\\s*id)\\b", "username"),
        ("\\b(password|pwd|pass)\\b", "password"),
        ("\\b(email|e-mail|email\\s*address)\\b", "email"),
        ("\\b(login|sign\\s*in|log\\s*in)\\s+button\\b", "loginButton"),
        ("\\b(submit|submit\\s*button)\\b", "submitButton"),
        ("\\b(search|search\\s*button)\\b", "searchButton"),
        ("\\b(cancel|cancel\\s*button)\\b", "cancelButton"),
        ("\\b(save|save\\s*button)\\b", "saveButton"),
        ("\\b(delete|delete\\s*button)\\b", "deleteButton"),
        ("\\b(edit|edit\\s*button)\\b", "editButton"),
        ("\\b(create|create\\s*button|add|add\\s*button)\\b", "createButton"),
        ("\\b(close|close\\s*button)\\b", "closeButton"),
        ("\\b(menu|navigation\\s*menu|nav\\s*menu)\\b", "menu"),
        ("\\b(dashboard|home|homepage)\\b", "dashboard"),
        ("\\b(logout|sign\\s*out|log\\s*out)\\s+button\\b", "logoutButton"),
        ("\\b(profile|user\\s*profile)\\s+link\\b", "profileLink"),
        ("\\b(settings|preferences)\\s+link\\b", "settingsLink"),
        ("\\b(first\\s*name|fname)\\s+field\\b", "firstName"),
        ("\\b(last\\s*name|lname|surname)\\s+field\\b", "lastName"),
        ("\\b(phone|phone\\s*number|mobile|mobile\\s*number)\\s+field\\b", "phone"),
        ("\\b(address)\\s+field\\b", "address"),
        ("\\b(city)\\s+field\\b", "city"),
        ("\\b(state|province)\\s+field\\b", "state"),
        ("\\b(zip|zipcode|postal\\s*code)\\s+field\\b", "zipCode"),
        ("\\b(country)\\s+field\\b", "country"),
        ("\\b(company|company\\s*name)\\s+field\\b", "company"),
        ("\\b(confirm\\s*password|confirm\\s*pwd)\\s+field\\b", "confirmPassword"),
        ("\\b(remember\\s*me|remember\\s*me\\s*checkbox)\\b", "rememberMe"),
        (
            "\\b(forgot\\s*password|forgot\\s*pwd|reset\\s*password)\\s+link\\b",
            "forgotPasswordLink",
        ),
    ]
    result = step_text
    for pattern, placeholder_name in placeholder_patterns:
        if re.search(pattern, step_lower):
            placeholder = f"[LOCATOR:{placeholder_name}]"
            if placeholder not in result:
                result = re.sub(
                    pattern + "(?=\\s|$|[^\\w])",
                    lambda m: f"{m.group(0)} {placeholder}",
                    result,
                    flags=re.IGNORECASE,
                    count=1,
                )
                break
    ui_action_patterns = [
        (
            "\\b(click|press|select)\\s+(on\\s*)?(the\\s*)?([a-z\\s]{2,20})\\s+(button|link|field|element)\\b",
            lambda m: f"{m.group(0)} [LOCATOR:{m.group(4).strip().replace(' ', '')}]",
        ),
        (
            "\\b(enter|input|type|fill)\\s+(in\\s*)?(the\\s*)?([a-z\\s]{2,20})\\s+field\\b",
            lambda m: f"{m.group(0)} [LOCATOR:{m.group(4).strip().replace(' ', '')}]",
        ),
        (
            "\\b(verify|check|validate|assert)\\s+(the\\s*)?([a-z\\s]{2,20})\\s+(field|element)\\b",
            lambda m: f"{m.group(0)} [LOCATOR:{m.group(3).strip().replace(' ', '')}]",
        ),
    ]
    for pattern, replacement_func in ui_action_patterns:
        matches = list(re.finditer(pattern, result, re.IGNORECASE))
        for match in reversed(matches):
            if "[LOCATOR:" not in match.group(0):
                replacement = replacement_func(match)
                result = result[: match.start()] + replacement + result[match.end() :]
                break
    return result


def is_gherkin_format(steps: List[str]) -> bool:
    if not steps:
        return False
    gherkin_keywords = ["given", "when", "then", "and", "but"]
    gherkin_count = 0
    for step in steps:
        first_word = step.strip().split(" ")[0].lower()
        if first_word in gherkin_keywords:
            gherkin_count += 1
    return gherkin_count >= len(steps) / 2


async def convert_to_gherkin(
    test_case: Dict, call_ai_func, get_config_func
) -> List[str]:
    try:
        steps = test_case.get("steps", [])
        name = test_case.get("name", "")
        description = test_case.get("description", "")
        expected = test_case.get("expected_results", [])
        prompt = (
            f"Convert the following test case into strict Gherkin format (Given/When/Then).\\nTest Case Name: {name}\\nDescription: {description}\\nSteps:\\n"
            + "\\n".join([f"- {s}" for s in steps])
            + "\\nExpected Results:\\n"
            + "\\n".join([f"- {e}" for e in expected])
            + "\\n\\nInstructions:\\n1. Return ONLY the Gherkin steps (Given ..., When ..., Then ...).\\n2. Do not include 'Feature:' or 'Scenario:' headers.\\n3. Ensure the logic flows correctly.\\n4. Use 'And' for continuation.\\n5. Do not add markdown or code blocks.\\n6. PRESERVE any [LOCATOR:...] placeholders exactly as they are.\\n"
        )
        (model_type, model_params) = get_config_func("test_case_generation")
        response = call_ai_func(
            prompt=prompt, model_type=model_type, max_retries=2, **model_params
        )
        content = ""
        if hasattr(response, "choices") and len(response.choices) > 0:
            content = response.choices[0].message.content
        else:
            content = str(response)
        gherkin_steps = [line.strip() for line in content.split("\\n") if line.strip()]
        gherkin_steps = [s for s in gherkin_steps if not s.startswith("```")]
        print(f"   ✅ Converted {len(gherkin_steps)} steps to Gherkin.", flush=True)
        return gherkin_steps
    except Exception as e:
        log.error(f"Error converting to Gherkin: {e}")
        print(f"   ❌ Error converting to Gherkin: {e}", flush=True)
        return []
