import re
import io
from docx import Document

def convert_word_to_testcases(file_buffer: bytes, file_name: str):
    document = Document(io.BytesIO(file_buffer))

    test_cases = []
    unique_id = 1

    current_step = None
    current_expected = None

    for para in document.paragraphs:
        text = para.text.strip()

        if not text:
            continue

        # Match step lines like: "1. Open the ecommerce application."
        step_match = re.match(r"^\d+\.\s*(.+?):?$", text, re.IGNORECASE)

        # Match expected result lines
        expected_match = re.match(r"^Expected Result:\s*(.+)", text, re.IGNORECASE)

        if step_match:
            current_step = step_match.group(1).strip()

        elif expected_match and current_step:
            current_expected = expected_match.group(1).strip()

            test_cases.append({
                "id": unique_id,
                "name": current_step,
                "Expected Result": current_expected
            })

            unique_id += 1
            current_step = None
            current_expected = None

    return test_cases