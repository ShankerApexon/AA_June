import io
import json
import os
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd
from docx import Document
from logger import putlog

log = putlog("ScriptGenerationUtils")


def _artifacts_base_dir() -> str:
    backend_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    return os.path.abspath(os.path.join(backend_dir, "generated_artifacts"))


def clear_stale_artifacts_under_project(project_path: str) -> None:
    base = os.path.join(_artifacts_base_dir(), project_path)
    if not os.path.isdir(base):
        return
    for name in os.listdir(base):
        full = os.path.join(base, name)
        try:
            if os.path.isdir(full):
                shutil.rmtree(full)
            else:
                os.remove(full)
        except OSError as e:
            log.warning(f"Could not remove stale artifact {full}: {e}")


def generate_script_folder(
    email: str, file_name: str, project_path: str
) -> Tuple[str, str]:
    user_name = email.split("@")[0] if "@" in email else email
    base_name = Path(file_name).stem
    new_name = base_name.replace(".docs", "")
    destination_folder = os.path.join("generated_artifacts", project_path, new_name)
    if not os.path.isabs(destination_folder):
        destination_folder = os.path.abspath(destination_folder)
    if os.path.exists(destination_folder):
        log.info(
            f"Repository already exists at '{destination_folder}'. Removing the existing folder...."
        )
        shutil.rmtree(destination_folder)
    os.makedirs(destination_folder, exist_ok=True)
    log.info(f"Created destination folder: {destination_folder}")
    return (destination_folder, new_name)


def create_folder(folder_path: str):
    try:
        os.makedirs(folder_path, exist_ok=True)
        log.info(f"Folder {folder_path} created successfully.")
    except Exception as e:
        log.error(f"Error creating folder {folder_path}: {e}")


def generate_folders(destination_folder: str) -> List[str]:
    return [
        os.path.join(destination_folder, "scenarios"),
        os.path.join(destination_folder, "steps"),
        os.path.join(destination_folder, "pages"),
        os.path.join(destination_folder, "resources"),
    ]


async def extract_information_from_document(file_buffer: bytes, file_name: str) -> Dict:
    text = ""
    try:
        if file_name.endswith(".docx"):
            try:
                doc = Document(io.BytesIO(file_buffer))
                paragraphs = []
                for paragraph in doc.paragraphs:
                    para_text = paragraph.text.strip()
                    if para_text:
                        paragraphs.append(para_text)
                text = "\n".join(paragraphs)
            except Exception as e:
                log.error(f"Error reading .docx file: {e}")
                raise ValueError(
                    f"Failed to read .docx file. The file may be corrupted or not a valid Word document. Error: {str(e)}"
                )
            if not text or len(text.strip()) < 10:
                raise ValueError(
                    "Document appears to be empty or contains no readable text"
                )
        elif file_name.endswith(".doc"):
            try:
                text = file_buffer.decode("utf-8", errors="ignore")
                if not text or len(text.strip()) < 10:
                    text = file_buffer.decode("latin-1", errors="ignore")
            except Exception:
                pass
            if not text or len(text.strip()) < 10:
                raise ValueError(
                    "Old .doc format (binary Word format) is not fully supported. Please save your document as .docx format (Word 2007 or later) and try again."
                )
        elif file_name.endswith((".xls", ".xlsx")):
            df = pd.read_excel(io.BytesIO(file_buffer), header=None)
            sheet_data = df.values.tolist()
            if len(sheet_data) > 1:
                first_step_row = sheet_data[0]
                first_step = "\n".join(
                    [str(cell) for cell in first_step_row if pd.notna(cell)]
                )
            second_step = ""
            if len(sheet_data) > 1:
                second_row = sheet_data[1]
                second_step = str(second_row[0]) if len(second_row) > 0 else ""
            headers = (
                [str(cell) for cell in sheet_data[1]] if len(sheet_data) > 1 else []
            )
            step_name_index = (
                headers.index(second_step) if second_step in headers else -1
            )
            if step_name_index == -1:
                raise ValueError(f"Required header {second_step} not found")
            is_row_same_as_headers = lambda row: all(
                (
                    str(row[i]) == headers[i] if i < len(row) else False
                    for i in range(len(headers))
                )
            )
            headers_printed = False
            for i in range(2, len(sheet_data)):
                row = sheet_data[i]
                row_str = [str(cell) if pd.notna(cell) else "" for cell in row]
                if any((cell for cell in row_str)) and (
                    not is_row_same_as_headers(row_str)
                ):
                    if not headers_printed:
                        headers_printed = True
                    for index, cell_value in enumerate(row_str):
                        if index == step_name_index:
                            text += f"{cell_value}\n"
                        elif headers_printed:
                            if index < len(headers):
                                text += f"{headers[index]}\n{cell_value}\n"
                    text += "\n"
            text = f"{first_step}\n\n{text}"
        elif file_name.endswith(".json"):
            json_string = file_buffer.decode("utf-8").strip()
            json_data = json.loads(json_string)
            text = json.dumps(json_data, indent=2)
        else:
            raise ValueError("Unsupported file type")
    except Exception as error:
        log.error(f"Error processing document: {error}")
        raise

    def get_last_match(text: str, regex: re.Pattern) -> Optional[str]:
        last_match = None
        for match in regex.finditer(text):
            last_match = match.group(1) if match.groups() else match.group(0)
        return last_match

    expect_regex = re.compile("Expected Outcome:\\s*(.*)", re.MULTILINE)
    expect_text = get_last_match(text, expect_regex)
    desc_regex = re.compile(
        "((?<=Description)|(?<=Description:))([\\s\\S]*?)((?=Steps)|(?=Step 1 :)(?=Step Description:))",
        re.MULTILINE,
    )
    desc_matches = desc_regex.findall(text)
    mod_desc_text = (
        "\n".join([match[1] for match in desc_matches]).strip()
        if desc_matches
        else None
    )
    match_regex = re.compile(
        '(User Story_(\\w+):)|(Test Case_\\S+:)|(\\"User Story_(\\w+)\\":)|(\\"Test Case_\\S+\\":)|(Test Step_\\S+:)|(Acceptance Criteria:)|(API Test Case:)|(TC_(\\w+))|(User Story[:\\s])|(Test Case[:\\s])|(^User Story\\s)|(^Test Case\\s)',
        re.MULTILINE | re.IGNORECASE,
    )
    search_keyword = [match.group(0).strip() for match in match_regex.finditer(text)]
    if search_keyword:
        unique_keywords = list(dict.fromkeys(search_keyword))
        escaped_keywords = [re.escape(kw.rstrip(":")) for kw in unique_keywords]
        regex_pattern = "|".join(escaped_keywords)
        end_keywords = escaped_keywords + [
            re.escape("User Story"),
            re.escape("Test Case"),
        ]
        end_pattern = "|".join(end_keywords)
        pattern = f"({regex_pattern})[\\s:]*[\\s\\S]*?(?=\\n(?:{end_pattern})|\\Z)"
        regex = re.compile(pattern, re.MULTILINE | re.IGNORECASE | re.DOTALL)
        matches = []
        for match in regex.finditer(text):
            matched_text = match.group(0).strip()
            if matched_text:
                matches.append(matched_text)
        if not matches and len(text) > 50:
            log.info(
                "No structured matches found, using entire document as single match"
            )
            matches = [text]
    elif len(text) > 50:
        log.info("No keywords found, using entire document as single match")
        matches = [text]
    else:
        matches = None
    return {
        "expectText": expect_text,
        "modDescText": mod_desc_text,
        "matches": matches,
        "text": text,
        "searchKeyword": search_keyword,
    }


def retrieving_name(
    new_name: str, content: str, text: str, single_user_story: str
) -> str:
    user_story_regex = re.compile("(User Story_(\\w+):)", re.IGNORECASE)
    user_story_matches = user_story_regex.findall(content)
    test_step_regex = re.compile("(Test Step_\\S+:)", re.IGNORECASE)
    test_step_matches = test_step_regex.findall(single_user_story)
    test_case_regex = re.compile("(TC_(\\w+))", re.IGNORECASE)
    test_case_matches = test_case_regex.findall(single_user_story)
    user_story_simple_regex = re.compile("(User Story[:\\s]+([^\\n:]+))", re.IGNORECASE)
    user_story_simple_matches = user_story_simple_regex.findall(single_user_story[:200])
    if user_story_matches:
        name_regex = re.compile("(?<=User Story_)([\\s\\S]*?)(?=:)", re.IGNORECASE)
        keyword = name_regex.findall(single_user_story)
        artifact_doc = "\n".join(keyword).strip() if keyword else new_name
    elif user_story_simple_matches:
        artifact_doc = (
            user_story_simple_matches[0][1].strip()
            if user_story_simple_matches[0][1].strip()
            else new_name
        )
    elif test_step_matches:
        test_step_name_regex = re.compile(
            "(?<=Test Step_)([\\s\\S]*?)(?=:)", re.IGNORECASE
        )
        test_step_name = test_step_name_regex.findall(single_user_story)
        artifact_doc = "\n".join(test_step_name).strip() if test_step_name else new_name
    elif test_case_matches:
        test_case_name_regex = re.compile("(?<=TC_)(\\S*)", re.IGNORECASE)
        test_case_name = test_case_name_regex.findall(single_user_story)
        artifact_doc = "\n".join(test_case_name).strip() if test_case_name else new_name
    else:
        split_new_name = new_name.split("_TestCase")
        artifact_doc = split_new_name[0] if split_new_name else new_name
        artifact_doc = (
            artifact_doc.replace("User Story", "").replace("user story", "").strip()
        )
        if not artifact_doc:
            artifact_doc = new_name
    return artifact_doc


def filtering_content(
    new_name: str, single_user_story: str, text: str, prompt: str
) -> Dict:
    user_story_count = []
    lines = [line for line in single_user_story.split("\n") if line.strip() != ""]
    if lines:
        user_content = lines[0]
        user_story_count.append(user_content)
    else:
        user_content = ""
        user_story_count.append("")
    artifact_doc = retrieving_name(new_name, user_content, text, single_user_story)
    user_story_description = "\n".join(lines[1:]).strip() if len(lines) > 1 else ""
    combined = f"{user_content}\n{user_story_description}"
    combined_regex = re.compile(
        "(User Story_(\\w+):)|((?=Steps)([\\s\\S]*?)(?<=Step Description:)|(?=Input Data:)([\\s\\S]*?)(?<=Step Description:)|(?=Input Data:)([\\s\\S]*))|(Test Step:)|(Acceptance Criteria:)|(NOTES:[\\s\\S]*)|(Test Step_(\\w+):)|(Test Case ID.*)|(Scenario Name.*)|(TC_(\\w+))",
        re.MULTILINE,
    )
    filtered_content = combined_regex.sub("", combined).strip()
    if not filtered_content or len(filtered_content) < 20:
        filtered_content = combined.strip()
    prompt_msg = f"{prompt}\n{filtered_content}"
    return {
        "userStoryCount": user_story_count,
        "artifactDoc": artifact_doc,
        "promptMsg": prompt_msg,
    }


def remove_extra_content(content: str, regex_pattern: str) -> str:
    pattern = re.compile(regex_pattern, re.MULTILINE)
    return pattern.sub("", content).strip()


def zip_and_send_folder(
    folder_path: str, zip_file_name: str, cleanup: bool = False
) -> bytes:
    if not os.path.exists(folder_path):
        log.error(f"Folder does not exist: {folder_path}")
        raise ValueError(f"Folder does not exist: {folder_path}")
    file_count = 0
    for root, dirs, files in os.walk(folder_path):
        file_count += len(files)
    if file_count == 0:
        log.error(f"Folder is empty: {folder_path}")
        raise ValueError(f"Folder is empty: {folder_path}. No files were generated.")
    log.info(f"Zipping folder: {folder_path} with {file_count} files")
    memory_file = io.BytesIO()
    try:
        with zipfile.ZipFile(
            memory_file, "w", zipfile.ZIP_DEFLATED, compresslevel=9
        ) as zipf:
            added_dirs = set()
            for root, dirs, files in os.walk(folder_path):
                for dir_name in dirs:
                    dir_path = os.path.join(root, dir_name)
                    arc_dir = os.path.relpath(dir_path, folder_path)
                    if arc_dir not in added_dirs:
                        arc_dir_with_slash = arc_dir + "/"
                        zipf.writestr(arc_dir_with_slash, "")
                        added_dirs.add(arc_dir)
                        log.debug(f"Added directory to ZIP: {arc_dir_with_slash}")
                for file in files:
                    file_path = os.path.join(root, file)
                    if os.path.isfile(file_path):
                        arc_name = os.path.relpath(file_path, folder_path)
                        zipf.write(file_path, arc_name)
                        log.debug(f"Added to ZIP: {arc_name}")
        memory_file.seek(0)
        zip_size = len(memory_file.read())
        memory_file.seek(0)
        if zip_size == 0:
            log.error("Generated ZIP file is empty")
            raise ValueError("Generated ZIP file is empty")
        log.info(f"ZIP file created successfully: {zip_size} bytes")
        if cleanup:
            try:
                shutil.rmtree(folder_path)
                log.info(f"Cleaned up folder after zipping: {folder_path}")
            except Exception as e:
                log.warning(f"Failed to cleanup folder {folder_path}: {e}")
        return memory_file.read()
    except zipfile.BadZipFile as e:
        log.error(f"Error creating ZIP file: {e}")
        raise ValueError(f"Failed to create valid ZIP file: {e}")
    except Exception as e:
        log.error(f"Error zipping folder: {e}")
        raise
