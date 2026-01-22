import json
import logging
import re
from typing import Dict


def validate_and_save_json(
    input_data: Dict[str, any], output_file: str = "final_testcase_output.json"
) -> str:
    try:
        if not isinstance(input_data, dict):
            raise ValueError("Invalid input type. Expected a dictionary.")
        formatted_json = json.dumps(input_data, indent=4)
        with open(output_file, "w", encoding="utf-8") as file:
            file.write(formatted_json)
        logging.info(f"JSON input validated and saved to {output_file}.")
        return formatted_json
    except Exception as e:
        logging.error(f"Error saving JSON: {e}")
        raise


def repair_truncated_json(json_str: str) -> str:
    if not json_str:
        return json_str
    
    repaired = json_str.rstrip()
    
    repaired = re.sub(r',\s*$', '', repaired)
    repaired = re.sub(r',(\s*[}\]])', r'\1', repaired)
    
    quote_count = repaired.count('"') - repaired.count('\\"')
    if quote_count % 2 != 0:
        last_good_idx = len(repaired)
        for i in range(len(repaired) - 1, -1, -1):
            if repaired[i] == '"' and (i == 0 or repaired[i-1] != '\\'):
                after = repaired[i+1:].lstrip() if i+1 < len(repaired) else ''
                if after and after[0] in ':,}]':
                    last_good_idx = i + 1
                    break
        if last_good_idx < len(repaired):
            repaired = repaired[:last_good_idx]
    
    test_cases_match = re.search(r'"test_cases"\s*:\s*\[', repaired)
    if test_cases_match:
        array_start = test_cases_match.end()
        
        complete_objects = []
        brace_count = 0
        obj_start = -1
        in_string = False
        escape_next = False
        
        for i in range(array_start, len(repaired)):
            char = repaired[i]
            
            if escape_next:
                escape_next = False
                continue
            if char == '\\':
                escape_next = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
                
            if char == '{':
                if brace_count == 0:
                    obj_start = i
                brace_count += 1
            elif char == '}':
                brace_count -= 1
                if brace_count == 0 and obj_start != -1:
                    complete_objects.append((obj_start, i + 1))
                    obj_start = -1
        
        if complete_objects:
            last_obj_end = complete_objects[-1][1]
            prefix = repaired[:array_start]
            objects_text = repaired[array_start:last_obj_end]
            
            open_brackets = prefix.count('[') - prefix.count(']')
            open_braces = prefix.count('{') - prefix.count('}')
            
            objects_in_array = objects_text.count('{') - objects_text.count('}')
            open_braces += objects_in_array
            
            suffix = ''
            if open_brackets > 0:
                suffix += ']' * open_brackets
            if open_braces > 0:
                suffix += '}' * open_braces
            
            repaired = prefix + objects_text + suffix
    
    open_braces = repaired.count('{') - repaired.count('}')
    open_brackets = repaired.count('[') - repaired.count(']')
    
    repaired = repaired.rstrip()
    repaired = re.sub(r',\s*$', '', repaired)
    
    if open_brackets > 0:
        repaired += ']' * open_brackets
    if open_braces > 0:
        repaired += '}' * open_braces
    
    return repaired


def extract_json_from_text(input_text: str) -> Dict:
    if not input_text:
        raise ValueError("Input text is empty")
        
    try:
        code_block_match = re.search(
            r"```(?:json)?\s*(\{.*?\})\s*```", input_text, re.DOTALL
        )
        if code_block_match:
            json_data = code_block_match.group(1)
            try:
                return json.loads(json_data)
            except json.JSONDecodeError:
                repaired = repair_truncated_json(json_data)
                return json.loads(repaired)
        
        json_objects = []
        brace_count = 0
        start_pos = -1
        in_string = False
        escape_next = False
        
        for i, char in enumerate(input_text):
            if escape_next:
                escape_next = False
                continue
            if char == '\\':
                escape_next = True
                continue
            if char == '"':
                in_string = not in_string
                continue
            if in_string:
                continue
                
            if char == "{":
                if brace_count == 0:
                    start_pos = i
                brace_count += 1
            elif char == "}":
                brace_count -= 1
                if brace_count == 0 and start_pos != -1:
                    json_objects.append(input_text[start_pos : i + 1])
                    start_pos = -1
        
        if json_objects:
            json_objects.sort(key=len, reverse=True)
            for json_str in json_objects:
                try:
                    return json.loads(json_str)
                except json.JSONDecodeError:
                    try:
                        repaired = repair_truncated_json(json_str)
                        return json.loads(repaired)
                    except:
                        continue
        
        json_match = re.search(r"\{.*", input_text, re.DOTALL)
        if json_match:
            json_data = json_match.group(0)
            
            repair_attempts = [
                lambda x: x,
                repair_truncated_json,
                lambda x: re.sub(r",(\s*[}\]])", r"\1", x),
            ]
            
            for repair_fn in repair_attempts:
                try:
                    repaired = repair_fn(json_data)
                    result = json.loads(repaired)
                    logging.info(f"Successfully parsed JSON after repair")
                    return result
                except (json.JSONDecodeError, Exception):
                    continue
            
            test_cases_match = re.search(r'"test_cases"\s*:\s*\[(.*)', json_data, re.DOTALL)
            if test_cases_match:
                array_content = test_cases_match.group(1)
                complete_cases = []
                brace_count = 0
                case_start = -1
                in_str = False
                esc = False
                
                for i, char in enumerate(array_content):
                    if esc:
                        esc = False
                        continue
                    if char == '\\':
                        esc = True
                        continue
                    if char == '"':
                        in_str = not in_str
                        continue
                    if in_str:
                        continue
                    
                    if char == '{':
                        if brace_count == 0:
                            case_start = i
                        brace_count += 1
                    elif char == '}':
                        brace_count -= 1
                        if brace_count == 0 and case_start != -1:
                            case_json = array_content[case_start:i+1]
                            try:
                                case_obj = json.loads(case_json)
                                complete_cases.append(case_obj)
                            except:
                                pass
                            case_start = -1
                
                if complete_cases:
                    logging.info(f"Recovered {len(complete_cases)} test cases from truncated JSON")
                    return {"test_cases": complete_cases}
            
            raise ValueError(f"Could not parse or repair JSON")
        else:
            raise ValueError("No JSON object found in the input text.")
            
    except json.JSONDecodeError as e:
        try:
            json_match = re.search(r"\{.*", input_text, re.DOTALL)
            if json_match:
                repaired = repair_truncated_json(json_match.group(0))
                return json.loads(repaired)
        except:
            pass
        raise ValueError(f"Error decoding JSON: {e}")
    except Exception as e:
        raise ValueError(f"Unexpected error extracting JSON: {e}")


def load_json_as_text(file_path):
    logging.info("Started: load_json_as_text")
    try:
        with open(file_path, "r") as file:
            data = json.load(file)
            json_as_text = json.dumps(data, indent=4)
            logging.info("Completed: load_json_as_text")
            return json_as_text
    except FileNotFoundError:
        logging.error("Error: File not found.")
        return "Error: File not found."
    except json.JSONDecodeError:
        logging.error("Error: Failed to decode JSON.")
        return "Error: Failed to decode JSON."
    except Exception as e:
        logging.error(f"Unexpected error: {e}")
        return f"Unexpected error: {e}"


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
