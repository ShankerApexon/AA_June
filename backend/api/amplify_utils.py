"""
Amplify Test Cases Utility Module

This module contains all functions related to the "Amplify Test Cases" / "More Test Cases"
functionality. It is intentionally separated from app_utils.py to:
1. Prevent errors in Amplify from affecting core Paste/Upload requirements flow
2. Make the codebase more maintainable
3. Allow independent testing and updates

Functions included:
- Optimizer_US_TC: Main optimizer function
- add_comprehensive_test_cases: Add missing test cases based on acceptance criteria
- add_edge_test_cases: Add edge case test cases
- add_accessibility_test_cases: Add accessibility test cases
- analyze_acceptance_criteria_coverage: Analyze which criteria are covered
- generate_edge_case_test_cases: Generate edge case test cases
- generate_accessibility_test_cases: Generate accessibility test cases
- Helper functions for test case generation
"""

import json
import re
from logger import putlog

log = putlog("AmplifyUtils")


def get_next_test_case_id_state(existing_test_cases, user_story_id):
    if not existing_test_cases:
        if user_story_id:
            clean_id = str(user_story_id).strip()
            if re.match("^\\d+$", clean_id):
                return (1, f"TC_US_{clean_id}", "1")
            else:
                clean_id = re.sub("[^a-zA-Z0-9]", "_", clean_id)
                return (1, f"TC_{clean_id}", None)
        return (1, None, None)
    prefix = None
    suffix = None
    max_seq = 0
    seq_pattern = re.compile("(\\d+)")
    for tc in existing_test_cases:
        tc_id = str(tc.get("test_case_id", ""))
        if not tc_id:
            continue
        numbers = seq_pattern.findall(tc_id)
        if numbers:
            for num in numbers:
                seq = int(num)
                if seq > max_seq:
                    max_seq = seq
        if "_" in tc_id:
            parts = tc_id.rsplit("_", 2)
            if len(parts) >= 2:
                if re.match("^\\d+$", parts[-1]):
                    potential_prefix = "_".join(parts[:-1])
                    if not prefix or len(potential_prefix) > len(prefix):
                        prefix = potential_prefix
                    if len(parts) >= 3 and re.match("^\\d+$", parts[-2]):
                        suffix = parts[-1]
                        prefix = "_".join(parts[:-2])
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


def analyze_acceptance_criteria_coverage(existing_test_cases, acceptance_criteria):
    covered_criteria = set()

    def extract_key_terms(text):
        stop_words = {
            "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for",
            "of", "with", "by", "from", "as", "is", "are", "was", "were", "be",
            "been", "being", "have", "has", "had", "do", "does", "did", "will",
            "would", "should", "could", "may", "might", "must", "can", "this",
            "that", "these", "those", "it", "its", "they", "them", "their",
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
    prompt = f"""
Generate {batch_size} comprehensive test cases to cover the following missing acceptance criteria:

User Story: {user_story_desc}
{context_section}
Missing Acceptance Criteria:
{chr(10).join([f'- {criteria}' for criteria in missing_criteria])}

Existing Test Cases (for reference):
{existing_summary}

Requirements:
1. Each test case must directly address one or more missing acceptance criteria
2. Include a mix of positive, negative, and edge case scenarios
3. Ensure comprehensive coverage of all missing criteria
4. Test cases should be specific and actionable
5. Include proper test steps, expected results, and preconditions

Generate test cases in the following JSON format:
{{
    "test_cases": [
        {{
            "test_case_title": "Specific test case title",
            "test_case_description": "Detailed description",
            "test_priority": "High/Medium/Low",
            "test_tag": "smoke/sanity/regression",
            "test_type": "Functional/Security/Performance",
            "sub_type": "positive/negative/edge",
            "preconditions": ["Precondition 1", "Precondition 2"],
            "test_data": {{}},
            "test_steps": {{
                "plain_english": ["Step 1", "Step 2", "Step 3"],
                "bdd": ["Given precondition", "When action", "Then expected result"]
            }},
            "expected_result": "Expected outcome",
            "actual_result": "",
            "status": "Pending"
        }}
    ]
}}

Focus on creating test cases that will ensure complete coverage of the missing acceptance criteria.
"""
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
        from api.app_utils import call_openai_with_retry
        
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
            try:
                from utilities.jsonHelper import extract_json_from_text
                result = extract_json_from_text(content)
                test_cases = result.get("test_cases", [])
                return test_cases[: max(10, batch_size)]
            except Exception as parse_error:
                log.warning(f"Failed to parse criteria JSON with robust parser: {parse_error}")
                # Fall back to simple regex
                json_match = re.search("\\{.*\\}", content, re.DOTALL)
                if json_match:
                    result = json.loads(json_match.group())
                    test_cases = result.get("test_cases", [])
                    return test_cases[: max(10, batch_size)]
        return []
    except Exception as e:
        log.error(f"Error generating test cases for criteria: {e}")
        return []


def generate_edge_case_test_cases(
    user_story_id, user_story_desc, existing_test_cases, count, additional_context=""
):
    try:
        from api.app_utils import call_openai_with_retry
        
        if not isinstance(user_story_desc, str):
            user_story_desc = (
                str(user_story_desc) if user_story_desc is not None else ""
            )
        context_section = ""
        if additional_context:
            context_section = f"\nAdditional Context:\n{additional_context}\n"
        prompt = f"""
Generate {count} edge case test cases for the following user story:

User Story: {user_story_desc}
{context_section}
Focus on:
- Boundary conditions
- Invalid inputs
- System limits
- Concurrent operations
- Performance edge cases
- Data validation edge cases

Generate in JSON format with "test_cases" array containing test case objects.
"""
        response = call_openai_with_retry(prompt)
        if response and hasattr(response, "choices") and response.choices:
            content = response.choices[0].message.content
            try:
                from utilities.jsonHelper import extract_json_from_text
                result = extract_json_from_text(content)
                test_cases = result.get("test_cases", [])
                return test_cases[: max(1, count)]
            except Exception as parse_error:
                log.warning(f"Failed to parse edge case JSON with robust parser: {parse_error}")
                # Fall back to simple regex
                json_match = re.search("\\{.*\\}", content, re.DOTALL)
                if json_match:
                    result = json.loads(json_match.group())
                    test_cases = result.get("test_cases", [])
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
        from api.app_utils import call_openai_with_retry, load_json_as_text
        
        template_path = "templates/test_case_temp_new.json"
        template = load_json_as_text(template_path)
        context_section = ""
        if context_content:
            context_section = f"\nAdditional Context:\n{context_content}\n"
        prompt = f"""
Generate 3-5 accessibility test cases for the following user story, focusing on WCAG 2.1 AA compliance.

User Story: {user_story_desc}
Acceptance Criteria: {acceptance_criteria}
{context_section}
Focus on:
1. Keyboard navigation
2. Screen reader compatibility (ARIA labels)
3. Color contrast and visual accessibility
4. Form validation and error identification
5. Responsive design accessibility

Use this template:
{template}

Return valid JSON with "test_cases" array.
"""
        response = call_openai_with_retry(prompt)
        if response and hasattr(response, "choices") and response.choices:
            content = response.choices[0].message.content
            try:
                from utilities.jsonHelper import extract_json_from_text
                result = extract_json_from_text(content)
            except Exception as parse_error:
                log.warning(f"Failed to parse accessibility JSON with robust parser: {parse_error}")
                # Fall back to simple regex
                json_match = re.search("\\{.*\\}", content, re.DOTALL)
                if json_match:
                    result = json.loads(json_match.group())
                else:
                    return []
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
    try:
        from api.app_utils import validate_and_fix_test_case_structure
    except ImportError:
        log.error("Failed to import validate_and_fix_test_case_structure")
        return (json_data, [])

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
            # Validate and fix structure first
            tc = validate_and_fix_test_case_structure(tc, user_story_id, next_seq)
            
            # Ensure sub_type is Edge Case
            tc["sub_type"] = "Edge Case"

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
        try:
            from api.app_utils import validate_and_fix_test_case_structure
        except ImportError:
            log.error("Failed to import validate_and_fix_test_case_structure")
            # Continue but with potential risk of malformed cases
            pass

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
                    # Validate and fix structure first (if import succeeded)
                    if 'validate_and_fix_test_case_structure' in locals():
                        tc = validate_and_fix_test_case_structure(tc, user_story_id, next_seq)
                    
                    # Apply accessibility specific overrides
                    tc["test_type"] = "Functional"
                    tc["sub_type"] = "Positive"
                    tc["test_tag"] = "accessibility"
                    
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


def Optimizer_US_TC(json_data, additional_context="", domain=None, test_config=None):
    log.info(f"Optimizer_US_TC called. Domain: {domain}, Config: {test_config}")
    
    try:
        from api.app_utils import (
            process_context_urls,
            load_json_as_text,
            call_openai_with_retry,
            validate_and_fix_test_case_structure,
            normalize_and_match_test_type,
        )
    except ImportError as e:
        log.error(f"Failed to import required functions from app_utils: {e}")
        return (json_data, [], [], [])
    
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
                    
                    # Rotate types/subtypes for this batch to ensure distribution
                    batch_types = selected_types # Use all types for variety in each batch
                    batch_sub_types = selected_sub_types # Use all sub-types
                    
                    amplify_test_config = {
                        "num_test_cases": current_batch_size,
                        "types": batch_types,
                        "sub_types": batch_sub_types,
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
                        content = response.choices[0].message.content
                        try:
                            # Use robust JSON extraction from jsonHelper
                            from utilities.jsonHelper import extract_json_from_text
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
                            log.error(f"[MORE TEST CASES] Batch {batch_idx + 1} JSON parsing error: {je}")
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


def Fetch_User_Story(user_story_id):
    log.info(f"Fetching user story: {user_story_id}")
    try:
        import os
        import glob
        
        backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        jsonfiles_dir = os.path.join(backend_dir, "jsonfiles")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        
        search_pattern = f"*{user_story_id}*"
        
        for directory in [test_cases_dir, user_stories_dir]:
            if os.path.exists(directory):
                pattern = os.path.join(directory, search_pattern)
                matching_files = glob.glob(pattern)
                for file_path in matching_files:
                    if file_path.endswith('.json'):
                        with open(file_path, 'r', encoding='utf-8') as f:
                            data = json.load(f)
                            if data:
                                log.info(f"Found user story data in: {file_path}")
                                return (data, None)
        
        log.warning(f"No data found for user story ID: {user_story_id}")
        return (None, f"No data found for user story ID: {user_story_id}")
    except Exception as e:
        log.error(f"Error fetching user story: {e}")
        return (None, str(e))


def Save_JSON_And_Update_Vector(json_data, user_story_id, additional_context=""):
    log.info(f"Saving optimized data for user story: {user_story_id}")
    try:
        import os
        
        backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        jsonfiles_dir = os.path.join(backend_dir, "jsonfiles")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        os.makedirs(test_cases_dir, exist_ok=True)
        
        file_path = os.path.join(test_cases_dir, f"{user_story_id}_final_testcases_output.json")
        
        with open(file_path, 'w', encoding='utf-8') as f:
            json.dump(json_data, f, indent=2, ensure_ascii=False)
        
        log.info(f"Saved optimized data to: {file_path}")
        
        sheets = None
        try:
            from api.app_utils import export
            sheets = export(file_path)
        except Exception as export_error:
            log.warning(f"Failed to export sheets: {export_error}")
        
        return (file_path, sheets)
    except Exception as e:
        log.error(f"Error saving JSON and updating vector: {e}")
        return (None, None)
