import re
from pathlib import Path
from typing import Any, Dict, List

from docx import Document

from services.playwright_docx_flow.utils.pw_logger import get_logger

log = get_logger("DocxParser")


def parse_docx(file_path: str) -> List[Dict[str, Any]]:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(f"Docx file not found: {file_path}")
    if path.suffix.lower() not in (".docx", ".doc"):
        raise ValueError(f"Unsupported file format: {path.suffix}")

    doc = Document(str(path))

    if doc.tables:
        return _parse_table_format(doc)
    return _parse_paragraph_format(doc)


def _parse_table_format(doc: Document) -> List[Dict[str, Any]]:
    test_cases: List[Dict[str, Any]] = []

    for table in doc.tables:
        headers = [cell.text.strip().lower() for cell in table.rows[0].cells]

        for row_idx in range(1, len(table.rows)):
            row_data = {
                headers[i]: table.rows[row_idx].cells[i].text.strip()
                for i in range(len(headers))
                if i < len(table.rows[row_idx].cells)
            }

            test_case = _normalize_table_row(row_data, len(test_cases) + 1)
            if test_case.get("title") or test_case.get("steps"):
                test_cases.append(test_case)

    log.info(f"Parsed {len(test_cases)} test cases from table format")
    return test_cases


def _normalize_table_row(
    row: Dict[str, str], index: int
) -> Dict[str, Any]:
    field_map = {
        "test_case_id": ["test case id", "tc id", "id", "test id", "testcaseid"],
        "title": ["title", "test case", "name", "test name", "description", "test case title"],
        "preconditions": ["preconditions", "precondition", "pre-conditions", "prerequisites"],
        "steps": ["steps", "test steps", "actions", "procedure"],
        "expected_results": ["expected results", "expected result", "expected", "expected outcome"],
    }

    result: Dict[str, Any] = {}
    for key, aliases in field_map.items():
        for alias in aliases:
            if alias in row:
                result[key] = row[alias]
                break

    if "test_case_id" not in result:
        result["test_case_id"] = f"TC_{index:03d}"

    if "steps" in result and isinstance(result["steps"], str):
        result["steps"] = _split_steps(result["steps"])

    return result


def _parse_paragraph_format(doc: Document) -> List[Dict[str, Any]]:
    paragraphs = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    test_cases: List[Dict[str, Any]] = []
    current_case: Dict[str, Any] = {}
    current_steps: List[Dict[str, Any]] = []
    step_pattern = re.compile(r"^(\d+)\.\s+(.+)")
    expected_pattern = re.compile(r"^Expected\s*Result\s*:\s*(.+)", re.IGNORECASE)

    for para in paragraphs:
        if para.lower().startswith("test case") or para.lower().startswith("test_case"):
            if current_case:
                current_case["steps"] = current_steps
                test_cases.append(current_case)

            title = para
            for prefix in ["Test Case_", "Test Case ", "Test_Case_", "TestCase_"]:
                if para.startswith(prefix):
                    title = para[len(prefix):]
                    break

            current_case = {
                "test_case_id": f"TC_{len(test_cases) + 1:03d}",
                "title": title.replace("_", " ").strip(),
                "preconditions": "",
                "expected_results": "",
            }
            current_steps = []
            continue

        step_match = step_pattern.match(para)
        if step_match:
            step_num = int(step_match.group(1))
            action = step_match.group(2).strip()
            current_steps.append({
                "step_number": step_num,
                "action": action,
                "expected_result": "",
            })
            continue

        expected_match = expected_pattern.match(para)
        if expected_match:
            expected_text = expected_match.group(1).strip()
            if current_steps:
                current_steps[-1]["expected_result"] = expected_text
            if current_case:
                existing = current_case.get("expected_results", "")
                if existing:
                    current_case["expected_results"] = f"{existing}; {expected_text}"
                else:
                    current_case["expected_results"] = expected_text
            continue

        if current_steps:
            last_step = current_steps[-1]
            last_step["action"] = f"{last_step['action']} {para}"

    if current_case:
        current_case["steps"] = current_steps
        test_cases.append(current_case)

    if not test_cases and paragraphs:
        test_cases.append({
            "test_case_id": "TC_001",
            "title": paragraphs[0].replace("_", " ").strip(),
            "preconditions": "",
            "steps": _split_steps("\n".join(paragraphs[1:])),
            "expected_results": "",
        })

    log.info(f"Parsed {len(test_cases)} test cases from paragraph format")
    return test_cases


def _split_steps(steps_text: str) -> List[Dict[str, Any]]:
    step_pattern = re.compile(r"(\d+)\.\s+(.+?)(?=\d+\.\s|\Z)", re.DOTALL)
    matches = step_pattern.findall(steps_text)

    if matches:
        return [
            {
                "step_number": int(num),
                "action": action.strip(),
                "expected_result": "",
            }
            for num, action in matches
        ]

    lines = [line.strip() for line in steps_text.split("\n") if line.strip()]
    return [
        {
            "step_number": i + 1,
            "action": line,
            "expected_result": "",
        }
        for i, line in enumerate(lines)
    ]
