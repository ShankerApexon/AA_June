import io
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Any
from uuid import uuid4
from fastapi import HTTPException
from pydantic import BaseModel


import pandas as pd
from api.app_utils import *
from api.amplify_utils import (
    Optimizer_US_TC,
    Fetch_User_Story,
    Save_JSON_And_Update_Vector,
    add_comprehensive_test_cases,
    add_edge_test_cases,
    add_accessibility_test_cases,
)
from connectors.jira_connector import *
from fastapi import (
    APIRouter,
    Body,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import JSONResponse
from logger import log_frontend_message, putlog, is_logging_enabled, set_logging_enabled
from models.base import *
from pydantic import BaseModel
from services.metrics_service import track_test_case_generation, track_script_generation
from utils.cache import clear_pattern, get as cache_get, set as cache_set
from utils.jwt_auth import create_token, verify_token
from fastapi import APIRouter, HTTPException
 


sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
router = APIRouter(prefix="/api", tags=["React API"])
react_compat_router = APIRouter(prefix="/api/react", tags=["React Compat API"])
legacy_router = APIRouter(tags=["Legacy API"])
legacy_log = putlog("MainExecutor")
sessions = {}


def get_active_jira_config():
    try:
        from utils.jira_config_manager import JiraConfigManager
        manager = JiraConfigManager()
        active_instance = manager.get_active_instance()
        if active_instance:
            config = active_instance.get("config", {})
            return {
                "jira_url": config.get("JiraUrl", ""),
                "username": config.get("Username", ""),
                "jira_api_token": config.get("Jira_API_Token", ""),
            }
    except Exception as e:
        legacy_log.warning(f"Failed to get active Jira config: {e}")
    return {
        "jira_url": "",
        "username": "",
        "jira_api_token": "",
    }


def get_auth_system():
    try:
        from auth_system import AuthSystem

        return AuthSystem()
    except ImportError as e:
        log = putlog("AuthSystem")
        log.error(f"Failed to import AuthSystem: {e}")
        raise HTTPException(
            status_code=500, detail="Authentication system not available"
        )


def create_test_config_from_preset(
    preset: str,
    testCasesCount: str = None,
    test_types: str = None,
    sub_types: str = None,
):
    preset_configs = {
        "basic": {
            "num_test_cases": 5,
            "types": "Functional",
            "sub_types": "Positive, Negative",
        },
        "standard": {
            "num_test_cases": 10,
            "types": "Functional, UI/UX",
            "sub_types": "Positive, Negative, Edge Case",
        },
        "comprehensive": {
            "num_test_cases": 20,
            "types": "Functional, UI/UX, API",
            "sub_types": "Positive, Negative, Edge Case, Boundary",
        },
    }
    num_test_cases = (
        int(testCasesCount)
        if testCasesCount
        else preset_configs.get(preset, preset_configs["basic"])["num_test_cases"]
    )
    if preset == "custom" or (preset == "basic" and (test_types or sub_types)):
        types = test_types if test_types else preset_configs["basic"]["types"]
        sub_types_value = (
            sub_types if sub_types else preset_configs["basic"]["sub_types"]
        )
    else:
        types = preset_configs.get(preset, preset_configs["basic"])["types"]
        sub_types_value = preset_configs.get(preset, preset_configs["basic"])[
            "sub_types"
        ]
    return {
        "num_test_cases": num_test_cases,
        "preset": preset,
        "types": types,
        "sub_types": sub_types_value,
    }


def get_current_username(request: Request) -> str:
    try:
        session_id = request.cookies.get("session_id") or request.headers.get("X-Session-ID")
        if session_id and session_id in sessions:
            session = sessions[session_id]
            if session.get("authenticated"):
                return session.get("username", "Anonymous")
    except Exception:
        pass
    return "Anonymous"


async def process_images_from_pdf(
    content: bytes,
    image_stories: list,
    log,
    context_content: str = "",
    max_test_cases: int = 5,
    test_config: dict = None,
):
    try:
        import json
        import os

        from api.app_utils import (
            create_vector_azure_ada,
            export,
            extract_images_from_pdf,
            fetch_user_story_id,
            format_test_cases_only,
            format_user_stories,
            generate_test_case_from_user_story,
            load_json_as_text,
            parse_image_requirements_text,
            parse_image_with_azure,
            update_user_story_ids,
            validate_and_save_json,
        )

        extracted_images = extract_images_from_pdf(content)
        if not extracted_images:
            return
        log.info(f"Extracted {len(extracted_images)} images from PDF")
        all_user_stories = []
        all_test_cases = []
        unique_ids = []
        formatted_user_stories_list = []
        formatted_test_cases_list = []
        sheets_dict = {}
        processed_count = 0
        for idx, img_bytes in enumerate(extracted_images, start=1):
            if processed_count >= max_test_cases:
                log.info(
                    f"Reached maximum test case limit ({max_test_cases}), stopping image processing"
                )
                break
            try:
                log.info(
                    f"Processing PDF image {idx}/{len(extracted_images)} (limit: {max_test_cases})"
                )
                result = parse_image_with_azure(img_bytes, context_content)
                user_story_format = load_json_as_text(
                    "templates/user_story_template.json"
                )
                user_story_data = parse_image_requirements_text(
                    json.dumps(result), context_content, user_story_format
                )
                if (
                    not isinstance(user_story_data, dict)
                    or "user_stories" not in user_story_data
                ):
                    log.warning(f"Invalid user story for PDF image {idx}, skipping.")
                    continue
                all_criteria = []
                base_story = None
                for story in user_story_data["user_stories"]:
                    if "acceptance_criteria" in story:
                        all_criteria.extend(story["acceptance_criteria"])
                    if not base_story:
                        base_story = story
                if not base_story:
                    log.warning(
                        f"No valid base user story for PDF image {idx}. Skipping."
                    )
                    continue
                base_story["acceptance_criteria"] = list(set(all_criteria))
                single_image_story = {"user_stories": [base_story]}
                single_image_story = update_user_story_ids(single_image_story)
                test_case = generate_test_case_from_user_story(
                    single_image_story,
                    context_content,
                    None,
                    None,
                    test_config,
                    apply_preset_per_story=True,
                )
                unique_id = fetch_user_story_id(test_case)
                if not unique_id:
                    log.warning(f"Failed to generate unique ID for PDF image {idx}")
                    continue
                jsonfiles_dir = os.path.join(
                    os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
                )
                user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
                test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
                os.makedirs(user_stories_dir, exist_ok=True)
                os.makedirs(test_cases_dir, exist_ok=True)
                user_story_path = os.path.join(
                    user_stories_dir, f"{unique_id}_user_story.json"
                )
                test_case_path = os.path.join(
                    test_cases_dir, f"{unique_id}_final_testcases_output.json"
                )
                validate_and_save_json(single_image_story, output_file=user_story_path)
                validate_and_save_json(test_case, output_file=test_case_path)
                formatted_user_story = format_user_stories(single_image_story)
                formatted_test_case = format_test_cases_only(test_case)
                formatted_user_stories_list.append(formatted_user_story)
                formatted_test_cases_list.append(formatted_test_case)
                create_vector_azure_ada(unique_id, context_content=context_content)
                sheets = export(test_case_path)
                sheets_dict[unique_id] = sheets or {}
                with open(user_story_path, "r") as file:
                    user_story_json = json.load(file)
                with open(test_case_path, "r") as file:
                    test_case_json = json.load(file)
                all_user_stories.append(user_story_json)
                all_test_cases.append(test_case_json)
                unique_ids.append(unique_id)
                processed_count += 1
                log.info(
                    f"Processed PDF image {idx} with {len(all_criteria)} acceptance criteria. ({processed_count}/{max_test_cases})"
                )
            except Exception as img_error:
                log.warning(f"Error processing PDF image {idx}: {img_error}")
                continue
        if formatted_user_stories_list:
            for story_text in formatted_user_stories_list:
                image_stories.append(story_text)
        return {
            "all_user_stories": all_user_stories,
            "all_test_cases": all_test_cases,
            "unique_ids": unique_ids,
            "formatted_user_stories_list": formatted_user_stories_list,
            "formatted_test_cases_list": formatted_test_cases_list,
            "sheets_dict": sheets_dict,
            "processed_count": processed_count,
        }
    except Exception as e:
        log.error(f"Error processing PDF images: {e}")
        return None


async def process_images_from_docx(
    content: bytes,
    image_stories: list,
    log,
    context_content: str = "",
    max_test_cases: int = 5,
    test_config: dict = None,
):
    try:
        import json
        import os

        from api.app_utils import (
            create_vector_azure_ada,
            export,
            extract_images_from_docx,
            fetch_user_story_id,
            format_test_cases_only,
            format_user_stories,
            generate_test_case_from_user_story,
            load_json_as_text,
            parse_image_requirements_text,
            parse_image_with_azure,
            update_user_story_ids,
            validate_and_save_json,
        )

        extracted_images = extract_images_from_docx(content)
        if not extracted_images:
            log.info("No images found in DOCX file")
            return
        log.info(f"Extracted {len(extracted_images)} images from DOCX")
        all_user_stories = []
        all_test_cases = []
        unique_ids = []
        formatted_user_stories_list = []
        formatted_test_cases_list = []
        sheets_dict = {}
        processed_count = 0
        for idx, img_bytes in enumerate(extracted_images, start=1):
            try:
                log.info(f"Processing DOCX image {idx}/{len(extracted_images)}")
                result = parse_image_with_azure(img_bytes, context_content)
                user_story_format = load_json_as_text(
                    "templates/user_story_template.json"
                )
                user_story_data = parse_image_requirements_text(
                    json.dumps(result), context_content, user_story_format
                )
                if (
                    not isinstance(user_story_data, dict)
                    or "user_stories" not in user_story_data
                ):
                    log.warning(f"Invalid user story for DOCX image {idx}, skipping.")
                    continue
                all_criteria = []
                base_story = None
                for story in user_story_data["user_stories"]:
                    if "acceptance_criteria" in story:
                        all_criteria.extend(story["acceptance_criteria"])
                    if not base_story:
                        base_story = story
                if not base_story:
                    log.warning(
                        f"No valid base user story for DOCX image {idx}. Skipping."
                    )
                    continue
                base_story["acceptance_criteria"] = list(set(all_criteria))
                single_image_story = {"user_stories": [base_story]}
                single_image_story = update_user_story_ids(single_image_story)
                test_case = generate_test_case_from_user_story(
                    single_image_story,
                    context_content,
                    None,
                    None,
                    test_config,
                    apply_preset_per_story=True,
                )
                unique_id = fetch_user_story_id(test_case)
                if not unique_id:
                    log.warning(f"Failed to generate unique ID for DOCX image {idx}")
                    continue
                jsonfiles_dir = os.path.join(
                    os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
                )
                user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
                test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
                os.makedirs(user_stories_dir, exist_ok=True)
                os.makedirs(test_cases_dir, exist_ok=True)
                user_story_path = os.path.join(
                    user_stories_dir, f"{unique_id}_user_story.json"
                )
                test_case_path = os.path.join(
                    test_cases_dir, f"{unique_id}_final_testcases_output.json"
                )
                validate_and_save_json(single_image_story, output_file=user_story_path)
                validate_and_save_json(test_case, output_file=test_case_path)
                formatted_user_story = format_user_stories(single_image_story)
                formatted_test_case = format_test_cases_only(test_case)
                formatted_user_stories_list.append(formatted_user_story)
                formatted_test_cases_list.append(formatted_test_case)
                create_vector_azure_ada(unique_id, context_content=context_content)
                sheets = export(test_case_path)
                sheets_dict[unique_id] = sheets or {}
                with open(user_story_path, "r") as file:
                    user_story_json = json.load(file)
                with open(test_case_path, "r") as file:
                    test_case_json = json.load(file)
                all_user_stories.append(user_story_json)
                all_test_cases.append(test_case_json)
                unique_ids.append(unique_id)
                processed_count += 1
                log.info(
                    f"Successfully processed DOCX image {idx}/{len(extracted_images)} with {len(all_criteria)} acceptance criteria. Total processed: {processed_count + 1}"
                )
            except Exception as img_error:
                log.warning(
                    f"Error processing DOCX image {idx}: {img_error}", exc_info=True
                )
                continue
        if formatted_user_stories_list:
            log.info(
                f"Adding {len(formatted_user_stories_list)} formatted image stories to output"
            )
            for story_text in formatted_user_stories_list:
                image_stories.append(story_text)
        else:
            log.warning(
                "No formatted user stories generated from images - formatted_user_stories_list is empty"
            )
        return {
            "all_user_stories": all_user_stories,
            "all_test_cases": all_test_cases,
            "unique_ids": unique_ids,
            "formatted_user_stories_list": formatted_user_stories_list,
            "formatted_test_cases_list": formatted_test_cases_list,
            "sheets_dict": sheets_dict,
            "processed_count": processed_count,
        }
    except Exception as e:
        log.error(f"Error processing DOCX images: {e}", exc_info=True)


@router.post("/parse-image-requirement")
async def react_parse_image_requirement(
    file: UploadFile = File(...),
    context_content: str = Form(""),
    preset: str = Form("basic"),
    testCasesCount: str = Form("5"),
):
    try:
        log = putlog("ReactImageParse")
        log.info(
            f"React: Parse image requirement - {file.filename}, type: {file.content_type}"
        )
        test_config = create_test_config_from_preset(preset, testCasesCount)
        log.info(f"React: Using comprehensive test_config: {test_config}")
        file_bytes = await file.read()
        extracted_images = []
        if (
            file.content_type
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ):
            from api.app_utils import extract_images_from_docx

            extracted_images = extract_images_from_docx(file_bytes)
        elif file.content_type == "application/pdf":
            from api.app_utils import extract_images_from_pdf

            extracted_images = extract_images_from_pdf(file_bytes)
        else:
            raise HTTPException(
                status_code=400, detail=f"Unsupported file type: {file.content_type}"
            )
        if not extracted_images:
            raise HTTPException(
                status_code=400, detail="No images found in the uploaded file."
            )
        log.info(f"Extracted {len(extracted_images)} images from file: {file.filename}")
        import json
        import os

        from api.app_utils import (
            create_vector_azure_ada,
            export,
            fetch_user_story_id,
            format_test_cases_only,
            format_user_stories,
            generate_test_case_from_user_story,
            load_json_as_text,
            parse_image_requirements_text,
            parse_image_with_azure,
            update_user_story_ids,
            validate_and_save_json,
        )

        all_user_stories = []
        all_test_cases = []
        unique_ids = []
        formatted_user_stories_list = []
        formatted_test_cases_list = []
        sheets_dict = {}
        for idx, img_bytes in enumerate(extracted_images, start=1):
            log.info(f"Processing image {idx}/{len(extracted_images)}")
            result = parse_image_with_azure(img_bytes, context_content)
            user_story_format = load_json_as_text("templates/user_story_template.json")
            user_story_data = parse_image_requirements_text(
                json.dumps(result), context_content, user_story_format
            )
            if (
                not isinstance(user_story_data, dict)
                or "user_stories" not in user_story_data
            ):
                log.warning(f"Invalid user story for image {idx}, skipping.")
                continue
            all_criteria = []
            base_story = None
            for story in user_story_data["user_stories"]:
                if "acceptance_criteria" in story:
                    all_criteria.extend(story["acceptance_criteria"])
                if not base_story:
                    base_story = story
            if not base_story:
                log.warning(f"No valid base user story for image {idx}. Skipping.")
                continue
            base_story["acceptance_criteria"] = list(set(all_criteria))
            single_image_story = {"user_stories": [base_story]}
            single_image_story = update_user_story_ids(single_image_story)
            test_case = generate_test_case_from_user_story(
                single_image_story,
                context_content,
                None,
                None,
                test_config,
                apply_preset_per_story=True,
            )
            unique_id = fetch_user_story_id(test_case)
            if not unique_id:
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to generate unique ID for image {idx}",
                )
            jsonfiles_dir = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
            )
            user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
            test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
            os.makedirs(user_stories_dir, exist_ok=True)
            os.makedirs(test_cases_dir, exist_ok=True)
            user_story_path = os.path.join(
                user_stories_dir, f"{unique_id}_user_story.json"
            )
            test_case_path = os.path.join(
                test_cases_dir, f"{unique_id}_final_testcases_output.json"
            )
            validate_and_save_json(single_image_story, output_file=user_story_path)
            validate_and_save_json(test_case, output_file=test_case_path)
            formatted_user_story = format_user_stories(single_image_story)
            formatted_test_case = format_test_cases_only(test_case)
            formatted_user_stories_list.append(formatted_user_story)
            formatted_test_cases_list.append(formatted_test_case)
            create_vector_azure_ada(unique_id, context_content=context_content)
            sheets = export(test_case_path)
            sheets_dict[unique_id] = sheets or {}
            with open(user_story_path, "r") as file:
                user_story_json = json.load(file)
            with open(test_case_path, "r") as file:
                test_case_json = json.load(file)
            all_user_stories.append(user_story_json)
            all_test_cases.append(test_case_json)
            unique_ids.append(unique_id)
            log.info(
                f"Processed user story {unique_id} with {len(all_criteria)} acceptance criteria."
            )
        if not all_user_stories:
            raise HTTPException(
                status_code=500, detail="No valid user stories generated from images."
            )
        return {
            "success": True,
            "unique_id": unique_ids[-1],
            "unique_ids": unique_ids,
            "formatted_user_stories": "\n\n".join(formatted_user_stories_list),
            "formatted_test_cases": "\n\n".join(formatted_test_cases_list),
            "user_story_json": {
                "user_stories": [s for u in all_user_stories for s in u["user_stories"]]
            },
            "test_case_json": {
                "user_stories": [s for u in all_test_cases for s in u["user_stories"]]
            },
            "sheets": sheets_dict,
        }
    except HTTPException as e:
        raise e
    except Exception as e:
        log = putlog("ReactImageParse")
        log.error(f"Error parsing images: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Image parsing failed: {str(e)}")


class LogConfigRequest(BaseModel):
    enabled: bool


class ReactLoginRequest(BaseModel):
    username: str
    password: str


class ReactGenerateFromPasteRequest(BaseModel):
    requirements: str
    context: Optional[str] = ""
    domain: Optional[str] = None
    preset: Optional[str] = "basic"
    testCasesCount: Optional[str] = None
    test_types: Optional[str] = None
    sub_types: Optional[str] = None


class ReactGenerateFromJiraRequest(BaseModel):
    project_key: Optional[str] = ""
    story_key: str
    domain: Optional[str] = None
    sub_domain: Optional[str] = None
    preset: Optional[str] = "basic"
    testCasesCount: Optional[str] = None
    test_types: Optional[str] = None
    sub_types: Optional[str] = None
    context: Optional[str] = None
    include_acceptance_criteria: Optional[bool] = True
    include_issue_comments: Optional[bool] = False


class ReactAmplifyTestsRequest(BaseModel):
    user_story_id: str
    additional_context: Optional[str] = ""
    domain: Optional[str] = None
    test_case_issue_type: Optional[str] = "Testcase"
    preset: Optional[str] = "basic"
    testCasesCount: Optional[str] = None
    test_types: Optional[str] = None
    sub_types: Optional[str] = None


class ReactExportTestCasesRequest(BaseModel):
    format: str = "json"
    include_metadata: bool = True
    filters: Dict = {}
    index_name: str = "test_jira"


@router.post("/login")
async def react_login(request: ReactLoginRequest, response: Response):
    try:
        log = putlog("ReactAuth")
        try:
            from auth_system import AuthSystem
        except ImportError as e:
            log.error(f"Failed to import AuthSystem: {e}")
            raise HTTPException(
                status_code=500, detail="Authentication system not available"
            )
        auth_system = AuthSystem()
        (is_valid, auth_result) = auth_system.verify_credentials(
            request.username, request.password
        )
        if not is_valid:
            error_message = (
                auth_result if isinstance(auth_result, str) else "Invalid credentials"
            )
            log.warning(f"Failed login attempt for user: {request.username}")
            raise HTTPException(status_code=401, detail=error_message)
        
        user_role = auth_result.get("role", "user") if isinstance(auth_result, dict) else "user"
        user_email = auth_result.get("email", "") if isinstance(auth_result, dict) else ""
        access_token = create_token(request.username)
        session_id = str(uuid4())
        sessions[session_id] = {
            "username": request.username,
            "role": user_role,
            "authenticated": True,
            "login_time": datetime.now().isoformat(),
        }
        response.set_cookie(
            key="session_id",
            value=session_id,
            httponly=True,
            max_age=86400,
            samesite="lax",
        )
        log.info(f"Successful login for user: {request.username}")
        return {
            "success": True,
            "message": "Login successful",
            "access_token": access_token,
            "session_id": session_id,
            "username": request.username,
            "role": user_role,
            "email": user_email,
        }
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Login error: {e}")
        raise HTTPException(status_code=500, detail=f"Login failed: {str(e)}")


@router.post("/logout")
async def react_logout(request: Request, response: Response):
    try:
        session_id = request.cookies.get("session_id") or request.headers.get(
            "X-Session-ID"
        )
        if session_id and session_id in sessions:
            del sessions[session_id]
        response.delete_cookie(key="session_id")
        return {"success": True, "message": "Logged out successfully"}
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Logout error: {e}")
        return {"success": True, "message": "Logged out successfully"}


@router.post("/log")
async def react_log(request: dict):
    try:
        level = request.get("level", "INFO")
        message = request.get("message", "")
        filename = request.get("filename", "unknown")
        lineno = request.get("lineno", 0)
        extra_data = request.get("extra_data")
        timestamp = request.get("timestamp")
        correlation_id = request.get("correlation_id")
        log_frontend_message(level, message, filename, lineno, extra_data, timestamp, correlation_id)
        return {"success": True, "message": "Log entry recorded"}
    except Exception as e:
        log = putlog("ReactLog")
        log.error(f"Error logging frontend message: {e}")
        return {"success": False, "error": str(e)}


@router.get("/log/config")
async def get_log_config():
    return {"enabled": is_logging_enabled()}


class TraceInfoResponse(BaseModel):
    correlation_id: str
    session_id: str
    how_to_check: str
    powershell_grep: str
    bash_grep: str


@router.get(
    "/log/trace",
    response_model=TraceInfoResponse,
    summary="Get Trace Info",
    description=(
        "Test endpoint for Correlation ID verification. "
        "Pass **X-Correlation-ID** header with any value (e.g. `corr-test-001`). "
        "The same value will appear in the response AND in the backend log file, "
        "proving end-to-end tracing works. "
        "If you omit the header, the middleware auto-generates a UUID."
    ),
)
async def get_trace_info(
    request: Request,
    x_correlation_id: Optional[str] = Header(
        default=None,
        alias="X-Correlation-ID",
        description="Custom Correlation ID to trace this request. Leave blank to auto-generate.",
    ),
):
    from logger import get_session_id, get_correlation_id
    cid = getattr(request.state, "correlation_id", None) or get_correlation_id()
    log = putlog("TraceTest")
    log.info(f"Trace test endpoint called — correlation_id={cid}")
    return TraceInfoResponse(
        correlation_id=cid,
        session_id=get_session_id(),
        how_to_check=f"Search the session log file for: {cid}",
        powershell_grep=f"Select-String -Path logs\\session_*.log -Pattern '{cid}'",
        bash_grep=f"grep '{cid}' logs/session_*.log",
    )


@router.post("/log/config")
async def update_log_config(request: LogConfigRequest):
    set_logging_enabled(request.enabled)
    return {"success": True, "enabled": is_logging_enabled()}


@router.get("/check-auth")
async def react_check_auth(request: Request):
    try:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header[7:].strip()
            username = verify_token(token)
            if username:
                try:
                    auth_system = get_auth_system()
                    users = auth_system.list_users()
                    user = next((u for u in users if u.get("username") == username), None)
                    role = user.get("role", "user") if user else "user"
                except Exception:
                    role = "user"
                access_token = create_token(username)
                return {
                    "authenticated": True,
                    "username": username,
                    "role": role,
                    "access_token": access_token,
                }
        session_id = request.cookies.get("session_id") or request.headers.get(
            "X-Session-ID"
        )
        if session_id and session_id in sessions:
            session = sessions[session_id]
            if session.get("authenticated"):
                username = session.get("username")
                access_token = create_token(username)
                return {
                    "authenticated": True,
                    "username": username,
                    "role": session.get("role", "user"),
                    "session_id": session_id,
                    "access_token": access_token,
                }
        return {"authenticated": False}
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Auth check error: {e}")
        return {"authenticated": False}


@router.get("/azure-config-check")
async def azure_config_check():
    try:
        from api.app_utils import _get_azure_credentials, _get_openai_engine
        api_key, api_base, api_version = _get_azure_credentials()
        engine = _get_openai_engine()
        return {
            "endpoint": api_base[:50] + "..." if api_base and len(api_base) > 50 else api_base or "(empty)",
            "endpoint_set": bool(api_base),
            "key_set": bool(api_key),
            "key_length": len(api_key) if api_key else 0,
            "engine": engine,
            "api_version": api_version,
        }
    except Exception as e:
        return {"error": str(e)}


class CreateUserRequest(BaseModel):
    username: str
    password: str
    email: Optional[str] = ""
    role: Optional[str] = "user"


class UpdateUserRequest(BaseModel):
    password: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None


def get_current_user(request: Request):
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        username = verify_token(token)
        if username:
            return username
    return None


def require_auth(request: Request):
    username = get_current_user(request)
    if not username:
        raise HTTPException(status_code=401, detail="Authentication required")
    return username


def require_admin(request: Request):
    username = get_current_user(request)
    if not username:
        raise HTTPException(status_code=401, detail="Authentication required")
    
    try:
        from auth_system import AuthSystem
        auth_system = AuthSystem()
        
        users = auth_system.list_users()
        current_user = next((u for u in users if u['username'] == username), None)
        
        if not current_user or current_user.get('role') != 'admin':
            raise HTTPException(status_code=403, detail="Admin privileges required")
        
        return username
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Error checking admin role: {e}")
        raise HTTPException(status_code=500, detail="Failed to verify admin privileges")


@router.get("/auth/users")
async def list_auth_users(request: Request):
    try:
        require_auth(request)
        
        from auth_system import AuthSystem
        auth_system = AuthSystem()
        
        users = auth_system.list_users()
        return {"success": True, "users": users}
        
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Error listing users: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to list users: {str(e)}")


@router.post("/auth/users")
async def create_auth_user(user_data: CreateUserRequest, request: Request):
    try:
        require_admin(request)
        
        from auth_system import AuthSystem
        auth_system = AuthSystem()
        
        success, message = auth_system.add_user(
            username=user_data.username,
            password=user_data.password,
            email=user_data.email,
            role=user_data.role
        )
        
        if success:
            return {"success": True, "message": message}
        else:
            raise HTTPException(status_code=400, detail=message)
            
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Error creating user: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to create user: {str(e)}")


@router.put("/auth/users/{username}")
async def update_auth_user(username: str, user_data: UpdateUserRequest, request: Request):
    try:
        require_admin(request)
        
        from auth_system import AuthSystem
        auth_system = AuthSystem()
        
        success, message = auth_system.update_user(
            username=username,
            password=user_data.password,
            email=user_data.email,
            role=user_data.role
        )
        
        if success:
            return {"success": True, "message": message}
        else:
            raise HTTPException(status_code=400, detail=message)
            
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Error updating user: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to update user: {str(e)}")


@router.delete("/auth/users/{username}")
async def delete_auth_user(username: str, request: Request):
    try:
        current_user = require_admin(request)
        
        if current_user == username:
            raise HTTPException(status_code=400, detail="Cannot delete your own account")
        
        from auth_system import AuthSystem
        auth_system = AuthSystem()
        
        success, message = auth_system.delete_user(username)
        
        if success:
            return {"success": True, "message": message}
        else:
            raise HTTPException(status_code=400, detail=message)
            
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactAuth")
        log.error(f"Error deleting user: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to delete user: {str(e)}")


@router.post("/generate-from-paste")
async def react_generate_from_paste(request: ReactGenerateFromPasteRequest, raw_request: Request):
    try:
        log = putlog("ReactGenerate")
        log.info(f"React: Generate from paste - {len(request.requirements)} chars")
        log.info(
            f"React: Domain: {request.domain}, Context length: {len(request.context or '')}, Preset: {request.preset}"
        )
        test_config = create_test_config_from_preset(
            request.preset or "basic",
            request.testCasesCount,
            request.test_types,
            request.sub_types,
        )
        log.info(f"React: Using test_config: {test_config}")
        if request.domain:
            log.info(
                f"React: STRICT ENFORCEMENT - Domain: {request.domain}, Test Config: {test_config}"
            )
        backend_request = TextRequest(
            input_text=request.requirements,
            context_content=request.context or "",
            domain=request.domain,
            sub_domain=None,
            test_config=test_config,
            model_type=None,
            model_params=None,
        )
        log.info("React: Calling paste_requirements...")
        (user_story, test_case, _) = paste_requirements(
            input_text=backend_request.input_text,
            context_content=backend_request.context_content,
            domain=backend_request.domain,
            sub_domain=backend_request.sub_domain,
            test_config=backend_request.test_config,
            model_type=backend_request.model_type,
            model_params=backend_request.model_params,
        )
        if isinstance(user_story, dict) and user_story.get("error"):
            raise HTTPException(
                status_code=502,
                detail=f"AI service error: {user_story['error']}"
            )
        unique_id = fetch_user_story_id(test_case)
        if not unique_id:
            unique_id = fetch_user_story_id(user_story)
        if not unique_id:
            raise HTTPException(
                status_code=500,
                detail="Failed to generate test cases. Check Azure OpenAI API key and endpoint in .env (AZURE_OPENAI_API_KEY, AZURE_OPENAI_ENDPOINT)."
            )
        jsonfiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
        )
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        os.makedirs(user_stories_dir, exist_ok=True)
        os.makedirs(test_cases_dir, exist_ok=True)
        user_story_path = os.path.join(user_stories_dir, f"{unique_id}_user_story.json")
        test_case_path = os.path.join(
            test_cases_dir, f"{unique_id}_final_testcases_output.json"
        )
        validate_and_save_json(user_story, output_file=user_story_path)
        validate_and_save_json(test_case, output_file=test_case_path)
        formatted_user_stories = format_user_stories(user_story)
        formatted_test_cases = format_test_cases_only(test_case)
        sheets = export(test_case_path)
        
        try:
            create_vector_azure_ada(
                unique_id, context_content=backend_request.context_content
            )
        except Exception as index_error:
            log.warning(f"Azure Search indexing failed (non-fatal): {index_error}")
        response = {
            "unique_id": unique_id,
            "formatted_user_stories": formatted_user_stories,
            "formatted_test_cases": formatted_test_cases,
            "user_story": user_story,
            "test_case_json": test_case,
            "sheets": sheets,
        }
        log.info("React: Successfully generated test cases")
        
        try:
            test_case_count = 0
            if isinstance(test_case, dict) and "user_stories" in test_case:
                for story in test_case.get("user_stories", []):
                    test_case_count += len(story.get("test_cases", []))
            test_types_list = [t.strip() for t in test_config.get("types", "").split(",")] if test_config.get("types") else None
            sub_types_list = [s.strip() for s in test_config.get("sub_types", "").split(",")] if test_config.get("sub_types") else None
            track_test_case_generation(
                source="paste",
                test_case_count=test_case_count,
                user_story_id=unique_id,
                domain=request.domain,
                test_types=test_types_list,
                sub_types=sub_types_list,
                username=get_current_username(raw_request)
            )
            clear_pattern("insights")
        except Exception as track_error:
            log.warning(f"Metrics tracking failed (non-fatal): {track_error}")
        
        return response
    except HTTPException as he:
        log = putlog("ReactGenerate")
        log.error(f"React HTTP error: {he.detail}")
        raise he
    except Exception as e:
        log = putlog("ReactGenerate")
        log.error(f"React generate from paste error: {e}", exc_info=True)
        error_detail = f"{type(e).__name__}: {str(e)}"
        raise HTTPException(status_code=500, detail=error_detail)


@router.post("/generate-from-paste-multipart")
async def react_generate_from_paste_multipart(
    raw_request: Request,
    requirements: str = Form(...),
    context: str = Form(""),
    context_file: Optional[UploadFile] = File(None),
    domain: str = Form(""),
    preset: str = Form("basic"),
    testCasesCount: str = Form("5"),
    test_types: str = Form(""),
    sub_types: str = Form(""),
):
    try:
        log = putlog("ReactGenerate")
        test_config = create_test_config_from_preset(
            preset, testCasesCount, test_types, sub_types
        )
        context_content = f"{requirements.strip()}\n\n{context.strip()}".strip()
        if not context_content:
            context_content = requirements.strip()
        domain_value = domain.strip() if domain else ""
        if not context_file:
            request_obj = ReactGenerateFromPasteRequest(
                requirements=requirements,
                context=context,
                domain=domain_value or None,
                preset=preset,
                testCasesCount=testCasesCount,
                test_types=test_types,
                sub_types=sub_types,
            )
            return await react_generate_from_paste(request_obj, raw_request)
        content_type = context_file.content_type or ""
        file_ext = (context_file.filename or "").lower().split(".")[-1]
        extracted_images = []
        file_bytes = await context_file.read()
        if content_type == "image/png" or file_ext == "png":
            extracted_images = [file_bytes]
        elif content_type == "application/pdf" or file_ext == "pdf":
            from api.app_utils import extract_images_from_pdf
            extracted_images = extract_images_from_pdf(file_bytes)
        elif content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or file_ext == "docx":
            from api.app_utils import extract_images_from_docx
            extracted_images = extract_images_from_docx(file_bytes)
        else:
            request_obj = ReactGenerateFromPasteRequest(
                requirements=requirements,
                context=context,
                domain=domain_value or None,
                preset=preset,
                testCasesCount=testCasesCount,
                test_types=test_types,
                sub_types=sub_types,
            )
            return await react_generate_from_paste(request_obj, raw_request)
        file_text = ""
        if content_type == "application/pdf" or file_ext == "pdf":
            from api.app_utils import extract_text_from_pdf
            file_text = extract_text_from_pdf(file_bytes)
        elif content_type == "application/vnd.openxmlformats-officedocument.wordprocessingml.document" or file_ext == "docx":
            from api.app_utils import extract_text_from_docx
            file_text = extract_text_from_docx(file_bytes)
        if file_text:
            context_content = f"{context_content}\n\n[From contextual file]\n{file_text}".strip()
        if not extracted_images:
            request_obj = ReactGenerateFromPasteRequest(
                requirements=requirements,
                context=context_content,
                domain=domain_value or None,
                preset=preset,
                testCasesCount=testCasesCount,
                test_types=test_types,
                sub_types=sub_types,
            )
            return await react_generate_from_paste(request_obj, raw_request)
        log.info(f"Processing {len(extracted_images)} image(s) with requirements text (multipart paste)")
        from api.app_utils import (
            create_vector_azure_ada,
            export,
            fetch_user_story_id,
            format_test_cases_only,
            format_user_stories,
            generate_test_case_from_user_story,
            load_json_as_text,
            parse_image_requirements_text,
            parse_image_with_azure,
            update_user_story_ids,
            validate_and_save_json,
        )
        import json
        import os
        all_user_stories = []
        all_test_cases = []
        unique_ids = []
        formatted_user_stories_list = []
        formatted_test_cases_list = []
        jsonfiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
        )
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        os.makedirs(user_stories_dir, exist_ok=True)
        os.makedirs(test_cases_dir, exist_ok=True)
        max_images = min(test_config.get("num_test_cases", 5) * 2, 10)
        for idx, img_bytes in enumerate(extracted_images[:max_images], start=1):
            try:
                log.info(f"Processing image {idx}/{min(len(extracted_images), max_images)}")
                result = parse_image_with_azure(img_bytes, context_content)
                user_story_format = load_json_as_text("templates/user_story_template.json")
                user_story_data = parse_image_requirements_text(
                    json.dumps(result), context_content, user_story_format
                )
                if not isinstance(user_story_data, dict) or "user_stories" not in user_story_data:
                    continue
                all_criteria = []
                base_story = None
                for story in user_story_data["user_stories"]:
                    if "acceptance_criteria" in story:
                        all_criteria.extend(story["acceptance_criteria"])
                    if not base_story:
                        base_story = story
                if not base_story:
                    continue
                base_story["acceptance_criteria"] = list(set(all_criteria))
                single_image_story = {"user_stories": [base_story]}
                single_image_story = update_user_story_ids(single_image_story)
                test_case = generate_test_case_from_user_story(
                    single_image_story,
                    context_content,
                    domain_value or None,
                    None,
                    test_config,
                    apply_preset_per_story=True,
                )
                unique_id = fetch_user_story_id(test_case)
                if not unique_id:
                    continue
                user_story_path = os.path.join(user_stories_dir, f"{unique_id}_user_story.json")
                test_case_path = os.path.join(test_cases_dir, f"{unique_id}_final_testcases_output.json")
                validate_and_save_json(single_image_story, output_file=user_story_path)
                validate_and_save_json(test_case, output_file=test_case_path)
                formatted_user_stories_list.append(format_user_stories(single_image_story))
                formatted_test_cases_list.append(format_test_cases_only(test_case))
                all_user_stories.append(single_image_story)
                all_test_cases.append(test_case)
                unique_ids.append(unique_id)
                create_vector_azure_ada(unique_id, context_content=context_content)
            except Exception as img_err:
                log.warning(f"Image {idx} processing failed: {img_err}")
                continue
        if not all_user_stories:
            request_obj = ReactGenerateFromPasteRequest(
                requirements=requirements,
                context=context,
                domain=domain_value or None,
                preset=preset,
                testCasesCount=testCasesCount,
                test_types=test_types,
                sub_types=sub_types,
            )
            return await react_generate_from_paste(request_obj, raw_request)
        combined_user_story = {"user_stories": [s for us in all_user_stories for s in us["user_stories"]]}
        combined_test_case = {"user_stories": [s for tc in all_test_cases for s in tc["user_stories"]]}
        primary_id = unique_ids[0]
        merged_path = os.path.join(test_cases_dir, f"{primary_id}_final_testcases_output.json")
        validate_and_save_json(combined_test_case, output_file=merged_path)
        sheets = export(merged_path)
        response = {
            "unique_id": primary_id,
            "formatted_user_stories": formatted_user_stories_list[0] if len(formatted_user_stories_list) == 1 else "\n\n".join(formatted_user_stories_list),
            "formatted_test_cases": formatted_test_cases_list[0] if len(formatted_test_cases_list) == 1 else "\n\n".join(formatted_test_cases_list),
            "user_story": combined_user_story,
            "test_case_json": combined_test_case,
            "sheets": sheets or {},
        }
        try:
            total_tc = sum(len(s.get("test_cases", [])) for s in combined_test_case.get("user_stories", []))
            track_test_case_generation(
                source="paste",
                test_case_count=total_tc,
                user_story_id=primary_id,
                domain=domain_value or None,
                test_types=[t.strip() for t in test_config.get("types", "").split(",")] if test_config.get("types") else None,
                sub_types=[s.strip() for s in test_config.get("sub_types", "").split(",")] if test_config.get("sub_types") else None,
                username=get_current_username(raw_request)
            )
            clear_pattern("insights")
        except Exception as track_error:
            log.warning(f"Metrics tracking failed (non-fatal): {track_error}")
        return response
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactGenerate")
        log.error(f"generate-from-paste-multipart error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"{type(e).__name__}: {str(e)}")


@router.post("/generate-from-upload")
async def react_generate_from_upload(
    raw_request: Request,
    file: UploadFile = File(...),
    context: str = Form(""),
    context_file: Optional[UploadFile] = File(None),
    preset: str = Form("basic"),
    testCasesCount: str = Form("5"),
    test_types: str = Form(""),
    sub_types: str = Form(""),
    domain: str = Form(""),
):
    try:
        log = putlog("ReactUpload")
        log.info(
            f"React: Generate from upload - {file.filename}, type: {file.content_type}"
        )
        test_config = create_test_config_from_preset(
            preset, testCasesCount, test_types, sub_types
        )
        log.info(f"React: Using comprehensive test_config: {test_config}")
        domain_value = domain if domain else ""
        if domain_value:
            log.info(
                f"React: STRICT ENFORCEMENT - Domain: {domain_value}, Test Config: {test_config}"
            )
        enriched_context = context
        if context_file and context_file.filename:
            content_type = context_file.content_type or ""
            file_ext = (context_file.filename or "").lower().split(".")[-1]
            cf_bytes = await context_file.read()
            ctx_images = []
            if content_type == "image/png" or file_ext == "png":
                ctx_images = [cf_bytes]
            elif content_type == "application/pdf" or file_ext == "pdf":
                from api.app_utils import extract_images_from_pdf, extract_text_from_pdf
                ctx_images = extract_images_from_pdf(cf_bytes)
                file_text = extract_text_from_pdf(cf_bytes)
                if file_text:
                    enriched_context = (context or "") + "\n\n[From contextual file]\n" + file_text
            elif "wordprocessingml" in content_type or file_ext == "docx":
                from api.app_utils import extract_images_from_docx, extract_text_from_docx
                ctx_images = extract_images_from_docx(cf_bytes)
                file_text = extract_text_from_docx(cf_bytes)
                if file_text:
                    enriched_context = (context or "") + "\n\n[From contextual file]\n" + file_text
            if ctx_images:
                from api.app_utils import parse_image_with_azure
                import json
                base_ctx = context or ""
                summaries = []
                for img_bytes in ctx_images[:5]:
                    try:
                        result = parse_image_with_azure(img_bytes, base_ctx)
                        if isinstance(result, dict):
                            summaries.append(json.dumps(result, default=str)[:2000])
                    except Exception as img_err:
                        log.warning(f"Context file image processing failed: {img_err}")
                        continue
                if summaries:
                    enriched_context = (enriched_context or context or "") + "\n\n[From contextual file]\n" + "\n".join(summaries)
        file_extension = file.filename.lower().split(".")[-1]
        content = await file.read()
        input_text = ""
        image_stories = []
        image_results = None
        if file_extension == "txt":
            input_text = content.decode("utf-8")
        elif file_extension == "pdf":
            try:
                import io

                import pdfplumber
                import PyPDF2

                pdf_file = io.BytesIO(content)
                pdf_reader = PyPDF2.PdfReader(pdf_file)
                input_text = ""
                for page in pdf_reader.pages:
                    input_text += page.extract_text() + "\n"
                pdf_file.seek(0)
                with pdfplumber.open(pdf_file) as pdf:
                    for page in pdf.pages:
                        tables = page.extract_tables()
                        for table in tables:
                            if not table or not table[0]:
                                continue
                            headers = [
                                h.strip().lower().replace(" ", "_")
                                for h in table[0]
                                if h
                            ]
                            for row in table[1:]:
                                row_data = [
                                    cell.strip()
                                    for cell in row
                                    if cell and cell.strip()
                                ]
                                if not row_data:
                                    continue
                                if "user_story" in headers:
                                    try:
                                        story_idx = headers.index("user_story")
                                        if story_idx < len(row_data):
                                            story_text = row_data[story_idx]
                                            if story_text:
                                                input_text += story_text + "\n"
                                    except Exception:
                                        input_text += " | ".join(row_data) + "\n"
                                else:
                                    input_text += " | ".join(row_data) + "\n"
                image_results = await process_images_from_pdf(
                    content,
                    image_stories,
                    log,
                    enriched_context,
                    test_config["num_test_cases"],
                    test_config,
                )
                if image_results and image_results.get("processed_count", 0) > 0:
                    log.info(
                        f"PDF contains {image_results['processed_count']} images processed separately"
                    )
            except Exception as pdf_error:
                log.error(f"PDF parsing error: {pdf_error}")
                raise HTTPException(
                    status_code=400, detail=f"Failed to parse PDF: {str(pdf_error)}"
                )
        elif file_extension == "docx":
            try:
                import io

                from docx import Document

                doc_file = io.BytesIO(content)
                doc = Document(doc_file)
                input_text = "\n".join(
                    [
                        paragraph.text
                        for paragraph in doc.paragraphs
                        if paragraph.text.strip()
                    ]
                )
                for table in doc.tables:
                    headers = [
                        cell.text.strip().lower().replace(" ", "_")
                        for cell in table.rows[0].cells
                    ]
                    for row in table.rows[1:]:
                        row_data = [
                            cell.text.strip() for cell in row.cells if cell.text.strip()
                        ]
                        if not row_data:
                            continue
                        if "user_story" in headers:
                            try:
                                story_idx = headers.index("user_story")
                                if story_idx < len(row_data):
                                    story_text = row_data[story_idx]
                                    if story_text:
                                        input_text += story_text + "\n"
                            except Exception:
                                input_text += " | ".join(row_data) + "\n"
                        else:
                            input_text += " | ".join(row_data) + "\n"
                try:
                    image_results = await process_images_from_docx(
                        content,
                        image_stories,
                        log,
                        enriched_context,
                        test_config["num_test_cases"],
                        test_config,
                    )
                    if image_results and image_results.get("processed_count", 0) > 0:
                        log.info(
                            f"DOCX contains {image_results['processed_count']} images processed separately"
                        )
                    log.info(
                        f"Image processing completed. Image stories count: {len(image_stories)}"
                    )
                except Exception as img_process_error:
                    log.warning(
                        f"Error processing images from DOCX (continuing with text only): {img_process_error}",
                        exc_info=True,
                    )
            except Exception as docx_error:
                log.error(f"DOCX parsing error: {docx_error}")
                raise HTTPException(
                    status_code=400, detail=f"Failed to parse DOCX: {str(docx_error)}"
                )
        else:
            raise HTTPException(
                status_code=400, detail=f"Unsupported file type: {file_extension}"
            )
        has_text_content = input_text and input_text.strip()
        has_image_content = (
            image_results and image_results.get("processed_count", 0) > 0
        )
        if not has_text_content and (not has_image_content):
            raise HTTPException(
                status_code=400, detail="No content found in the uploaded file"
            )
        if has_image_content and (not has_text_content):
            log.info("File contains only images, returning image-based results")
            combined_user_stories = []
            for test_case in image_results["all_test_cases"]:
                if isinstance(test_case, dict) and "user_stories" in test_case:
                    combined_user_stories.extend(test_case["user_stories"])
            return {
                "unique_ids": image_results["unique_ids"],
                "test_case_json": {"user_stories": combined_user_stories},
                "user_stories": combined_user_stories,
                "formatted_user_stories_list": image_results[
                    "formatted_user_stories_list"
                ],
                "formatted_test_cases_list": image_results["formatted_test_cases_list"],
                "sheets_dict": image_results["sheets_dict"],
                "image_count": image_results["processed_count"],
            }
        log.info(f"Extracted text length: {len(input_text)} characters")
        from api.app_utils import (
            export,
            fetch_user_story_id,
            format_test_cases_only,
            format_user_stories,
            generate_test_case_from_user_story,
            parse_unstructured_text,
            update_user_story_ids,
            validate_and_save_json,
        )

        try:
            user_story = parse_unstructured_text(
                input_text, enriched_context, domain_value, None, consolidate_stories=False
            )
            if isinstance(user_story, dict) and "error" in user_story:
                error_msg = user_story.get("error", "Unknown parsing error")
                log.error(f"Error parsing unstructured text: {error_msg}")
                raise HTTPException(
                    status_code=500, detail=f"Failed to parse requirements: {error_msg}"
                )
            if not user_story or not isinstance(user_story, dict):
                log.error("Invalid user story returned from parse_unstructured_text")
                raise HTTPException(
                    status_code=500,
                    detail="Failed to parse requirements: Invalid response",
                )
            log.info(
                f"Generated user story: {user_story.get('user_story_id', 'unknown')}"
            )
        except HTTPException:
            raise
        except Exception as parse_error:
            log.error(f"Error parsing unstructured text: {parse_error}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to parse requirements: {str(parse_error)}",
            )
        try:
            user_story = update_user_story_ids(user_story)
        except Exception as update_error:
            log.error(f"Error updating user story IDs: {update_error}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to update user story IDs: {str(update_error)}",
            )
        try:
            test_case = generate_test_case_from_user_story(
                user_story,
                enriched_context,
                domain_value,
                None,
                test_config,
                apply_preset_per_story=True,
            )
            log.info("Generated test cases")
        except Exception as gen_error:
            log.error(f"Error generating test cases: {gen_error}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to generate test cases: {str(gen_error)}",
            )
        unique_id = fetch_user_story_id(test_case)
        if not unique_id:
            raise HTTPException(status_code=500, detail="Failed to generate unique ID")
        import json
        import os

        jsonfiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
        )
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        os.makedirs(user_stories_dir, exist_ok=True)
        os.makedirs(test_cases_dir, exist_ok=True)
        user_story_path = os.path.join(user_stories_dir, f"{unique_id}_user_story.json")
        test_case_path = os.path.join(
            test_cases_dir, f"{unique_id}_final_testcases_output.json"
        )
        validate_and_save_json(user_story, output_file=user_story_path)
        validate_and_save_json(test_case, output_file=test_case_path)
        formatted_user_stories = format_user_stories(user_story)
        formatted_test_cases = format_test_cases_only(test_case)
        sheets = export(test_case_path)
        with open(user_story_path, "r") as f:
            user_story_json = json.load(f)
        with open(test_case_path, "r") as f:
            test_case_json = json.load(f)
        log.info("React: Successfully generated test cases from upload")
        if has_image_content:
            log.info("Combining text-based and image-based user stories")
            combined_user_stories = []
            if test_case_json and "user_stories" in test_case_json:
                combined_user_stories.extend(test_case_json["user_stories"])
            for img_test_case in image_results["all_test_cases"]:
                if isinstance(img_test_case, dict) and "user_stories" in img_test_case:
                    combined_user_stories.extend(img_test_case["user_stories"])
            combined_formatted_stories = [formatted_user_stories]
            combined_formatted_stories.extend(
                image_results["formatted_user_stories_list"]
            )
            combined_formatted_tests = [formatted_test_cases]
            combined_formatted_tests.extend(image_results["formatted_test_cases_list"])
            all_unique_ids = [unique_id]
            all_unique_ids.extend(image_results["unique_ids"])
            combined_sheets = {unique_id: sheets}
            combined_sheets.update(image_results["sheets_dict"])
            
            try:
                total_test_cases = sum(len(story.get("test_cases", [])) for story in combined_user_stories)
                track_test_case_generation(
                    source="upload",
                    test_case_count=total_test_cases,
                    user_story_id=unique_id,
                    domain=domain if domain else None,
                    username=get_current_username(raw_request)
                )
                clear_pattern("insights")
            except Exception as track_error:
                log.warning(f"Metrics tracking failed (non-fatal): {track_error}")
            
            return {
                "unique_ids": all_unique_ids,
                "test_case_json": {"user_stories": combined_user_stories},
                "user_stories": combined_user_stories,
                "formatted_user_stories_list": combined_formatted_stories,
                "formatted_test_cases_list": combined_formatted_tests,
                "sheets_dict": combined_sheets,
                "total_count": len(combined_user_stories),
                "text_count": len(test_case_json.get("user_stories", [])),
                "image_count": image_results["processed_count"],
            }
        
        try:
            test_case_count = 0
            if isinstance(test_case_json, dict) and "user_stories" in test_case_json:
                for story in test_case_json.get("user_stories", []):
                    test_case_count += len(story.get("test_cases", []))
            track_test_case_generation(
                source="upload",
                test_case_count=test_case_count,
                user_story_id=unique_id,
                domain=domain if domain else None,
                username=get_current_username(raw_request)
            )
            clear_pattern("insights")
        except Exception as track_error:
            log.warning(f"Metrics tracking failed (non-fatal): {track_error}")
        
        return {
            "unique_id": unique_id,
            "formatted_user_stories": formatted_user_stories,
            "formatted_test_cases": formatted_test_cases,
            "user_story": user_story_json,
            "test_case_json": test_case_json,
            "sheets": sheets,
        }
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactUpload")
        log.error(f"React generate from upload error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to process file: {str(e)}")


@router.post("/generate-from-jira")
async def react_generate_from_jira(request: ReactGenerateFromJiraRequest, raw_request: Request):
    try:
        log = putlog("ReactJira")
        log.info(f"React: Generate from Jira - {request.story_key}")
        log.info(
            f"React: Request received - project_key: {request.project_key}, story_key: {request.story_key}"
        )
        try:
            from api.enhanced_jira_routes import get_jira_story_details_enhanced

            log.info("React: Successfully imported get_jira_story_details_enhanced")
            story_details = get_jira_story_details_enhanced(request.story_key)
            log.info(
                f"React: Successfully got story details: {story_details.get('Key', 'Unknown')}"
            )
        except Exception as e:
            log.error(f"React: Failed to get story details: {e}", exc_info=True)
            raise HTTPException(
                status_code=500, detail=f"Failed to get story details: {str(e)}"
            )
        try:
            clean_story_details = {}
            for key, value in story_details.items():
                log.info(
                    f"Debug: Cleaning field {key}, type: {type(value)}, value: {value}"
                )
                if value is None:
                    clean_story_details[key] = ""
                elif hasattr(value, "__class__") and "PropertyHolder" in str(
                    type(value)
                ):
                    try:
                        from api.enhanced_jira_routes import (
                            extract_text_from_property_holder,
                        )

                        extracted = extract_text_from_property_holder(value)
                        log.info(f"Debug: Extracted from PropertyHolder: {extracted}")
                        clean_story_details[key] = extracted
                    except:
                        clean_story_details[key] = str(value)
                elif hasattr(value, "__iter__") and (
                    not isinstance(value, (str, bytes))
                ):
                    if isinstance(value, list) and len(value) == 0:
                        clean_story_details[key] = ""
                    else:
                        clean_story_details[key] = str(value)
                else:
                    clean_story_details[key] = str(value)
                log.info(f"Debug: Cleaned field {key}: {clean_story_details[key]}")
            domain_value = request.domain if request.domain else ""
            sub_domain_value = request.sub_domain if request.sub_domain else ""
            if domain_value:
                log.info(
                    f"React: Using domain: {domain_value}, sub_domain: {sub_domain_value}"
                )
            preset = request.preset or "basic"
            testCasesCount = request.testCasesCount
            test_types = request.test_types
            sub_types = request.sub_types
            test_config = create_test_config_from_preset(
                preset, testCasesCount, test_types, sub_types
            )
            log.info(
                f"React: Created test_config from preset '{preset}' (testCasesCount: {testCasesCount}, test_types: {test_types}, sub_types: {sub_types}): {test_config}"
            )
            log.info(
                f"React: STRICT ENFORCEMENT - Domain: {domain_value}, Test Config: {test_config}"
            )
            request_data = {
                "formatted_user_story": {
                    "Story id": clean_story_details.get("Key", request.story_key),
                    "title": clean_story_details.get("Summary", "No title"),
                    "description": clean_story_details.get("Description", ""),
                    "acceptance_criteria": clean_story_details.get(
                        "AcceptanceCriteria", ""
                    ),
                    "Processed story format": clean_story_details.get(
                        "Description",
                        clean_story_details.get("Summary", "No description"),
                    ),
                },
                "uploaded_context": request.context or "",
                "test_config": test_config,
                "domain": domain_value,
                "sub_domain": sub_domain_value,
                "context_config": {
                    "include_acceptance_criteria": (
                        request.include_acceptance_criteria
                        if request.include_acceptance_criteria is not None
                        else True
                    ),
                    "include_comments": (
                        request.include_issue_comments
                        if request.include_issue_comments is not None
                        else False
                    ),
                },
            }
            log.info("React: Successfully built request data")
        except Exception as e:
            log.error(f"React: Failed to build request data: {e}", exc_info=True)
            raise HTTPException(
                status_code=500, detail=f"Failed to build request data: {str(e)}"
            )
        try:
            from api.enhanced_jira_routes import generate_jira_test_cases_enhanced

            log.info("React: Successfully imported generate_jira_test_cases_enhanced")
        except ImportError as ie:
            log.error(
                f"React: Failed to import generate_jira_test_cases_enhanced: {ie}"
            )
            raise HTTPException(status_code=500, detail=f"Import error: {str(ie)}")
        try:
            log.info(
                f"React: Calling generate_jira_test_cases_enhanced with data: {request_data}"
            )
            result = generate_jira_test_cases_enhanced(request_data)
            log.info("React: Successfully generated test cases from Jira")
            
            try:
                test_case_count = 0
                if isinstance(result, dict) and "test_case_json" in result:
                    tc_json = result.get("test_case_json", {})
                    if isinstance(tc_json, dict) and "user_stories" in tc_json:
                        for story in tc_json.get("user_stories", []):
                            test_case_count += len(story.get("test_cases", []))
                track_test_case_generation(
                    source="jira",
                    test_case_count=test_case_count,
                    user_story_id=request.story_key,
                    domain=request.domain,
                    username=get_current_username(raw_request)
                )
                clear_pattern("insights")
            except Exception as track_error:
                log.warning(f"Metrics tracking failed (non-fatal): {track_error}")
            
            return result
        except UnicodeEncodeError as ue:
            log.error(f"React: Unicode encoding error: {ue}")
            raise HTTPException(
                status_code=500, detail=f"Unicode encoding error: {str(ue)}"
            )
        except Exception as e:
            log.error(f"React: Failed to generate test cases: {e}", exc_info=True)
            log.error(f"React: Exception type: {type(e)}")
            log.error(f"React: Exception args: {e.args}")
            log.error(f"React: Exception repr: {repr(e)}")
            raise HTTPException(
                status_code=500, detail=f"Failed to generate test cases: {str(e)}"
            )
    except UnicodeEncodeError as ue:
        log = putlog("ReactJira")
        log.error(f"React Unicode encoding error: {ue}")
        raise HTTPException(
            status_code=500, detail=f"Unicode encoding error: {str(ue)}"
        )
    except Exception as e:
        log = putlog("ReactJira")
        log.error(f"React generate from Jira error: {e}", exc_info=True)
        error_msg = str(e) if str(e) else "Unknown error occurred"
        raise HTTPException(
            status_code=500, detail=f"Jira generation failed: {error_msg}"
        )


@router.post("/test-jira-generation")
async def test_jira_generation():
    try:
        log = putlog("TestJira")
        log.info("Test: Starting Jira generation test")
        from api.enhanced_jira_routes import get_jira_story_details_enhanced

        story_details = get_jira_story_details_enhanced("SDLCP-1")
        log.info(f"Test: Got story details: {story_details.get('Key', 'Unknown')}")
        from api.enhanced_jira_routes import generate_jira_test_cases_enhanced

        clean_story_details = {}
        for key, value in story_details.items():
            if value is None:
                clean_story_details[key] = ""
            elif hasattr(value, "__iter__") and (not isinstance(value, (str, bytes))):
                clean_story_details[key] = str(value)
            else:
                clean_story_details[key] = str(value)
        request_data = {
            "formatted_user_story": {
                "Story id": clean_story_details.get("Key", "SDLCP-1"),
                "title": clean_story_details.get("Summary", "No title"),
                "description": clean_story_details.get("Description", ""),
                "acceptance_criteria": clean_story_details.get(
                    "AcceptanceCriteria", ""
                ),
                "Processed story format": clean_story_details.get(
                    "Description", clean_story_details.get("Summary", "No description")
                ),
            },
            "uploaded_context": "",
            "test_config": {"num_test_cases": 5},
            "domain": "",
            "sub_domain": "",
        }
        log.info("Test: Calling generate_jira_test_cases_enhanced")
        log.info(f"Test: Request data keys: {list(request_data.keys())}")
        log.info(
            f"Test: Formatted user story keys: {list(request_data['formatted_user_story'].keys())}"
        )
        log.info(
            f"Test: Description type: {type(request_data['formatted_user_story']['description'])}"
        )
        log.info(
            f"Test: Description value: {request_data['formatted_user_story']['description']}"
        )
        result = generate_jira_test_cases_enhanced(request_data)
        log.info("Test: Successfully generated test cases")
        return {"success": True, "result": result}
    except HTTPException as he:
        log = putlog("TestJira")
        log.error(f"Test HTTPException: {he}")
        log.error(f"Test HTTPException status: {he.status_code}")
        log.error(f"Test HTTPException detail: '{he.detail}'")
        return {
            "success": False,
            "error": f"HTTPException: {he.detail}",
            "status_code": he.status_code,
        }
    except Exception as e:
        log = putlog("TestJira")
        log.error(f"Test error: {e}", exc_info=True)
        log.error(f"Test error type: {type(e)}")
        log.error(f"Test error args: {e.args}")
        log.error(f"Test error repr: {repr(e)}")
        error_msg = str(e) if str(e) else f"Empty exception of type {type(e)}"
        return {"success": False, "error": error_msg, "error_type": str(type(e))}


@router.post("/amplify-tests")
async def react_amplify_tests(
    request: ReactAmplifyTestsRequest,
    raw_request: Request,
    index_name: str = Query("test_jira", description="Azure index name"),
):
    try:
        log = putlog("ReactAmplify")
        log.info(
            f"React: Amplify tests - {request.user_story_id} in index {index_name}"
        )
        if request.domain:
            log.info(f"React: Domain specified: {request.domain}")
        if request.test_case_issue_type:
            log.info(f"React: Test case issue type: {request.test_case_issue_type}")
        from api.amplify_utils import (
            Fetch_User_Story,
            Optimizer_US_TC,
            Save_JSON_And_Update_Vector,
        )

        (existing_data, message) = Fetch_User_Story(request.user_story_id)
        if not existing_data:
            return {
                "success": False,
                "message": message or "No data found for this user story ID.",
                "user_story_id": request.user_story_id,
                "user_story_title": "",
                "user_story_description": "",
                "acceptance_criteria": [],
                "existing_test_cases": [],
                "missing_test_cases": [],
                "additional_test_cases": [],
                "accessibility_test_cases": [],
            }
        user_story = existing_data.get("user_stories", [{}])[0]
        user_story_id = request.user_story_id
        user_story_title = user_story.get(
            "title", user_story.get("user_story_title", "")
        )
        user_story_description = user_story.get(
            "description", user_story.get("user_story_description", "")
        )
        acceptance_criteria = user_story.get("acceptance_criteria", [])
        all_test_cases = user_story.get("test_cases", [])
        if isinstance(acceptance_criteria, str):
            acceptance_criteria = (
                acceptance_criteria.split("\n") if acceptance_criteria else []
            )
        json_data = {
            "user_stories": [
                {
                    "user_story_id": user_story_id,
                    "title": user_story_title,
                    "description": user_story_description,
                    "acceptance_criteria": acceptance_criteria,
                    "test_cases": all_test_cases,
                }
            ]
        }
        preset = request.preset or "basic"
        test_config = create_test_config_from_preset(
            preset, request.testCasesCount, request.test_types, request.sub_types
        )
        log.info(f"React Amplify: Using test_config: {test_config}")
        log.info("Calling Optimizer_US_TC...")
        (optimized_json_data, resp1, resp2, resp3) = Optimizer_US_TC(
            json_data,
            additional_context=request.additional_context or "",
            domain=request.domain,
            test_config=test_config,
        )
        missing_test_cases = resp1 if isinstance(resp1, list) else []
        edge_test_cases = resp2 if isinstance(resp2, list) else []
        accessibility_test_cases = resp3 if isinstance(resp3, list) else []

        def ensure_complete_test_case_fields(test_cases):
            timestamp = (
                user_story_id.replace("US_", "")
                if user_story_id.startswith("US_")
                else user_story_id
            )
            for idx, tc in enumerate(test_cases, 1):
                tc["test_case_id"] = (
                    tc.get("test_case_id") or tc.get("id") or f"TC_US_{timestamp}_{idx}"
                )
                tc["user_story_id"] = user_story_id
                tc["test_case_title"] = (
                    tc.get("test_case_title") or tc.get("title") or f"Test Case {idx}"
                )
                tc["test_case_description"] = (
                    tc.get("test_case_description") or tc.get("description") or ""
                )
                tc["test_priority"] = (
                    tc.get("test_priority") or tc.get("priority") or "High"
                )
                tc["test_type"] = tc.get("test_type") or tc.get("type") or "Functional"
                tc["test_tag"] = tc.get("test_tag") or tc.get("tag") or "smoke"
                tc["sub_type"] = (
                    tc.get("sub_type")
                    or tc.get("scenario")
                    or tc.get("subtype")
                    or "positive"
                )
                tc["status"] = tc.get("status") or "Pending"
                preconditions = tc.get("preconditions", [])
                if not isinstance(preconditions, list):
                    if preconditions:
                        tc["preconditions"] = (
                            [preconditions] if isinstance(preconditions, str) else []
                        )
                    else:
                        tc["preconditions"] = []
                tc["test_data"] = tc.get("test_data") or {}
                tc["expected_result"] = (
                    tc.get("expected_result") or tc.get("expected") or ""
                )
                tc["actual_result"] = tc.get("actual_result") or ""
                test_steps = tc.get("test_steps")
                if not test_steps:
                    tc["test_steps"] = {"plain_english": [], "bdd": []}
                elif isinstance(test_steps, list):
                    tc["test_steps"] = {"plain_english": test_steps, "bdd": []}
                elif isinstance(test_steps, dict):
                    plain_english = (
                        test_steps.get("plain_english") or test_steps.get("steps") or []
                    )
                    bdd = test_steps.get("bdd") or test_steps.get("bdd_steps") or []
                    if isinstance(plain_english, str):
                        plain_english = [
                            s.strip() for s in plain_english.split("\n") if s.strip()
                        ]
                    if isinstance(bdd, str):
                        bdd = [s.strip() for s in bdd.split("\n") if s.strip()]
                    tc["test_steps"] = {
                        "plain_english": (
                            plain_english if isinstance(plain_english, list) else []
                        ),
                        "bdd": bdd if isinstance(bdd, list) else [],
                    }
                else:
                    tc["test_steps"] = {"plain_english": [], "bdd": []}
            return test_cases

        missing_test_cases = ensure_complete_test_case_fields(missing_test_cases)
        edge_test_cases = ensure_complete_test_case_fields(edge_test_cases)
        accessibility_test_cases = ensure_complete_test_case_fields(
            accessibility_test_cases
        )
        all_test_cases = ensure_complete_test_case_fields(all_test_cases)
        log.info(
            f"Optimizer complete: {len(missing_test_cases)} missing, {len(edge_test_cases)} edge, {len(accessibility_test_cases)} accessibility test cases"
        )
        if request.additional_context:
            try:
                (file_path, sheets) = Save_JSON_And_Update_Vector(
                    optimized_json_data, user_story_id, request.additional_context
                )
                log.info(f"Saved optimized data to {file_path}")
                
                try:
                    from api.unified_vector_service import get_unified_vector_service
                    unified_service = get_unified_vector_service()
                    test_cases_to_index = optimized_json_data.get("user_stories", [{}])[0].get("test_cases", [])
                    if test_cases_to_index:
                        idx_result = unified_service.save_to_index(
                            test_cases_data=test_cases_to_index,
                            index_name="test_jira",
                            context_content=request.additional_context or "Amplify Tests Generation",
                            metadata={"sub_process": "amplify", "user_story_id": user_story_id},
                            user_story_id=user_story_id
                        )
                        log.info(f"Updated index 'test_jira' with {len(test_cases_to_index)} test cases: {idx_result.get('success')}")
                except Exception as idx_err:
                    log.warning(f"Failed to update index: {idx_err}")

            except Exception as save_err:
                log.warning(f"Failed to save optimized data: {save_err}")
        
        try:
            amplified_count = len(missing_test_cases) + len(edge_test_cases) + len(accessibility_test_cases)
            track_test_case_generation(
                source="amplify",
                test_case_count=amplified_count,
                user_story_id=user_story_id,
                domain=request.domain,
                username=get_current_username(raw_request)
            )
            clear_pattern("insights")
        except Exception as track_error:
            log.warning(f"Metrics tracking failed (non-fatal): {track_error}")
        
        return {
            "success": True,
            "message": "Test case optimization complete",
            "user_story_id": user_story_id,
            "user_story_title": user_story_title,
            "user_story_description": user_story_description,
            "acceptance_criteria": acceptance_criteria,
            "existing_test_cases": all_test_cases,
            "missing_test_cases": missing_test_cases,
            "additional_test_cases": edge_test_cases,
            "accessibility_test_cases": accessibility_test_cases,
        }
    except Exception as e:
        log = putlog("ReactAmplify")
        log.error(f"React amplify tests error: {e}")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/coverage-analysis")
async def react_coverage_analysis(
    user_story_id: str,
    index_name: str = Query("test_jira", description="Azure index name"),
):
    key = f"api_coverage:{user_story_id}:{index_name}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        log = putlog("ReactCoverage")
        log.info(f"React: Coverage analysis - {user_story_id} in index {index_name}")
        all_test_cases = []
        acceptance_criteria = []
        user_story_title = ""
        user_story_description = ""
        seen_criteria = set()
        data_source = ""
        BASE_DIR = os.path.dirname(os.path.dirname(__file__))
        json_file_path = os.path.join(
            BASE_DIR,
            "jsonfiles",
            "final_test_cases_jsons",
            f"{user_story_id}_final_testcases_output.json",
        )
        log.info(
            f"Step 1: Checking local JSON file for {user_story_id}: {json_file_path}"
        )
        json_data_found = False
        if os.path.exists(json_file_path):
            try:
                with open(json_file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    if "user_stories" in data:
                        stories = data.get("user_stories", [])
                        for story in stories:
                            if story.get("user_story_id") == user_story_id:
                                if not user_story_title:
                                    user_story_title = story.get(
                                        "title", story.get("user_story_title", "")
                                    )
                                if not user_story_description:
                                    user_story_description = story.get(
                                        "description",
                                        story.get("user_story_description", ""),
                                    )
                                criteria = story.get("acceptance_criteria", [])
                                if isinstance(criteria, str):
                                    try:
                                        criteria = json.loads(criteria)
                                    except:
                                        criteria = [criteria] if criteria else []
                                if isinstance(criteria, list):
                                    for c in criteria:
                                        if c and c not in seen_criteria:
                                            acceptance_criteria.append(c)
                                            seen_criteria.add(c)
                                test_cases = story.get("test_cases", [])
                                if isinstance(test_cases, list):
                                    all_test_cases.extend(test_cases)
                    if "test_case" in data:
                        test_case_data = data.get("test_case", {})
                        if isinstance(test_case_data, dict):
                            if "user_stories" in test_case_data:
                                for story in test_case_data.get("user_stories", []):
                                    if story.get("user_story_id") == user_story_id:
                                        criteria = story.get("acceptance_criteria", [])
                                        if isinstance(criteria, str):
                                            try:
                                                criteria = json.loads(criteria)
                                            except:
                                                criteria = (
                                                    [criteria] if criteria else []
                                                )
                                        if isinstance(criteria, list):
                                            for c in criteria:
                                                if c and c not in seen_criteria:
                                                    acceptance_criteria.append(c)
                                                    seen_criteria.add(c)
                                        test_cases = story.get("test_cases", [])
                                        if isinstance(test_cases, list):
                                            all_test_cases.extend(test_cases)
                json_data_found = True
                if not data_source:
                    data_source = "JSON files"
                log.info(f"Found data in JSON file: {json_file_path}")
                if acceptance_criteria:
                    log.info(
                        f"Found {len(acceptance_criteria)} acceptance criteria from JSON"
                    )
            except Exception as e:
                log.warning(f"Error reading JSON file {json_file_path}: {e}")
        if not json_data_found or (not acceptance_criteria and (not all_test_cases)):
            if not json_data_found:
                log.info(
                    f"Step 2: Checking vector database for user_story_id: {user_story_id}"
                )
            else:
                log.info(
                    f"Step 2: JSON found but missing data, checking vector database for user_story_id: {user_story_id}"
                )
            from azure.core.credentials import AzureKeyCredential
            from azure.search.documents import SearchClient

            from api.app_utils import _get_azure_search_config
            asc = _get_azure_search_config()
            search_service = asc["service_name"]
            api_key = asc["admin_key"]
            if not search_service or not api_key:
                raise HTTPException(
                    status_code=500, detail="Azure Search configuration not found"
                )
            endpoint = f"https://{search_service}.search.windows.net"
            credential = AzureKeyCredential(api_key)
            search_client = SearchClient(
                endpoint=endpoint, index_name=index_name, credential=credential
            )
            filter_query = f"user_story_id eq '{user_story_id}'"
            log.info(f"Searching with filter: {filter_query}")
            search_results_list = []
            try:
                search_results = search_client.search(
                    search_text=user_story_id,
                    filter=filter_query,
                    select=["*"],
                    top=1000,
                )
                search_results_list = list(search_results)
                log.info(
                    f"Found {len(search_results_list)} documents in vector database"
                )
                if not search_results_list:
                    search_results = search_client.search(
                        search_text="*", filter=filter_query, select=["*"], top=1000
                    )
                    search_results_list = list(search_results)
                    log.info(f"Retry search found {len(search_results_list)} documents")
                if search_results_list:
                    if not data_source:
                        data_source = "Vector database (user_story_id)"
                    for doc in search_results_list:
                        doc_dict = dict(doc)
                        doc_user_story_id = doc_dict.get("user_story_id", "")
                        if doc_user_story_id == user_story_id:
                            if not user_story_title:
                                user_story_title = doc_dict.get(
                                    "user_story_title", doc_dict.get("title", "")
                                )
                            if not user_story_description:
                                user_story_description = doc_dict.get(
                                    "user_story_description",
                                    doc_dict.get("description", ""),
                                )
                            test_case_title = (
                                doc_dict.get("test_case_title")
                                or doc_dict.get("title")
                                or ""
                            )
                            test_case_desc = (
                                doc_dict.get("test_case_description")
                                or doc_dict.get("description")
                                or ""
                            )
                            if test_case_title or test_case_desc:
                                test_case = {
                                    "test_case_title": test_case_title,
                                    "test_case_description": test_case_desc,
                                    "expected_result": doc_dict.get(
                                        "expected_result", ""
                                    ),
                                    "test_steps": doc_dict.get(
                                        "test_steps",
                                        doc_dict.get("test_steps_plain_english", {}),
                                    ),
                                }
                                all_test_cases.append(test_case)
                        content_str = doc_dict.get("content", "")
                        if content_str:
                            try:
                                if isinstance(content_str, str):
                                    content_data = json.loads(content_str)
                                else:
                                    content_data = content_str
                                if isinstance(content_data, dict):
                                    if "user_stories" in content_data:
                                        for story in content_data.get(
                                            "user_stories", []
                                        ):
                                            story_id = story.get("user_story_id", "")
                                            doc_user_story_id = doc_dict.get(
                                                "user_story_id", ""
                                            )
                                            if (
                                                story_id == user_story_id
                                                or doc_user_story_id == user_story_id
                                            ):
                                                if not user_story_title:
                                                    user_story_title = story.get(
                                                        "title",
                                                        story.get(
                                                            "user_story_title", ""
                                                        ),
                                                    )
                                                if not user_story_description:
                                                    user_story_description = story.get(
                                                        "description",
                                                        story.get(
                                                            "user_story_description", ""
                                                        ),
                                                    )
                                                criteria = story.get(
                                                    "acceptance_criteria", []
                                                )
                                                if isinstance(criteria, str):
                                                    try:
                                                        criteria = json.loads(criteria)
                                                    except:
                                                        criteria = (
                                                            [criteria]
                                                            if criteria
                                                            else []
                                                        )
                                                if isinstance(criteria, list):
                                                    for c in criteria:
                                                        if c and c not in seen_criteria:
                                                            acceptance_criteria.append(
                                                                c
                                                            )
                                                            seen_criteria.add(c)
                                                test_cases = story.get("test_cases", [])
                                                if isinstance(test_cases, str):
                                                    try:
                                                        test_cases = json.loads(
                                                            test_cases
                                                        )
                                                    except:
                                                        test_cases = []
                                                if isinstance(test_cases, list):
                                                    all_test_cases.extend(test_cases)
                                    elif "acceptance_criteria" in content_data:
                                        criteria = content_data.get(
                                            "acceptance_criteria", []
                                        )
                                        if isinstance(criteria, str):
                                            try:
                                                criteria = json.loads(criteria)
                                            except:
                                                criteria = (
                                                    [criteria] if criteria else []
                                                )
                                        if isinstance(criteria, list):
                                            for c in criteria:
                                                if c and c not in seen_criteria:
                                                    acceptance_criteria.append(c)
                                                    seen_criteria.add(c)
                                    elif "preconditions_text" in content_data:
                                        preconditions_text = content_data.get(
                                            "preconditions_text", ""
                                        )
                                        if preconditions_text:
                                            if isinstance(preconditions_text, str):
                                                try:
                                                    parsed = json.loads(
                                                        preconditions_text
                                                    )
                                                    if isinstance(parsed, list):
                                                        criteria = [
                                                            str(c)
                                                            .strip()
                                                            .strip('"')
                                                            .strip("'")
                                                            for c in parsed
                                                            if c
                                                        ]
                                                    else:
                                                        criteria = [
                                                            str(preconditions_text)
                                                            .strip()
                                                            .strip('"')
                                                            .strip("'")
                                                        ]
                                                except:
                                                    criteria = [
                                                        str(preconditions_text)
                                                        .strip()
                                                        .strip('"')
                                                        .strip("'")
                                                    ]
                                            elif isinstance(preconditions_text, list):
                                                criteria = [
                                                    str(c).strip().strip('"').strip("'")
                                                    for c in preconditions_text
                                                    if c
                                                ]
                                            else:
                                                criteria = []
                                            if isinstance(criteria, list):
                                                for c in criteria:
                                                    if c and c not in seen_criteria:
                                                        acceptance_criteria.append(c)
                                                        seen_criteria.add(c)
                                    if not acceptance_criteria:
                                        for key in [
                                            "acceptance_criteria",
                                            "acceptance_criteria_list",
                                            "criteria",
                                            "preconditions_text",
                                        ]:
                                            criteria = content_data.get(key, [])
                                            if criteria:
                                                if isinstance(criteria, str):
                                                    if key == "preconditions_text":
                                                        try:
                                                            parsed = json.loads(
                                                                criteria
                                                            )
                                                            if isinstance(parsed, list):
                                                                criteria = [
                                                                    str(c)
                                                                    .strip()
                                                                    .strip('"')
                                                                    .strip("'")
                                                                    for c in parsed
                                                                    if c
                                                                ]
                                                            else:
                                                                criteria = [
                                                                    str(criteria)
                                                                    .strip()
                                                                    .strip('"')
                                                                    .strip("'")
                                                                ]
                                                        except:
                                                            criteria = [
                                                                str(criteria)
                                                                .strip()
                                                                .strip('"')
                                                                .strip("'")
                                                            ]
                                                    else:
                                                        try:
                                                            criteria = json.loads(
                                                                criteria
                                                            )
                                                        except:
                                                            criteria = (
                                                                [criteria]
                                                                if criteria
                                                                else []
                                                            )
                                                if isinstance(criteria, list):
                                                    for c in criteria:
                                                        if c and c not in seen_criteria:
                                                            acceptance_criteria.append(
                                                                c
                                                            )
                                                            seen_criteria.add(c)
                                                    break
                            except json.JSONDecodeError as e:
                                log.warning(f"Failed to parse content JSON: {e}")
                        criteria_from_doc = doc_dict.get("acceptance_criteria", [])
                        if not criteria_from_doc:
                            preconditions_text = doc_dict.get("preconditions_text", "")
                            if preconditions_text:
                                if isinstance(preconditions_text, str):
                                    try:
                                        parsed = json.loads(preconditions_text)
                                        if isinstance(parsed, list):
                                            criteria_from_doc = [
                                                str(c).strip().strip('"').strip("'")
                                                for c in parsed
                                                if c
                                            ]
                                        else:
                                            criteria_from_doc = [
                                                str(preconditions_text)
                                                .strip()
                                                .strip('"')
                                                .strip("'")
                                            ]
                                    except:
                                        criteria_from_doc = [
                                            str(preconditions_text)
                                            .strip()
                                            .strip('"')
                                            .strip("'")
                                        ]
                                elif isinstance(preconditions_text, list):
                                    criteria_from_doc = [
                                        str(c).strip().strip('"').strip("'")
                                        for c in preconditions_text
                                        if c
                                    ]
                        if criteria_from_doc:
                            if isinstance(criteria_from_doc, str):
                                try:
                                    criteria_from_doc = json.loads(criteria_from_doc)
                                except:
                                    criteria_from_doc = (
                                        [criteria_from_doc] if criteria_from_doc else []
                                    )
                            if isinstance(criteria_from_doc, list):
                                for c in criteria_from_doc:
                                    if c and c not in seen_criteria:
                                        acceptance_criteria.append(c)
                                        seen_criteria.add(c)
                        metadata_str = doc_dict.get("metadata", "")
                        if metadata_str and isinstance(metadata_str, str):
                            try:
                                metadata_data = json.loads(metadata_str)
                                if isinstance(metadata_data, dict):
                                    criteria_from_metadata = metadata_data.get(
                                        "acceptance_criteria", []
                                    )
                                    if not criteria_from_metadata:
                                        preconditions_text = metadata_data.get(
                                            "preconditions_text", ""
                                        )
                                        if preconditions_text:
                                            if isinstance(preconditions_text, str):
                                                try:
                                                    parsed = json.loads(
                                                        preconditions_text
                                                    )
                                                    if isinstance(parsed, list):
                                                        criteria_from_metadata = [
                                                            str(c)
                                                            .strip()
                                                            .strip('"')
                                                            .strip("'")
                                                            for c in parsed
                                                            if c
                                                        ]
                                                    else:
                                                        criteria_from_metadata = [
                                                            str(preconditions_text)
                                                            .strip()
                                                            .strip('"')
                                                            .strip("'")
                                                        ]
                                                except:
                                                    criteria_from_metadata = [
                                                        str(preconditions_text)
                                                        .strip()
                                                        .strip('"')
                                                        .strip("'")
                                                    ]
                                            elif isinstance(preconditions_text, list):
                                                criteria_from_metadata = [
                                                    str(c).strip().strip('"').strip("'")
                                                    for c in preconditions_text
                                                    if c
                                                ]
                                    if isinstance(criteria_from_metadata, str):
                                        try:
                                            criteria_from_metadata = json.loads(
                                                criteria_from_metadata
                                            )
                                        except:
                                            criteria_from_metadata = (
                                                [criteria_from_metadata]
                                                if criteria_from_metadata
                                                else []
                                            )
                                    if isinstance(criteria_from_metadata, list):
                                        for c in criteria_from_metadata:
                                            if c and c not in seen_criteria:
                                                acceptance_criteria.append(c)
                                                seen_criteria.add(c)
                            except:
                                pass
                        if doc_dict.get("user_story_id") == user_story_id:
                            if not user_story_title:
                                user_story_title = doc_dict.get(
                                    "user_story_title", doc_dict.get("title", "")
                                )
                            if not user_story_description:
                                user_story_description = doc_dict.get(
                                    "user_story_description",
                                    doc_dict.get("description", ""),
                                )
            except Exception as e:
                log.warning(f"Vector database search failed: {e}")
        if not isinstance(acceptance_criteria, list):
            acceptance_criteria = []
        acceptance_criteria = list(set(acceptance_criteria))
        log.info(
            f"Found {len(acceptance_criteria)} acceptance criteria and {len(all_test_cases)} test cases from {data_source}"
        )
        if not acceptance_criteria and (not all_test_cases):
            result = {
                "success": False,
                "user_story_id": user_story_id,
                "total_requirements": 0,
                "covered_requirements": [],
                "not_covered_requirements": [],
                "total_test_cases": 0,
                "message": "No data found for this user story ID or test case ID in JSON files or vector database.",
            }
            cache_set(key, result)
            return result
        if not acceptance_criteria and all_test_cases:
            log.info(
                "No acceptance criteria found, using default for coverage analysis"
            )
            acceptance_criteria = [
                "Ensure system functionality meets requirements defined in test cases"
            ]
            if not data_source:
                data_source = "Default (Fallback)"
        covered_criteria_set = analyze_acceptance_criteria_coverage(
            all_test_cases, acceptance_criteria
        )
        covered_requirements = []
        not_covered_requirements = []
        for criteria in acceptance_criteria:
            if criteria in covered_criteria_set:
                covered_requirements.append(
                    {"requirement": criteria, "title": criteria}
                )
            else:
                not_covered_requirements.append(
                    {"requirement": criteria, "title": criteria}
                )
        log.info(
            f"Coverage analysis complete: {len(covered_requirements)} covered, {len(not_covered_requirements)} not covered"
        )
        result = {
            "success": True,
            "user_story_id": user_story_id,
            "user_story_title": user_story_title,
            "user_story_description": user_story_description,
            "total_requirements": len(acceptance_criteria),
            "covered_requirements": covered_requirements,
            "not_covered_requirements": not_covered_requirements,
            "total_test_cases": len(all_test_cases),
            "all_test_cases": all_test_cases,
        }
        cache_set(key, result)
        return result
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactCoverage")
        log.error(f"React coverage analysis error: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to analyze coverage: {str(e)}"
        )


@router.get("/duplication-analysis")
async def react_duplication_analysis_get(
    index_name: str = Query("test_jira", description="Azure index name"),
    similarity_threshold: float = Query(0.1, description="Similarity threshold (0-1)"),
    max_results: int = Query(50, description="Maximum number of results"),
    debug_mode: bool = Query(False, description="Enable debug mode"),
):
    return await _run_duplication_analysis(
        index_name, similarity_threshold, max_results, debug_mode
    )


@router.post("/duplication-analysis")
async def react_duplication_analysis_post(request: dict):
    index_name = request.get("index_name", "test_jira")
    similarity_threshold = request.get("similarity_threshold", 0.1)
    max_results = request.get("max_results", 50)
    debug_mode = request.get("debug_mode", False)
    return await _run_duplication_analysis(
        index_name, similarity_threshold, max_results, debug_mode
    )


async def _run_duplication_analysis(
    index_name: str, similarity_threshold: float, max_results: int, debug_mode: bool
):
    try:
        log = putlog("ReactDuplication")
        log.info("React: Duplication analysis using poc similarity logic")
        log.info(f"Starting poc similarity analysis for index: {index_name}")
        import time

        documents = get_documents_from_index(index_name)
        if not documents:
            return {
                "success": False,
                "error": f"No documents found in index {index_name}",
                "duplicate_groups": [],
                "total_duplicates": 0,
                "total_test_cases": 0,
            }
        log.info(f"Found {len(documents)} documents in index {index_name}")
        valid_documents = []
        for doc in documents:
            has_test_case_data = (
                doc.get("test_case_title")
                or doc.get("test_case_id")
                or doc.get("test_case_description")
            )
            if has_test_case_data:
                valid_documents.append(doc)
            else:
                log.debug(
                    f"Skipping document {doc.get('id', 'unknown')} - no test case data"
                )
        log.info(f"Filtered to {len(valid_documents)} documents with test case data")
        similarities = []
        for i in range(len(valid_documents)):
            for j in range(i + 1, len(valid_documents)):
                doc1 = valid_documents[i]
                doc2 = valid_documents[j]
                embedding1 = doc1.get("embedding", []) or doc1.get("content_vector", [])
                embedding2 = doc2.get("embedding", []) or doc2.get("content_vector", [])
                if (
                    embedding1
                    and embedding2
                    and (len(embedding1) == len(embedding2))
                    and (len(embedding1) > 0)
                ):
                    similarity = calculate_cosine_similarity(embedding1, embedding2)
                else:
                    text1 = f"{doc1.get('test_case_title', '')} {doc1.get('test_case_description', '')} {doc1.get('expected_result', '')}"
                    text2 = f"{doc2.get('test_case_title', '')} {doc2.get('test_case_description', '')} {doc2.get('expected_result', '')}"
                    similarity = fast_cosine_similarity(text1, text2)
                if similarity >= similarity_threshold:

                    def safe_get(doc, field, default=""):
                        value = doc.get(field, default)
                        return value if value is not None else default

                    doc1_data = {
                        "title": safe_get(doc1, "test_case_title"),
                        "test_case_title": safe_get(doc1, "test_case_title"),
                        "description": safe_get(doc1, "test_case_description"),
                        "test_case_description": safe_get(
                            doc1, "test_case_description"
                        ),
                        "test_steps": safe_get(doc1, "test_steps_plain_english"),
                        "expected_result": safe_get(doc1, "expected_result"),
                        "user_story_id": safe_get(doc1, "user_story_id"),
                        "preconditions": doc1.get("preconditions", []),
                        "preconditions_text": safe_get(doc1, "preconditions_text", ""),
                    }
                    doc2_data = {
                        "title": safe_get(doc2, "test_case_title"),
                        "test_case_title": safe_get(doc2, "test_case_title"),
                        "description": safe_get(doc2, "test_case_description"),
                        "test_case_description": safe_get(
                            doc2, "test_case_description"
                        ),
                        "test_steps": safe_get(doc2, "test_steps_plain_english"),
                        "expected_result": safe_get(doc2, "expected_result"),
                        "user_story_id": safe_get(doc2, "user_story_id"),
                        "preconditions": doc2.get("preconditions", []),
                        "preconditions_text": safe_get(doc2, "preconditions_text", ""),
                    }
                    component_similarities = {}
                    try:
                        title1 = doc1_data.get("title", "") or doc1_data.get(
                            "test_case_title", ""
                        )
                        title2 = doc2_data.get("title", "") or doc2_data.get(
                            "test_case_title", ""
                        )
                        if title1 and title2:
                            component_similarities["title"] = calculate_text_similarity(
                                title1, title2
                            )
                        desc1 = doc1_data.get("description", "") or doc1_data.get(
                            "test_case_description", ""
                        )
                        desc2 = doc2_data.get("description", "") or doc2_data.get(
                            "test_case_description", ""
                        )
                        if desc1 and desc2:
                            component_similarities["description"] = (
                                calculate_text_similarity(desc1, desc2)
                            )
                        exp1 = doc1_data.get("expected_result", "")
                        exp2 = doc2_data.get("expected_result", "")
                        if exp1 and exp2:
                            component_similarities["expected_result"] = (
                                calculate_text_similarity(exp1, exp2)
                            )
                        prec1 = doc1_data.get("preconditions_text", "")
                        if not prec1 and doc1_data.get("preconditions"):
                            prec1_list = doc1_data.get("preconditions", [])
                            prec1 = (
                                " ".join([str(p) for p in prec1_list])
                                if isinstance(prec1_list, list)
                                else str(prec1_list)
                            )
                        prec2 = doc2_data.get("preconditions_text", "")
                        if not prec2 and doc2_data.get("preconditions"):
                            prec2_list = doc2_data.get("preconditions", [])
                            prec2 = (
                                " ".join([str(p) for p in prec2_list])
                                if isinstance(prec2_list, list)
                                else str(prec2_list)
                            )
                        if prec1 and prec2:
                            component_similarities["preconditions"] = (
                                calculate_text_similarity(prec1, prec2)
                            )
                        steps1 = doc1_data.get("test_steps", "")
                        steps2 = doc2_data.get("test_steps", "")
                        if steps1 and steps2:
                            steps1_str = (
                                " ".join([str(s) for s in steps1])
                                if isinstance(steps1, list)
                                else str(steps1)
                            )
                            steps2_str = (
                                " ".join([str(s) for s in steps2])
                                if isinstance(steps2, list)
                                else str(steps2)
                            )
                            component_similarities["test_steps"] = (
                                calculate_text_similarity(steps1_str, steps2_str)
                            )
                    except Exception as e:
                        log.warning(f"Error calculating component similarities: {e}")
                    similarity_result = {
                        "doc1_id": safe_get(doc1, "id"),
                        "doc2_id": safe_get(doc2, "id"),
                        "doc1_test_case_id": safe_get(doc1, "test_case_id"),
                        "doc2_test_case_id": safe_get(doc2, "test_case_id"),
                        "cosine_similarity": round(similarity, 4),
                        "similarity_score": round(similarity * 100, 2),
                        "component_similarities": component_similarities,
                        "doc1_data": doc1_data,
                        "doc2_data": doc2_data,
                    }
                    similarities.append(similarity_result)
        similarities.sort(key=lambda x: x["cosine_similarity"], reverse=True)
        similarities = similarities[:max_results]
        duplicate_groups = []
        processed_pairs = set()
        for sim in similarities:
            doc1_id = sim.get("doc1_id", "")
            doc2_id = sim.get("doc2_id", "")
            pair_key = tuple(sorted([doc1_id, doc2_id]))
            if pair_key not in processed_pairs:
                processed_pairs.add(pair_key)
                group = {
                    "original": {
                        "user_story_id": sim.get("doc1_data", {}).get(
                            "user_story_id", ""
                        ),
                        "test_case_id": sim.get("doc1_test_case_id", ""),
                        "id": doc1_id,
                        "test_case_title": sim.get("doc1_data", {}).get("title", ""),
                        "title": sim.get("doc1_data", {}).get("title", ""),
                        "test_case_description": sim.get("doc1_data", {}).get(
                            "description", ""
                        ),
                        "description": sim.get("doc1_data", {}).get("description", ""),
                        "expected_result": sim.get("doc1_data", {}).get(
                            "expected_result", ""
                        ),
                        "test_steps_plain_english": sim.get("doc1_data", {}).get(
                            "test_steps", []
                        ),
                        "test_steps": sim.get("doc1_data", {}).get("test_steps", []),
                        "preconditions": sim.get("doc1_data", {}).get(
                            "preconditions", []
                        ),
                        "preconditions_text": sim.get("doc1_data", {}).get(
                            "preconditions_text", ""
                        ),
                    },
                    "duplicates": [
                        {
                            "user_story_id": sim.get("doc2_data", {}).get(
                                "user_story_id", ""
                            ),
                            "test_case_id": sim.get("doc2_test_case_id", ""),
                            "id": doc2_id,
                            "test_case_title": sim.get("doc2_data", {}).get(
                                "title", ""
                            ),
                            "title": sim.get("doc2_data", {}).get("title", ""),
                            "test_case_description": sim.get("doc2_data", {}).get(
                                "description", ""
                            ),
                            "description": sim.get("doc2_data", {}).get(
                                "description", ""
                            ),
                            "expected_result": sim.get("doc2_data", {}).get(
                                "expected_result", ""
                            ),
                            "test_steps_plain_english": sim.get("doc2_data", {}).get(
                                "test_steps", []
                            ),
                            "test_steps": sim.get("doc2_data", {}).get(
                                "test_steps", []
                            ),
                            "preconditions": sim.get("doc2_data", {}).get(
                                "preconditions", []
                            ),
                            "preconditions_text": sim.get("doc2_data", {}).get(
                                "preconditions_text", ""
                            ),
                            "similarity_score": sim.get("similarity_score", 0),
                            "component_similarities": sim.get(
                                "component_similarities", {}
                            ),
                        }
                    ],
                    "max_similarity": sim.get("similarity_score", 0),
                    "cosine_similarity": sim.get("cosine_similarity", 0),
                }
                duplicate_groups.append(group)
        log.info(
            f"Completed poc similarity analysis: {len(duplicate_groups)} duplicate groups found"
        )
        return {
            "success": True,
            "duplicate_groups": duplicate_groups,
            "total_duplicates": len(similarities),
            "total_test_cases": len(documents),
            "similarities": similarities,
            "total_documents": len(documents),
            "total_comparisons": len(documents) * (len(documents) - 1) // 2,
            "similarities_shown": len(similarities),
            "debug_info": (
                {
                    "index_name": index_name,
                    "analysis_timestamp": time.time(),
                    "method": "simple_cosine_similarity",
                    "embedding_field": "embedding/content_vector",
                }
                if debug_mode
                else None
            ),
        }
    except Exception as e:
        log = putlog("ReactDuplication")
        log.error(f"React duplication analysis error: {e}")
        import traceback

        log.error(traceback.format_exc())
        raise HTTPException(
            status_code=500, detail=f"Error in duplication analysis: {str(e)}"
        )


@router.post("/compare-user-stories")
async def react_compare_user_stories(request: dict):
    try:
        log = putlog("ReactCompareStories")
        user_story_ids = request.get("user_story_ids", [])
        index_name = request.get("index_name", "test_jira")
        debug_mode = request.get("debug_mode", False)

        if not user_story_ids or len(user_story_ids) < 2:
            raise HTTPException(
                status_code=400,
                detail="At least two user story IDs are required for comparison"
            )

        log.info(f"React: Compare user stories - {user_story_ids} in index {index_name}")

        documents = get_documents_from_index(index_name)
        if not documents:
            return {
                "success": False,
                "error": f"No documents found in index {index_name}",
                "comparison_results": [],
                "total_test_cases": 0,
            }

        filtered_docs = []
        for doc in documents:
            doc_user_story_id = doc.get("user_story_id", "")
            if doc_user_story_id in user_story_ids:
                has_test_case_data = (
                    doc.get("test_case_title")
                    or doc.get("test_case_id")
                    or doc.get("test_case_description")
                )
                if has_test_case_data:
                    filtered_docs.append(doc)

        if not filtered_docs:
            return {
                "success": False,
                "error": f"No test cases found for the specified user stories",
                "comparison_results": [],
                "total_test_cases": 0,
            }

        log.info(f"Found {len(filtered_docs)} test cases for comparison")

        user_story_groups = {}
        for doc in filtered_docs:
            us_id = doc.get("user_story_id", "unknown")
            if us_id not in user_story_groups:
                user_story_groups[us_id] = []
            user_story_groups[us_id].append(doc)

        comparison_results = []
        processed_pairs = set()
        us_ids = list(user_story_groups.keys())

        for i in range(len(us_ids)):
            for j in range(i + 1, len(us_ids)):
                us1 = us_ids[i]
                us2 = us_ids[j]
                docs1 = user_story_groups[us1]
                docs2 = user_story_groups[us2]

                cross_similarities = []
                for doc1 in docs1:
                    for doc2 in docs2:
                        doc1_id = doc1.get("id", "")
                        doc2_id = doc2.get("id", "")
                        pair_key = tuple(sorted([doc1_id, doc2_id]))
                        if pair_key in processed_pairs:
                            continue
                        processed_pairs.add(pair_key)

                        embedding1 = doc1.get("embedding", []) or doc1.get("content_vector", [])
                        embedding2 = doc2.get("embedding", []) or doc2.get("content_vector", [])
                        if (
                            embedding1
                            and embedding2
                            and (len(embedding1) == len(embedding2))
                            and (len(embedding1) > 0)
                        ):
                            similarity = calculate_cosine_similarity(embedding1, embedding2)
                        else:
                            text1 = f"{doc1.get('test_case_title', '')} {doc1.get('test_case_description', '')} {doc1.get('expected_result', '')}"
                            text2 = f"{doc2.get('test_case_title', '')} {doc2.get('test_case_description', '')} {doc2.get('expected_result', '')}"
                            similarity = fast_cosine_similarity(text1, text2)

                        def safe_get(doc, field, default=""):
                            value = doc.get(field, default)
                            return value if value is not None else default

                        component_similarities = {}
                        try:
                            title1 = safe_get(doc1, "test_case_title")
                            title2 = safe_get(doc2, "test_case_title")
                            if title1 and title2:
                                component_similarities["title"] = calculate_text_similarity(title1, title2)

                            desc1 = safe_get(doc1, "test_case_description")
                            desc2 = safe_get(doc2, "test_case_description")
                            if desc1 and desc2:
                                component_similarities["description"] = calculate_text_similarity(desc1, desc2)

                            exp1 = safe_get(doc1, "expected_result")
                            exp2 = safe_get(doc2, "expected_result")
                            if exp1 and exp2:
                                component_similarities["expected_result"] = calculate_text_similarity(exp1, exp2)

                            steps1 = safe_get(doc1, "test_steps_plain_english")
                            steps2 = safe_get(doc2, "test_steps_plain_english")
                            if steps1 and steps2:
                                steps1_str = " ".join([str(s) for s in steps1]) if isinstance(steps1, list) else str(steps1)
                                steps2_str = " ".join([str(s) for s in steps2]) if isinstance(steps2, list) else str(steps2)
                                component_similarities["test_steps"] = calculate_text_similarity(steps1_str, steps2_str)
                        except Exception as e:
                            log.warning(f"Error calculating component similarities: {e}")

                        cross_similarities.append({
                            "doc1": {
                                "id": doc1_id,
                                "test_case_id": safe_get(doc1, "test_case_id"),
                                "user_story_id": us1,
                                "test_case_title": safe_get(doc1, "test_case_title"),
                                "test_case_description": safe_get(doc1, "test_case_description"),
                                "expected_result": safe_get(doc1, "expected_result"),
                                "test_steps": safe_get(doc1, "test_steps_plain_english"),
                                "preconditions": doc1.get("preconditions", []),
                                "preconditions_text": safe_get(doc1, "preconditions_text", ""),
                            },
                            "doc2": {
                                "id": doc2_id,
                                "test_case_id": safe_get(doc2, "test_case_id"),
                                "user_story_id": us2,
                                "test_case_title": safe_get(doc2, "test_case_title"),
                                "test_case_description": safe_get(doc2, "test_case_description"),
                                "expected_result": safe_get(doc2, "expected_result"),
                                "test_steps": safe_get(doc2, "test_steps_plain_english"),
                                "preconditions": doc2.get("preconditions", []),
                                "preconditions_text": safe_get(doc2, "preconditions_text", ""),
                            },
                            "cosine_similarity": round(similarity, 4),
                            "similarity_score": round(similarity * 100, 2),
                            "component_similarities": component_similarities,
                        })

                cross_similarities.sort(key=lambda x: x["cosine_similarity"], reverse=True)

                if cross_similarities:
                    avg_similarity = sum(s["cosine_similarity"] for s in cross_similarities) / len(cross_similarities)
                    max_similarity = max(s["cosine_similarity"] for s in cross_similarities)
                    high_similarity_count = len([s for s in cross_similarities if s["similarity_score"] >= 70])

                    comparison_results.append({
                        "user_story_1": us1,
                        "user_story_2": us2,
                        "test_case_count_1": len(docs1),
                        "test_case_count_2": len(docs2),
                        "total_comparisons": len(cross_similarities),
                        "average_similarity": round(avg_similarity * 100, 2),
                        "max_similarity": round(max_similarity * 100, 2),
                        "high_similarity_pairs": high_similarity_count,
                        "duplicate_pairs": cross_similarities[:20],
                    })

        comparison_results.sort(key=lambda x: x["max_similarity"], reverse=True)

        summary = {
            "total_user_stories": len(user_story_ids),
            "user_stories_with_data": len(user_story_groups),
            "total_test_cases": len(filtered_docs),
            "total_cross_comparisons": sum(r["total_comparisons"] for r in comparison_results),
            "potential_duplicates": sum(r["high_similarity_pairs"] for r in comparison_results),
        }

        log.info(f"Completed user story comparison: {len(comparison_results)} pairs analyzed")

        return {
            "success": True,
            "summary": summary,
            "comparison_results": comparison_results,
            "user_story_details": {
                us_id: {
                    "test_case_count": len(docs),
                    "test_cases": [
                        {
                            "test_case_id": d.get("test_case_id", ""),
                            "test_case_title": d.get("test_case_title", ""),
                        }
                        for d in docs
                    ],
                }
                for us_id, docs in user_story_groups.items()
            },
            "debug_info": (
                {
                    "index_name": index_name,
                    "user_story_ids": user_story_ids,
                    "filtered_document_count": len(filtered_docs),
                }
                if debug_mode
                else None
            ),
        }
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactCompareStories")
        log.error(f"React compare user stories error: {e}")
        import traceback
        log.error(traceback.format_exc())
        raise HTTPException(
            status_code=500, detail=f"Error comparing user stories: {str(e)}"
        )


@router.get("/user-stories-list")
async def react_get_user_stories_list(
    index_name: str = Query("test_jira", description="Azure index name")
):
    key = f"api_user_stories_list:{index_name}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        log = putlog("ReactUserStoriesList")
        log.info(f"React: Get unique user stories from index: {index_name}")
        documents = get_documents_from_index(index_name)
        if not documents:
            result = {
                "success": True,
                "user_stories": [],
                "total": 0,
                "message": f"No documents found in index {index_name}",
            }
            cache_set(key, result)
            return result

        user_stories_map = {}
        for doc in documents:
            us_id = doc.get("user_story_id", "")
            if not us_id:
                continue

            if us_id not in user_stories_map:
                user_stories_map[us_id] = {
                    "user_story_id": us_id,
                    "user_story_title": doc.get("user_story_title", ""),
                    "test_case_count": 0,
                    "sample_test_cases": [],
                }

            user_stories_map[us_id]["test_case_count"] += 1

            if len(user_stories_map[us_id]["sample_test_cases"]) < 3:
                user_stories_map[us_id]["sample_test_cases"].append({
                    "test_case_id": doc.get("test_case_id", ""),
                    "test_case_title": doc.get("test_case_title", ""),
                })

        user_stories = list(user_stories_map.values())
        user_stories.sort(key=lambda x: x["test_case_count"], reverse=True)

        log.info(f"React: Found {len(user_stories)} unique user stories in index {index_name}")
        result = {"success": True, "user_stories": user_stories, "total": len(user_stories)}
        cache_set(key, result)
        return result
    except Exception as e:
        log = putlog("ReactUserStoriesList")
        log.error(f"React: Error getting user stories list: {e}")
        return {"success": False, "user_stories": [], "total": 0, "error": str(e)}


@router.get("/stories-from-index")
async def react_get_stories_from_index(
    index_name: str = Query("test_jira", description="Azure index name")
):
    key = f"api_stories_from_index:{index_name}"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        log = putlog("ReactStoriesIndex")
        log.info(f"React: Get stories from index: {index_name}")
        documents = get_documents_from_index(index_name)
        if not documents:
            result = {
                "success": True,
                "stories": [],
                "total": 0,
                "message": f"No documents found in index {index_name}",
            }
            cache_set(key, result)
            return result
        stories = []
        for doc in documents:
            story = {
                "id": doc.get("id", ""),
                "user_story_id": doc.get("user_story_id", ""),
                "test_case_id": doc.get("test_case_id", ""),
                "title": doc.get("test_case_title", ""),
                "description": doc.get("test_case_description", ""),
                "expected_result": doc.get("expected_result", ""),
                "test_steps": doc.get("test_steps_plain_english", ""),
                "test_type": doc.get("test_type", ""),
                "scenario": doc.get("scenario", ""),
                "priority": doc.get("priority", ""),
            }
            stories.append(story)
        log.info(f"React: Retrieved {len(stories)} stories from index {index_name}")
        result = {"success": True, "stories": stories, "total": len(stories)}
        cache_set(key, result)
        return result
    except Exception as e:
        log = putlog("ReactStoriesIndex")
        log.error(f"React: Error getting stories from index: {e}")
        return {"success": False, "stories": [], "total": 0, "error": str(e)}


@router.post("/export-test-cases")
async def react_export_test_cases(request: ReactExportTestCasesRequest):
    try:
        log = putlog("ReactExport")
        index_name = request.index_name
        log.info(f"React: Export test cases from index: {index_name}")
        format_type = request.format
        include_metadata = request.include_metadata
        filters = request.filters or {}
        test_type_filter = filters.get("testType", "all")
        scenario_filter = filters.get("scenario", "all")
        priority_filter = filters.get("priority", "all")
        documents = get_documents_from_index(index_name)
        if not documents:
            raise HTTPException(
                status_code=404, detail=f"No documents found in index {index_name}"
            )
        test_cases = []
        for doc in documents:
            test_case = {
                "test_case_id": doc.get("test_case_id") or doc.get("id", ""),
                "user_story_id": doc.get("user_story_id", ""),
                "test_case_title": doc.get("test_case_title") or doc.get("title", ""),
                "test_case_description": doc.get("test_case_description")
                or doc.get("description", ""),
                "test_priority": doc.get("test_priority")
                or doc.get("priority", "Medium"),
                "test_type": doc.get("test_type") or doc.get("type", "Functional"),
                "scenario": doc.get("scenario") or doc.get("sub_type", "Positive"),
                "sub_type": doc.get("sub_type", ""),
                "test_tag": doc.get("test_tag") or doc.get("tag", ""),
                "status": doc.get("status", "Pending"),
                "preconditions": doc.get("preconditions", []),
                "test_steps": doc.get("test_steps_plain_english")
                or doc.get("test_steps", []),
                "expected_result": doc.get("expected_result", ""),
            }
            if include_metadata:
                test_case["metadata"] = {
                    "created_at": doc.get("created_at"),
                    "updated_at": doc.get("updated_at"),
                    "user_story_title": doc.get("user_story_title"),
                }
            if isinstance(test_case["test_steps"], str):
                try:
                    test_case["test_steps"] = json.loads(test_case["test_steps"])
                except (json.JSONDecodeError, ValueError):
                    test_case["test_steps"] = [test_case["test_steps"]]
            if not isinstance(test_case["preconditions"], list):
                test_case["preconditions"] = (
                    [test_case["preconditions"]] if test_case["preconditions"] else []
                )
            if isinstance(test_case["test_steps"], dict):
                test_case["test_steps"] = test_case["test_steps"].get(
                    "plain_english", []
                )
            if not isinstance(test_case["test_steps"], list):
                test_case["test_steps"] = []
            if test_type_filter != "all" and test_case["test_type"] != test_type_filter:
                continue
            if scenario_filter != "all" and test_case["scenario"] != scenario_filter:
                continue
            if (
                priority_filter != "all"
                and test_case["test_priority"] != priority_filter
            ):
                continue
            test_cases.append(test_case)
        log.info(f"Filtered to {len(test_cases)} test cases")
        if format_type == "json":
            output = json.dumps(
                {"test_cases": test_cases}, indent=2, ensure_ascii=False
            )
            return Response(
                content=output.encode("utf-8"),
                media_type="application/json",
                headers={
                    "Content-Disposition": f'''attachment; filename="test_cases_{datetime.now().strftime('%Y%m%d')}.json"'''
                },
            )
        elif format_type == "csv":
            if not test_cases:
                raise HTTPException(status_code=404, detail="No test cases to export")
            rows = []
            for tc in test_cases:
                row = {
                    "Test Case ID": tc.get("test_case_id", ""),
                    "User Story ID": tc.get("user_story_id", ""),
                    "Title": tc.get("test_case_title", ""),
                    "Description": tc.get("test_case_description", ""),
                    "Priority": tc.get("test_priority", ""),
                    "Type": tc.get("test_type", ""),
                    "Scenario": tc.get("scenario", ""),
                    "Sub Type": tc.get("sub_type", ""),
                    "Tag": tc.get("test_tag", ""),
                    "Status": tc.get("status", ""),
                    "Preconditions": "; ".join(tc.get("preconditions", [])),
                    "Test Steps": "; ".join(s.strip() if isinstance(s, str) else str(s).strip() for s in tc.get("test_steps", []) if s),
                    "Expected Result": str(tc.get("expected_result", "")).strip(),
                }
                rows.append(row)
            df = pd.DataFrame(rows)
            output = io.StringIO()
            df.to_csv(output, index=False, encoding="utf-8-sig")
            csv_content = output.getvalue()
            return Response(
                content=csv_content.encode("utf-8-sig"),
                media_type="text/csv",
                headers={
                    "Content-Disposition": f'''attachment; filename="test_cases_{datetime.now().strftime('%Y%m%d')}.csv"'''
                },
            )
        elif format_type == "excel":
            if not test_cases:
                raise HTTPException(status_code=404, detail="No test cases to export")
            rows = []
            for tc in test_cases:
                row = {
                    "Test Case ID": tc.get("test_case_id", ""),
                    "User Story ID": tc.get("user_story_id", ""),
                    "Title": tc.get("test_case_title", ""),
                    "Description": tc.get("test_case_description", ""),
                    "Priority": tc.get("test_priority", ""),
                    "Type": tc.get("test_type", ""),
                    "Scenario": tc.get("scenario", ""),
                    "Sub Type": tc.get("sub_type", ""),
                    "Tag": tc.get("test_tag", ""),
                    "Status": tc.get("status", ""),
                    "Preconditions": "; ".join(tc.get("preconditions", [])),
                    "Test Steps": "; ".join(s.strip() if isinstance(s, str) else str(s).strip() for s in tc.get("test_steps", []) if s),
                    "Expected Result": str(tc.get("expected_result", "")).strip(),
                }
                rows.append(row)
            df = pd.DataFrame(rows)
            output = io.BytesIO()
            with pd.ExcelWriter(output, engine="openpyxl") as writer:
                df.to_excel(writer, index=False, sheet_name="Test Cases")
            excel_content = output.getvalue()
            return Response(
                content=excel_content,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f'''attachment; filename="test_cases_{datetime.now().strftime('%Y%m%d')}.xlsx"'''
                },
            )
        elif format_type == "pdf":
            if not test_cases:
                raise HTTPException(status_code=404, detail="No test cases to export")
            try:
                from reportlab.lib import colors
                from reportlab.lib.enums import TA_CENTER
                from reportlab.lib.pagesizes import letter
                from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
                from reportlab.lib.units import inch
                from reportlab.platypus import (
                    Paragraph,
                    SimpleDocTemplate,
                    Spacer,
                    Table,
                    TableStyle,
                )

                buffer = io.BytesIO()
                doc = SimpleDocTemplate(
                    buffer,
                    pagesize=letter,
                    rightMargin=0.5 * inch,
                    leftMargin=0.5 * inch,
                )
                story = []
                styles = getSampleStyleSheet()
                title_style = ParagraphStyle(
                    "CustomTitle",
                    parent=styles["Heading1"],
                    fontSize=18,
                    textColor=colors.HexColor("#1e40af"),
                    spaceAfter=30,
                    alignment=TA_CENTER,
                )
                heading_style = ParagraphStyle(
                    "CustomHeading",
                    parent=styles["Heading2"],
                    fontSize=14,
                    textColor=colors.HexColor("#1e3a8a"),
                    spaceAfter=12,
                )
                story.append(Paragraph("Test Cases Export", title_style))
                story.append(Spacer(1, 0.2 * inch))
                info_text = f"<b>Export Date:</b> {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}<br/>"
                info_text += f"<b>Total Test Cases:</b> {len(test_cases)}<br/>"
                if test_type_filter != "all":
                    info_text += f"<b>Test Type:</b> {test_type_filter}<br/>"
                if scenario_filter != "all":
                    info_text += f"<b>Scenario:</b> {scenario_filter}<br/>"
                if priority_filter != "all":
                    info_text += f"<b>Priority:</b> {priority_filter}<br/>"
                story.append(Paragraph(info_text, styles["Normal"]))
                story.append(Spacer(1, 0.3 * inch))
                for idx, tc in enumerate(test_cases, 1):
                    if idx > 1:
                        story.append(Spacer(1, 0.2 * inch))
                    tc_title = f"Test Case {idx}: {tc.get('test_case_id', 'N/A')}"
                    story.append(Paragraph(tc_title, heading_style))
                    data = [
                        ["Field", "Value"],
                        ["Test Case ID", tc.get("test_case_id", "N/A")],
                        ["User Story ID", tc.get("user_story_id", "N/A")],
                        ["Title", tc.get("test_case_title", "N/A")],
                        ["Description", tc.get("test_case_description", "N/A")],
                        ["Priority", tc.get("test_priority", "N/A")],
                        ["Type", tc.get("test_type", "N/A")],
                        ["Scenario", tc.get("scenario", "N/A")],
                        ["Sub Type", tc.get("sub_type", "N/A")],
                        ["Tag", tc.get("test_tag", "N/A")],
                        ["Status", tc.get("status", "N/A")],
                    ]
                    if tc.get("preconditions"):
                        preconditions_text = "; ".join(tc.get("preconditions", []))
                        data.append(["Preconditions", preconditions_text])
                    if tc.get("test_steps"):
                        steps_text = "; ".join(tc.get("test_steps", []))
                        data.append(["Test Steps", steps_text])
                    if tc.get("expected_result"):
                        data.append(
                            ["Expected Result", tc.get("expected_result", "N/A")]
                        )
                    if include_metadata and tc.get("metadata"):
                        metadata = tc.get("metadata", {})
                        if metadata.get("created_at"):
                            data.append(["Created At", metadata.get("created_at")])
                        if metadata.get("updated_at"):
                            data.append(["Updated At", metadata.get("updated_at")])
                        if metadata.get("user_story_title"):
                            data.append(
                                ["User Story Title", metadata.get("user_story_title")]
                            )
                    table = Table(data, colWidths=[2 * inch, 4.5 * inch])
                    table.setStyle(
                        TableStyle(
                            [
                                (
                                    "BACKGROUND",
                                    (0, 0),
                                    (-1, 0),
                                    colors.HexColor("#3b82f6"),
                                ),
                                ("TEXTCOLOR", (0, 0), (-1, 0), colors.whitesmoke),
                                ("ALIGN", (0, 0), (-1, -1), "LEFT"),
                                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                                ("FONTSIZE", (0, 0), (-1, 0), 10),
                                ("BOTTOMPADDING", (0, 0), (-1, 0), 12),
                                ("BACKGROUND", (0, 1), (-1, -1), colors.beige),
                                ("GRID", (0, 0), (-1, -1), 1, colors.grey),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                                ("FONTSIZE", (0, 1), (-1, -1), 9),
                                (
                                    "ROWBACKGROUNDS",
                                    (0, 1),
                                    (-1, -1),
                                    [colors.white, colors.HexColor("#f8fafc")],
                                ),
                            ]
                        )
                    )
                    story.append(table)
                    if idx < len(test_cases):
                        story.append(Spacer(1, 0.3 * inch))
                doc.build(story)
                pdf_content = buffer.getvalue()
                buffer.close()
                return Response(
                    content=pdf_content,
                    media_type="application/pdf",
                    headers={
                        "Content-Disposition": f'''attachment; filename="test_cases_{datetime.now().strftime('%Y%m%d')}.pdf"'''
                    },
                )
            except ImportError:
                raise HTTPException(
                    status_code=500,
                    detail="PDF export requires 'reportlab' package. Please install it: pip install reportlab",
                )
            except Exception as e:
                log.error(f"PDF generation error: {e}", exc_info=True)
                raise HTTPException(
                    status_code=500, detail=f"Failed to generate PDF: {str(e)}"
                )
        else:
            raise HTTPException(
                status_code=400, detail=f"Unsupported format: {format_type}"
            )
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("ReactExport")
        log.error(f"React export error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Export failed: {str(e)}")


@router.get("/domains")
async def react_get_domains():
    key = "api_domains"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        result = get_domains()
        if isinstance(result, JSONResponse):
            import json

            result = json.loads(result.body.decode("utf-8"))
        cache_set(key, result)
        return result
    except Exception as e:
        log = putlog("DomainManagement")
        log.error(f"Error getting domains: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/domains")
async def react_save_domain(request: dict):
    try:
        result = create_domain(request)
        clear_pattern("api_domains")
        if isinstance(result, JSONResponse):
            import json

            return json.loads(result.body.decode("utf-8"))
        return result
    except Exception as e:
        log = putlog("DomainManagement")
        log.error(f"Error saving domain: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.put("/domains/{domain_name}")
async def react_update_domain(domain_name: str, request: dict):
    try:
        result = update_domain(domain_name, request)
        clear_pattern("api_domains")
        if isinstance(result, JSONResponse):
            import json

            return json.loads(result.body.decode("utf-8"))
        return result
    except Exception as e:
        log = putlog("DomainManagement")
        log.error(f"Error updating domain: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.delete("/domains/{domain_name}")
async def react_delete_domain(domain_name: str):
    try:
        result = delete_domain(domain_name)
        clear_pattern("api_domains")
        if isinstance(result, JSONResponse):
            import json

            return json.loads(result.body.decode("utf-8"))
        return result
    except Exception as e:
        log = putlog("DomainManagement")
        log.error(f"Error deleting domain: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/admins")
async def react_get_admin_users():
    key = "api_admins"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        log = putlog("AdminManagement")
        auth = get_auth_system()
        credentials = auth.load_credentials()
        admins = []
        for username, user_data in credentials.items():
            admins.append(
                {
                    "username": username,
                    "email": user_data.get("email", ""),
                    "role": user_data.get("role", "user"),
                }
            )
        log.info(f"Retrieved {len(admins)} admin users")
        result = {"admins": admins}
        cache_set(key, result)
        return result
    except Exception as e:
        log = putlog("AdminManagement")
        log.error(f"Error getting admin users: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to load admins: {str(e)}")


@router.post("/admins")
async def react_add_admin_user(request: dict):
    try:
        log = putlog("AdminManagement")
        username = request.get("username")
        password = request.get("password")
        email = request.get("email", "")
        if not username or not password:
            raise HTTPException(
                status_code=400, detail="Username and password are required"
            )
        auth = get_auth_system()
        (success, message) = auth.add_user(
            username, password, role="admin", email=email
        )
        if not success:
            raise HTTPException(status_code=400, detail=message)
        clear_pattern("api_admins")
        log.info(f"Added new admin user: {username}")
        return {"success": True, "message": message}
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("AdminManagement")
        log.error(f"Error adding admin user: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to add admin: {str(e)}")


@router.delete("/admins/{username}")
async def react_delete_admin_user(username: str, request: Request):
    try:
        log = putlog("AdminManagement")
        session_id = request.cookies.get("session_id")
        if not session_id or session_id not in sessions:
            raise HTTPException(status_code=401, detail="Not authenticated")
        current_user = sessions[session_id].get("username")
        if username == current_user:
            raise HTTPException(
                status_code=400, detail="Cannot delete your own account"
            )
        default_admin_username = os.getenv("DEFAULT_ADMIN_USERNAME")
        if default_admin_username and username == default_admin_username:
            raise HTTPException(
                status_code=400, detail="Cannot delete the main admin account"
            )
        auth = get_auth_system()
        credentials = auth.load_credentials()
        if username not in credentials:
            raise HTTPException(status_code=404, detail="User not found")
        del credentials[username]
        auth.save_credentials(credentials)
        clear_pattern("api_admins")
        log.info(f"Deleted admin user: {username}")
        return {"success": True, "message": f"Admin user {username} deleted"}
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("AdminManagement")
        log.error(f"Error deleting admin user: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Failed to delete admin: {str(e)}")


@router.get("/jira-instances")
async def react_get_jira_instances():
    from utils.jira_config_manager import JiraConfigManager
    manager = JiraConfigManager()
    instances = manager.get_all_instances()
    active_instance = manager.get_active_instance()
    return {"instances": instances, "active_instance": active_instance}


@router.post("/jira-instances")
async def react_save_jira_instance(request: dict):
    from utils.jira_config_manager import JiraConfigManager
    from utils.cache import clear_pattern
    manager = JiraConfigManager()
    try:
        instance = manager.create_instance(request)
        clear_pattern("jira_config")
        clear_pattern("jira-instances")
        return {"success": True, "message": "Jira instance saved", "instance": instance}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.put("/jira-instances/active")
async def react_set_active_jira_instance(request: dict):
    from utils.jira_config_manager import JiraConfigManager
    manager = JiraConfigManager()
    instance_id = request.get("instance_id") or request.get("instance_name")
    if not instance_id:
        raise HTTPException(status_code=400, detail="instance_id or instance_name is required")
    success = manager.set_active_instance(instance_id)
    if success:
        return {"success": True, "message": "Active instance updated"}
    else:
        raise HTTPException(status_code=404, detail="Instance not found")


@router.delete("/jira-instances/{instance_name}")
async def react_delete_jira_instance(instance_name: str):
    from utils.jira_config_manager import JiraConfigManager
    manager = JiraConfigManager()
    success = manager.delete_instance(instance_name)
    if success:
        return {"success": True, "message": f"Jira instance {instance_name} deleted"}
    else:
        raise HTTPException(status_code=404, detail="Instance not found")


@router.get("/system-settings")
async def react_get_system_settings():
    try:
        import json

        from postgresDB.fetch_config import get_app_config_safe
        config = get_app_config_safe() or {}
        return {
            "script_Authoring": config.get("script_Authoring", {}),
            "Deployment": config.get("Deployment", {}),
            "storage_provider": config.get("storage_provider", "azure"),
            "settings": {"script_Authoring": config.get("script_Authoring", {})},
        }
    except Exception as e:
        log = putlog("SystemSettings")
        log.error(f"Error loading system settings: {e}", exc_info=True)
        return {"settings": {}, "script_Authoring": {"Url": ""}}


@router.post("/system-settings")
async def react_save_system_settings(request: dict):
    return {"success": True, "message": "Settings saved"}


@router.post("/generate-test-data")
async def react_generate_test_data(request: dict):
    try:
        log = putlog("TestDataGenerator")
        schema_str = request.get("data_schema", "")
        record_count = request.get("record_count", 10)
        if not schema_str.strip():
            raise HTTPException(status_code=400, detail="Schema definition is required")
        if record_count < 1 or record_count > 1000:
            raise HTTPException(
                status_code=400, detail="Record count must be between 1 and 1000"
            )
        try:
            schema = json.loads(schema_str)
        except json.JSONDecodeError as e:
            raise HTTPException(
                status_code=400, detail=f"Invalid JSON schema: {str(e)}"
            )
        if not isinstance(schema, dict):
            raise HTTPException(status_code=400, detail="Schema must be a JSON object")
        import random
        import uuid
        from datetime import datetime, timedelta

        def generate_value(field_name: str, field_type: str):
            field_type_lower = field_type.lower().strip()
            if field_type_lower == "uuid":
                return str(uuid.uuid4())
            elif field_type_lower == "string":
                words = [
                    "alpha",
                    "beta",
                    "gamma",
                    "delta",
                    "echo",
                    "foxtrot",
                    "golf",
                    "hotel",
                    "india",
                    "juliet",
                ]
                return f"{random.choice(words).capitalize()}{random.randint(100, 999)}"
            elif field_type_lower == "integer":
                return random.randint(1, 10000)
            elif field_type_lower == "float":
                return round(random.uniform(1.0, 1000.0), 2)
            elif field_type_lower == "boolean":
                return random.choice([True, False])
            elif field_type_lower == "email":
                domains = ["example.com", "test.com", "demo.org", "sample.net"]
                username = f"user{random.randint(100, 999)}"
                return f"{username}@{random.choice(domains)}"
            elif field_type_lower == "phone":
                return f"+1-{random.randint(200, 999)}-{random.randint(200, 999)}-{random.randint(1000, 9999)}"
            elif field_type_lower == "address":
                streets = ["Main St", "Oak Ave", "Park Blvd", "Elm St", "Cedar Ln"]
                return f"{random.randint(100, 9999)} {random.choice(streets)}"
            elif field_type_lower == "date":
                start_date = datetime(2020, 1, 1)
                end_date = datetime.now()
                delta = end_date - start_date
                random_days = random.randint(0, delta.days)
                random_date = start_date + timedelta(days=random_days)
                return random_date.strftime("%Y-%m-%d")
            elif field_type_lower == "datetime":
                start_date = datetime(2020, 1, 1)
                end_date = datetime.now()
                delta = end_date - start_date
                random_seconds = random.randint(0, int(delta.total_seconds()))
                random_datetime = start_date + timedelta(seconds=random_seconds)
                return random_datetime.strftime("%Y-%m-%d %H:%M:%S")
            elif field_type_lower == "text":
                sentences = [
                    "Lorem ipsum dolor sit amet.",
                    "Consectetur adipiscing elit.",
                    "Sed do eiusmod tempor incididunt.",
                    "Ut labore et dolore magna.",
                    "Enim ad minim veniam quis.",
                ]
                return random.choice(sentences)
            else:
                return f"value_{random.randint(1, 100)}"

        test_data = []
        for i in range(record_count):
            record = {}
            for field_name, field_type in schema.items():
                record[field_name] = generate_value(field_name, field_type)
            test_data.append(record)
        log.info(f"Generated {len(test_data)} test records")
        return {
            "success": True,
            "message": f"Generated {record_count} test records",
            "test_data": test_data,
        }
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("TestDataGenerator")
        log.error(f"Test data generation error: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to generate test data: {str(e)}"
        )


@router.get("/test-data-files")
async def get_test_data_files():
    key = "api_test_data_files"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        log = putlog("TestDataGenerator")
        BASE_DIR = os.path.dirname(os.path.dirname(__file__))
        json_files_path = os.path.join(BASE_DIR, "jsonfiles", "final_test_cases_jsons")
        if not os.path.exists(json_files_path):
            result = {"success": True, "files": []}
            cache_set(key, result)
            return result
        files = []
        for filename in os.listdir(json_files_path):
            if filename.endswith("_final_testcases_output.json"):
                files.append(filename)
        log.info(f"Found {len(files)} test case files")
        result = {"success": True, "files": sorted(files)}
        cache_set(key, result)
        return result
    except Exception as e:
        log = putlog("TestDataGenerator")
        log.error(f"Error listing test data files: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to list test data files: {str(e)}"
        )


@router.get("/user-stories-from-files")
async def get_user_stories_from_files():
    key = "api_user_stories_from_files"
    cached = cache_get(key)
    if cached is not None:
        return cached
    try:
        log = putlog("TestDataGenerator")
        BASE_DIR = os.path.dirname(os.path.dirname(__file__))
        json_files_path = os.path.join(BASE_DIR, "jsonfiles", "final_test_cases_jsons")
        if not os.path.exists(json_files_path):
            result = {"success": True, "user_stories": []}
            cache_set(key, result)
            return result
        user_stories = []
        seen_story_ids = set()
        for filename in os.listdir(json_files_path):
            if filename.endswith("_final_testcases_output.json"):
                try:
                    file_path = os.path.join(json_files_path, filename)
                    with open(file_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    user_story_id = filename.replace("_final_testcases_output.json", "")
                    if user_story_id in seen_story_ids:
                        continue
                    seen_story_ids.add(user_story_id)
                    description = ""
                    title = ""
                    if isinstance(data, dict):
                        if (
                            "user_stories" in data
                            and isinstance(data["user_stories"], list)
                            and (len(data["user_stories"]) > 0)
                        ):
                            story = data["user_stories"][0]
                            description = story.get("description", "")
                            title = story.get("title", "")
                        elif (
                            "template_format" in data
                            and "test_cases" in data["template_format"]
                        ):
                            test_cases = data["template_format"]["test_cases"]
                            if test_cases and len(test_cases) > 0:
                                user_story_id_from_tc = test_cases[0].get(
                                    "user_story_id", ""
                                )
                                if user_story_id_from_tc:
                                    user_story_id = user_story_id_from_tc
                    if not description and (not title):
                        user_story_json_path = os.path.join(
                            BASE_DIR,
                            "jsonfiles",
                            "user_stories_jsons",
                            f"{user_story_id}_user_story.json",
                        )
                        if os.path.exists(user_story_json_path):
                            try:
                                with open(
                                    user_story_json_path, "r", encoding="utf-8"
                                ) as us_file:
                                    us_data = json.load(us_file)
                                    description = us_data.get("description", "")
                                    title = us_data.get("title", "")
                            except Exception:
                                pass
                    user_stories.append(
                        {
                            "Key": user_story_id,
                            "Summary": title
                            or description
                            or f"User Story {user_story_id}",
                            "Description": description,
                        }
                    )
                except Exception as file_error:
                    log.warning(f"Error reading file {filename}: {file_error}")
                    continue
        log.info(f"Found {len(user_stories)} user stories from JSON files")
        result = {
            "success": True,
            "user_stories": sorted(user_stories, key=lambda x: x["Key"]),
        }
        cache_set(key, result)
        return result
    except Exception as e:
        log = putlog("TestDataGenerator")
        log.error(f"Error listing user stories from files: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to list user stories: {str(e)}"
        )


@router.post("/load-test-cases")
async def load_test_cases(request: dict):
    try:
        log = putlog("TestDataGenerator")
        filename = request.get("filename", "")
        if not filename:
            raise HTTPException(status_code=400, detail="Filename is required")
        BASE_DIR = os.path.dirname(os.path.dirname(__file__))
        file_path = os.path.join(
            BASE_DIR, "jsonfiles", "final_test_cases_jsons", filename
        )
        if not os.path.exists(file_path):
            raise HTTPException(status_code=404, detail=f"File not found: {filename}")
        with open(file_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        test_cases = []
        if isinstance(data, dict):
            if "template_format" in data and "test_cases" in data["template_format"]:
                test_cases = data["template_format"]["test_cases"]
            elif "user_stories" in data:
                for story in data["user_stories"]:
                    if "test_cases" in story:
                        test_cases.extend(story["test_cases"])
        log.info(f"Loaded {len(test_cases)} test cases from {filename}")
        return {
            "success": True,
            "test_cases": test_cases,
            "template_format": {"test_cases": test_cases},
        }
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("TestDataGenerator")
        log.error(f"Error loading test cases: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to load test cases: {str(e)}"
        )


@router.post("/analyze-test-data")
async def analyze_test_data(request: dict):
    try:
        log = putlog("TestDataGenerator")
        test_cases = request.get("test_cases", [])
        if not test_cases:
            raise HTTPException(status_code=400, detail="Test cases are required")
        field_analysis = {}
        for test_case in test_cases:
            test_data = test_case.get("test_data", {})
            if not isinstance(test_data, dict):
                continue
            for field_name, field_value in test_data.items():
                if field_name not in field_analysis:
                    field_analysis[field_name] = {
                        "values": [],
                        "data_type": "string",
                        "count": 0,
                        "unique_count": 0,
                        "patterns": [],
                    }
                field_analysis[field_name]["values"].append(field_value)
                field_analysis[field_name]["count"] += 1
        for field_name, analysis in field_analysis.items():
            unique_values = list(set((str(v) for v in analysis["values"])))
            analysis["unique_count"] = len(unique_values)
            if analysis["values"]:
                sample_value = analysis["values"][0]
                if isinstance(sample_value, bool):
                    analysis["data_type"] = "boolean"
                elif isinstance(sample_value, (int, float)):
                    analysis["data_type"] = "number"
                elif isinstance(sample_value, list):
                    analysis["data_type"] = "list"
                elif isinstance(sample_value, dict):
                    analysis["data_type"] = "object"
                elif isinstance(sample_value, str):
                    if "@" in sample_value:
                        analysis["data_type"] = "email"
                    elif (
                        any((c.isdigit() for c in sample_value))
                        and len(sample_value) > 8
                    ):
                        analysis["data_type"] = "phone"
                    else:
                        analysis["data_type"] = "string"
        log.info(f"Analyzed {len(field_analysis)} test data fields")
        return {"success": True, "field_analysis": field_analysis}
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("TestDataGenerator")
        log.error(f"Error analyzing test data: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to analyze test data: {str(e)}"
        )


@router.post("/generate-enhanced-test-data")
async def generate_enhanced_test_data(request: dict):
    try:
        log = putlog("TestDataGenerator")
        field_configs = request.get("field_configs", {})
        record_count = request.get("record_count", 100)
        domain_context = request.get("domain_context", "")
        if not field_configs:
            raise HTTPException(
                status_code=400, detail="Field configurations are required"
            )
        if domain_context:
            log.info(f"Using domain context: {domain_context}")
        import random
        from datetime import datetime, timedelta

        generated_data = {}
        for field_name, config in field_configs.items():
            data_type = config.get("data_type", "string")
            rows = config.get("rows", record_count)
            existing_values = config.get("existing_values", [])
            field_data = []
            base_values = (
                existing_values[: min(len(existing_values), 10)]
                if existing_values
                else []
            )
            for i in range(rows):
                if data_type == "string":
                    if base_values:
                        base = random.choice(base_values)
                        if isinstance(base, str):
                            variation = f"{base}_{i + 11}"
                        else:
                            variation = f"{field_name}_{i + 11}"
                    else:
                        variation = f"{field_name}_{i + 11}"
                    field_data.append(variation)
                elif data_type == "email":
                    if base_values:
                        base_email = random.choice(
                            [
                                v
                                for v in base_values
                                if isinstance(v, str) and "@" in str(v)
                            ]
                        )
                        if base_email:
                            username = base_email.split("@")[0]
                            domain = (
                                base_email.split("@")[1]
                                if "@" in base_email
                                else "example.com"
                            )
                            field_data.append(f"{username}_{i + 11}@{domain}")
                        else:
                            field_data.append(f"testuser{i + 11}@example.com")
                    else:
                        field_data.append(f"testuser{i + 11}@example.com")
                elif data_type == "phone":
                    if base_values:
                        base_phone = random.choice(
                            [v for v in base_values if isinstance(v, str)]
                        )
                        if base_phone:
                            field_data.append(base_phone)
                        else:
                            field_data.append(
                                f"+1-{random.randint(200, 999)}-{random.randint(200, 999)}-{random.randint(1000, 9999)}"
                            )
                    else:
                        field_data.append(
                            f"+1-{random.randint(200, 999)}-{random.randint(200, 999)}-{random.randint(1000, 9999)}"
                        )
                elif data_type == "number":
                    if base_values:
                        numbers = [
                            v for v in base_values if isinstance(v, (int, float))
                        ]
                        if numbers:
                            base_num = random.choice(numbers)
                            field_data.append(base_num)
                        else:
                            field_data.append(50)
                    else:
                        field_data.append(50)
                elif data_type == "boolean":
                    if base_values:
                        booleans = [v for v in base_values if isinstance(v, bool)]
                        if booleans:
                            field_data.append(random.choice(booleans))
                        else:
                            field_data.append(random.choice([True, False]))
                    else:
                        field_data.append(random.choice([True, False]))
                elif data_type == "date":
                    if base_values:
                        dates = [v for v in base_values if isinstance(v, str)]
                        if dates:
                            field_data.append(random.choice(dates))
                        else:
                            start_date = datetime(2020, 1, 1)
                            end_date = datetime.now()
                            delta = end_date - start_date
                            random_days = random.randint(0, delta.days)
                            random_date = start_date + timedelta(days=random_days)
                            field_data.append(random_date.strftime("%Y-%m-%d"))
                    else:
                        start_date = datetime(2020, 1, 1)
                        end_date = datetime.now()
                        delta = end_date - start_date
                        random_days = random.randint(0, delta.days)
                        random_date = start_date + timedelta(days=random_days)
                        field_data.append(random_date.strftime("%Y-%m-%d"))
                elif data_type == "list":
                    list_length = random.randint(1, 5)
                    field_data.append([f"item_{j}" for j in range(list_length)])
                elif base_values:
                    base = random.choice(base_values)
                    if isinstance(base, str):
                        field_data.append(f"{base}_{i + 11}")
                    else:
                        field_data.append(f"{field_name}_{i + 11}")
                else:
                    field_data.append(f"{field_name}_{i + 11}")
            generated_data[field_name] = field_data
        log.info(f"Generated enhanced test data for {len(field_configs)} fields")
        if domain_context:
            log.info(f"Domain context used: {domain_context}")
        return {
            "success": True,
            "generated_data": generated_data,
            "field_count": len(field_configs),
            "record_count": record_count,
            "domain_context": domain_context if domain_context else None,
        }
    except HTTPException:
        raise
    except Exception as e:
        log = putlog("TestDataGenerator")
        log.error(f"Error generating enhanced test data: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to generate enhanced test data: {str(e)}"
        )


@legacy_router.get("/health")
def health_check():
    try:
        return JSONResponse({"status": "healthy", "message": "Backend is running"})
    except Exception as e:
        legacy_log.error(f"Health check failed: {str(e)}")
        raise HTTPException(status_code=500, detail="Health check failed")


@legacy_router.get("/domains")
def get_domains():
    try:
        from postgresDB.fetch_config import get_runtime_app_config
        config = get_runtime_app_config()
        domains = config.get("Domains", {}) if isinstance(config, dict) else {}
        return JSONResponse({"domains": domains})
    except Exception as e:
        legacy_log.warning(f"Error getting domains from config: {str(e)}")
        return JSONResponse({"domains": {}})


@legacy_router.post("/domains")
def create_domain(request: dict):
    try:
        from postgresDB.fetch_config import fetch_app_config_from_db
        from postgresDB.write_config import upsert_app_config
        from utils.cache import clear_pattern
        
        domain_name = request.get("domain_name")
        domain_description = request.get("domain_description", "")
        sub_domains = request.get("sub_domains", {})
        if not domain_name:
            raise HTTPException(status_code=400, detail="Domain name is required")
        
        config = fetch_app_config_from_db()
        if "Domains" not in config:
            config["Domains"] = {}
        config["Domains"][domain_name] = {
            "description": domain_description,
            "sub_domains": sub_domains,
        }
        
        upsert_app_config({"Domains": config["Domains"]})
        clear_pattern("api_domains")
        
        legacy_log.info(f"Domain '{domain_name}' created successfully in database")
        return JSONResponse(
            {
                "message": f"Domain '{domain_name}' created successfully",
                "domain": config["Domains"][domain_name],
            }
        )
    except Exception as e:
        legacy_log.error(f"Error creating domain: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to create domain: {str(e)}"
        )


@legacy_router.put("/domains/{domain_name}")
def update_domain(domain_name: str, request: dict):
    try:
        from postgresDB.fetch_config import fetch_app_config_from_db
        from postgresDB.write_config import upsert_app_config
        from utils.cache import clear_pattern
        
        domain_description = request.get("domain_description", "")
        sub_domains = request.get("sub_domains", {})
        
        config = fetch_app_config_from_db()
        if "Domains" not in config or domain_name not in config["Domains"]:
            raise HTTPException(
                status_code=404, detail=f"Domain '{domain_name}' not found"
            )
        config["Domains"][domain_name] = {
            "description": domain_description,
            "sub_domains": sub_domains,
        }
        
        upsert_app_config({"Domains": config["Domains"]})
        clear_pattern("api_domains")
        
        legacy_log.info(f"Domain '{domain_name}' updated successfully in database")
        return JSONResponse(
            {
                "message": f"Domain '{domain_name}' updated successfully",
                "domain": config["Domains"][domain_name],
            }
        )
    except Exception as e:
        legacy_log.error(f"Error updating domain: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to update domain: {str(e)}"
        )


@legacy_router.delete("/domains/{domain_name}")
def delete_domain(domain_name: str):
    try:
        from postgresDB.fetch_config import fetch_app_config_from_db, get_db_connection
        from utils.cache import clear_pattern
        
        config = fetch_app_config_from_db()
        if "Domains" not in config or domain_name not in config["Domains"]:
            raise HTTPException(
                status_code=404, detail=f"Domain '{domain_name}' not found"
            )
        
        del config["Domains"][domain_name]
        
        conn = None
        cur = None
        try:
            conn = get_db_connection()
            cur = conn.cursor()
            
            cur.execute("""
                DELETE FROM app_config 
                WHERE config_key LIKE %s
            """, (f"Domains.{domain_name}.%",))
            
            if config["Domains"]:
                from postgresDB.write_config import upsert_app_config
                upsert_app_config({"Domains": config["Domains"]})
            else:
                cur.execute("""
                    DELETE FROM app_config 
                    WHERE config_key = 'Domains'
                """)
            
            conn.commit()
            clear_pattern("api_domains")
            legacy_log.info(f"Domain '{domain_name}' deleted successfully from database")
        finally:
            if cur:
                cur.close()
            if conn:
                conn.close()
        
        return JSONResponse({"message": f"Domain '{domain_name}' deleted successfully"})
    except HTTPException:
        raise
    except Exception as e:
        legacy_log.error(f"Error deleting domain: {str(e)}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to delete domain: {str(e)}"
        )


@legacy_router.post("/test-claude-connection")
def test_claude_connection(request: dict):
    try:
        from connectors.claude_connector import test_claude_connection

        model_type = request.get("model_type", "claude")
        model_params = request.get("model_params", {})
        if model_type == "claude":
            region_name = model_params.get("region_name", "ap-south-1")
            model_id = model_params.get("model_id", None)
            success = test_claude_connection(region_name=region_name, model_id=model_id)
            if success:
                return {"status": "success", "message": "Claude connection successful"}
            else:
                return {"status": "error", "message": "Claude connection failed"}
        else:
            return {
                "status": "error",
                "message": "Invalid model type for Claude testing",
            }
    except Exception as e:
        legacy_log.error(f"Error testing Claude connection: {e}")
        return {"status": "error", "message": f"Connection test failed: {str(e)}"}


@legacy_router.post("/generate")
def process_generate(request: TextRequest):
    try:
        input_text = request.input_text.strip()
        context_content = request.context_content
        domain = getattr(request, "domain", None)
        sub_domain = getattr(request, "sub_domain", None)
        test_config = getattr(request, "test_config", None)
        model_type = getattr(request, "model_type", None)
        model_params = getattr(request, "model_params", None)
        if model_type is None or model_params is None:
            from api.app_utils import get_model_config_for_current_module

            (model_type, model_params) = get_model_config_for_current_module(
                "test_case_generation"
            )
        legacy_log.info(
            f"Processing generate request with domain: {domain}, sub_domain: {sub_domain}"
        )
        legacy_log.info(f"Using model: {model_type} with params: {model_params}")
        model_name = model_params.get("model", model_params.get("model_id", "unknown"))
        legacy_log.info(
            f"[GENERATE] ENDPOINT - USING MODEL: {model_type.upper()} - {model_name}"
        )
        print(f"[GENERATE] ENDPOINT - USING MODEL: {model_type.upper()} - {model_name}")
        legacy_log.info("[DEBUG] Generate Endpoint Model Details:")
        legacy_log.info("[DEBUG] - Endpoint: /generate")
        legacy_log.info(f"[DEBUG] - Model Type: {model_type}")
        legacy_log.info(f"[DEBUG] - Model Name: {model_name}")
        legacy_log.info(f"[DEBUG] - Input Length: {len(input_text)} characters")
        legacy_log.info(
            f"[DEBUG] - Context Length: {(len(context_content) if context_content else 0)} characters"
        )
        print(
            f"[DEBUG] Generate endpoint using {model_type.upper()} '{model_name}' for {len(input_text)} character input"
        )
        if test_config:
            legacy_log.info(
                f"Test configuration: {test_config.get('num_test_cases', 'default')} test cases"
            )
        response = generate_only(
            input_text,
            context_content,
            domain,
            sub_domain,
            test_config,
            model_type,
            model_params,
        )
        return response
    except ValueError as ve:
        legacy_log.error(f"Value error in process_generate: {str(ve)}")
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        legacy_log.error(f"Unexpected error in process_generate: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Internal server error during processing"
        )


@legacy_router.post("/upload-requirement/")
async def upload_requirement(
    file: UploadFile = File(...),
    context_content: Optional[str] = None,
    domain: Optional[str] = Form(None),
    sub_domain: Optional[str] = Form(None),
    test_config: Optional[str] = Form(None),
):
    try:
        input_text = (await file.read()).decode("utf-8")
        legacy_log.info(f"Processing uploaded file: {file.filename}, size: {file.size}")
        parsed_test_config = None
        if test_config:
            try:
                parsed_test_config = json.loads(test_config)
            except json.JSONDecodeError:
                legacy_log.warning(
                    "Invalid test_config JSON, proceeding without test configuration"
                )
        user_story = parse_unstructured_text(
            input_text, context_content, domain, sub_domain
        )
        legacy_log.info(f"Generated user story: {json.dumps(user_story, indent=2)}")
        user_story = update_user_story_ids(user_story)
        test_case = generate_test_case_from_user_story(
            user_story,
            context_content,
            domain,
            sub_domain,
            parsed_test_config,
            apply_preset_per_story=True,
        )
        legacy_log.info(f"Generated test case: {json.dumps(test_case, indent=2)}")
        unique_id = fetch_user_story_id(test_case)
        if not unique_id:
            legacy_log.error("Failed to fetch unique_id from test case")
            raise HTTPException(status_code=500, detail="Failed to generate unique ID")
        jsonfiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
        )
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        os.makedirs(user_stories_dir, exist_ok=True)
        os.makedirs(test_cases_dir, exist_ok=True)
        user_story_path = os.path.join(user_stories_dir, f"{unique_id}_user_story.json")
        test_case_path = os.path.join(
            test_cases_dir, f"{unique_id}_final_testcases_output.json"
        )
        validate_and_save_json(user_story, output_file=user_story_path)
        validate_and_save_json(test_case, output_file=test_case_path)
        formatted_user_stories = format_user_stories(user_story)
        formatted_test_cases = format_test_cases_only(test_case)
        sheets = export(test_case_path)
        if not sheets:
            legacy_log.warning(f"No sheets generated for unique_id: {unique_id}")
        else:
            legacy_log.info(f"Generated sheets: {list(sheets.keys())}")
        with open(user_story_path, "r") as file:
            user_story_json = json.load(file)
        with open(test_case_path, "r") as file:
            test_case_json = json.load(file)
        return {
            "unique_id": unique_id,
            "formatted_user_stories": formatted_user_stories,
            "formatted_test_cases": formatted_test_cases,
            "user_story_json": user_story_json,
            "test_case_json": test_case_json,
            "sheets": sheets,
        }
    except Exception as e:
        legacy_log.error(f"Error processing file: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Error processing file: {str(e)}")


@legacy_router.get("/fetch_user_story/{user_story_id}")
def fetch_user_story(user_story_id: str):
    (data, message) = Fetch_User_Story(user_story_id)
    if not data:
        return {"error": message}
    return data


@legacy_router.post("/optimize")
def optimize_user_story(request: OptimizationRequest):
    (existing_data, message) = Fetch_User_Story(request.user_story_id)
    if not existing_data:
        raise HTTPException(status_code=404, detail=message)
    json_data = {
        "user_stories": [
            {
                "user_story_id": request.user_story_id,
                "title": request.title,
                "description": request.description,
                "acceptance_criteria": request.acceptance_criteria.split("\n"),
                "test_cases": existing_data["user_stories"][0].get("test_cases", []),
            }
        ]
    }
    (json_data, resp1, resp2, resp3) = Optimizer_US_TC(json_data)
    (file_path, sheets) = Save_JSON_And_Update_Vector(
        json_data, request.user_story_id, request.context
    )
    return {
        "user_story_json": json_data,
        "missing_testcase": resp1,
        "additional_testcase": resp2,
        "accessibility_testcase": resp3,
        "formatted_user_story": format_user_stories(json_data),
        "formatted_test_cases": format_test_cases_only(json_data),
        "unique_id": fetch_user_story_id(json_data),
        "file_path": file_path,
        "sheets": sheets,
    }


@legacy_router.post("/update_to_db")
def update_to_db(request: OptimizationRequest):
    create_vector_azure_ada(request.user_story_id, request.context)
    return {"message": "Updated to vector DB successfully"}


@legacy_router.post("/update_test_cases_db")
def update_test_cases_db(request: TestCaseUpdateRequest):
    try:
        import json
        import os

        file_path = f"./jsonfiles/final_test_cases_jsons/{request.user_story_id}_final_testcases_output.json"
        if not os.path.exists(file_path):
            raise HTTPException(
                status_code=404,
                detail=f"Test case file not found for user story: {request.user_story_id}",
            )
        with open(file_path, "r", encoding="utf-8") as f:
            existing_data = json.load(f)
        user_story_found = False
        for story in existing_data.get("user_stories", []):
            if story.get("user_story_id") == request.user_story_id:
                user_story_found = True
                existing_test_cases = story.get("test_cases", [])
                existing_ids = {
                    tc.get("test_case_id")
                    for tc in existing_test_cases
                    if tc.get("test_case_id")
                }
                if request.missing_testcase:
                    existing_test_cases = [
                        tc
                        for tc in existing_test_cases
                        if tc.get("test_case_id")
                        not in {
                            tc.get("test_case_id") for tc in request.missing_testcase
                        }
                    ]
                if request.additional_testcase:
                    for new_tc in request.additional_testcase:
                        if new_tc.get("test_case_id") in existing_ids:
                            continue
                        existing_test_cases.append(new_tc)
                        existing_ids.add(new_tc.get("test_case_id"))
                story["test_cases"] = existing_test_cases
                break
        if not user_story_found:
            raise HTTPException(
                status_code=404, detail=f"User story not found: {request.user_story_id}"
            )
        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(existing_data, f, indent=2, ensure_ascii=False)
        if request.uploaded_context:
            try:
                create_vector_azure_ada(request.user_story_id, request.uploaded_context)
                legacy_log.info(
                    f"Vector embeddings updated for user story: {request.user_story_id}"
                )
            except Exception as e:
                legacy_log.warning(f"Failed to update vector embeddings: {str(e)}")
        return {
            "message": "Test cases updated successfully",
            "user_story_id": request.user_story_id,
            "total_test_cases": len(existing_test_cases),
            "missing_removed": len(request.missing_testcase),
            "additional_added": len(request.additional_testcase),
        }
    except HTTPException:
        raise
    except Exception as e:
        legacy_log.error(f"Error updating test cases: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to update test cases: {str(e)}"
        )


@legacy_router.post("/deduplication")
def run_deduplication(req: DeduplicationRequest):
    try:
        import os
        import sys

        sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        try:
            from deduplication_engine import TestCaseDeduplicationEngine

            use_engine = True
        except ImportError:
            legacy_log.warning("Deduplication engine not found, using fallback method")
            use_engine = False
        client = init_azure_client(req.index_name)
        docs = fetch_all_documents(client)
        if not docs:
            return {"result_table": [], "message": "No documents found."}
        test_cases = []
        for doc in docs:
            test_case = {
                "test_case_id": doc.get("user_story_id") or doc.get("id"),
                "test_case_title": doc.get("test_case_title") or doc.get("title"),
                "test_case_description": doc.get("test_case_description")
                or doc.get("description"),
                "Testcase TC_Objective": doc.get("Testcase TC_Objective")
                or doc.get("objective"),
                "test_steps": doc.get("test_steps", {}),
                "expected_result": doc.get("expected_result")
                or doc.get("Step Expected Outcome"),
                "preconditions": doc.get("preconditions", []),
                "user_story_id": doc.get("user_story_id"),
                "user_story_title": doc.get("user_story_title"),
            }
            test_cases.append(test_case)
        if use_engine:
            engine = TestCaseDeduplicationEngine(
                openai_api_key=os.getenv("OPENAI_API_KEY"),
                similarity_threshold=req.threshold,
            )
            (unique_test_cases, removed_duplicates) = engine.deduplicate_test_cases(
                test_cases
            )
        else:
            from api.app_utils import remove_duplicates_enhanced

            mock_json_data = {
                "user_stories": [
                    {
                        "user_story_id": "automatic_dedup",
                        "title": "Automatic Deduplication",
                        "description": "Automatic deduplication of test cases",
                        "test_cases": test_cases,
                    }
                ]
            }
            deduplicated_data = remove_duplicates_enhanced(mock_json_data)
            unique_test_cases = deduplicated_data["user_stories"][0]["test_cases"]
            removed_duplicates = []
            dedup_results = deduplicated_data.get("deduplication_results", {})
            removed_test_cases = dedup_results.get("removed_test_cases", [])
            for removed in removed_test_cases:
                kept = removed.get("kept_test_case", {})
                removed_tc = removed.get("removed_test_case", {})
                similarity_scores = removed.get("similarity_scores", {})
                removed_duplicates.append(
                    {
                        "kept_test_case": kept,
                        "removed_test_case": removed_tc,
                        "comparison": {
                            "cosine_similarity": similarity_scores.get("overall", 0.0),
                            "similarity_breakdown": similarity_scores,
                            "is_false_positive": False,
                            "duplicate_reasons": removed.get("duplicate_reasons", []),
                        },
                    }
                )
        result_data = []
        false_positives = []
        for dup in removed_duplicates:
            comparison = dup["comparison"]
            kept = dup["kept_test_case"]
            removed = dup["removed_test_case"]
            result_row = {
                "Test Case 1 ID": kept.get("test_case_id", "Unknown"),
                "Test Case 1 Title": kept.get("test_case_title", "No title"),
                "Test Case 1 User Story": kept.get("user_story_id", "Unknown"),
                "Test Case 2 ID": removed.get("test_case_id", "Unknown"),
                "Test Case 2 Title": removed.get("test_case_title", "No title"),
                "Test Case 2 User Story": removed.get("user_story_id", "Unknown"),
                "Overall Similarity": f"{comparison['cosine_similarity']:.4f}",
                "Title Similarity": f"{comparison.get('similarity_breakdown', {}).get('title', 0):.4f}",
                "Description Similarity": f"{comparison.get('similarity_breakdown', {}).get('description', 0):.4f}",
                "Steps Similarity": f"{comparison.get('similarity_breakdown', {}).get('steps', 0):.4f}",
                "Expected Similarity": f"{comparison.get('similarity_breakdown', {}).get('expected_result', 0):.4f}",
                "Is False Positive": comparison.get("is_false_positive", False),
                "Recommendation": (
                    "Review - False Positive"
                    if comparison.get("is_false_positive", False)
                    else "Consolidate"
                ),
            }
            result_data.append(result_row)
            if comparison.get("is_false_positive", False):
                false_positives.append(result_row)
        total_duplicates = len(removed_duplicates)
        false_positive_count = len(false_positives)
        true_duplicates = total_duplicates - false_positive_count
        summary_message = f"Found {total_duplicates} potential duplicates. "
        if false_positive_count > 0:
            summary_message += f"{false_positive_count} flagged as false positives (lexically similar but functionally different). "
        if true_duplicates > 0:
            summary_message += (
                f"{true_duplicates} true duplicates recommended for consolidation."
            )
        return {
            "result_table": result_data,
            "message": summary_message,
            "total_duplicates": total_duplicates,
            "false_positives": false_positive_count,
            "true_duplicates": true_duplicates,
            "unique_count": len(unique_test_cases),
        }
    except ValueError as ve:
        legacy_log.error(f"Value error in run_deduplication: {str(ve)}")
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        legacy_log.error(f"Unexpected error in run_deduplication: {str(e)}")
        raise HTTPException(
            status_code=500, detail="Internal server error during deduplication process"
        )


@legacy_router.post("/analyze-similarities")
def analyze_similarities(request: OptimizationRequest):
    try:
        (existing_data, message) = Fetch_User_Story(request.user_story_id)
        if not existing_data:
            raise HTTPException(status_code=404, detail=message)
        from api.app_utils import analyze_similarities_for_user_review

        threshold = getattr(request, "similarity_threshold", 0.85)
        similarity_results = analyze_similarities_for_user_review(
            existing_data, threshold
        )
        return {
            "user_story_id": request.user_story_id,
            "similarity_analysis": similarity_results,
            "message": "Similarity analysis completed successfully",
        }
    except Exception as e:
        legacy_log.error(f"Error in analyze_similarities: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error analyzing similarities: {str(e)}"
        )


@legacy_router.post("/apply-selective-deduplication")
def apply_selective_deduplication(request: dict):
    try:
        user_story_id = request.get("user_story_id")
        user_story_removals = request.get("user_story_removals", [])
        test_case_removals = request.get("test_case_removals", [])
        if not user_story_id:
            raise HTTPException(status_code=400, detail="user_story_id is required")
        (existing_data, message) = Fetch_User_Story(user_story_id)
        if not existing_data:
            raise HTTPException(status_code=404, detail=message)
        from api.app_utils import apply_user_selected_deduplication

        updated_data = apply_user_selected_deduplication(
            existing_data, user_story_removals, test_case_removals
        )
        (file_path, sheets) = Save_JSON_And_Update_Vector(
            updated_data, user_story_id, request.get("context")
        )
        return {
            "user_story_id": user_story_id,
            "user_story_json": updated_data,
            "formatted_user_story": format_user_stories(updated_data),
            "formatted_test_cases": format_test_cases_only(updated_data),
            "unique_id": fetch_user_story_id(updated_data),
            "file_path": file_path,
            "sheets": sheets,
            "removal_summary": {
                "user_stories_removed": len(user_story_removals),
                "test_cases_removed": len(
                    [r for r in test_case_removals if r.get("remove", False)]
                ),
            },
            "message": "Selective deduplication applied successfully",
        }
    except Exception as e:
        legacy_log.error(f"Error in apply_selective_deduplication: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error applying selective deduplication: {str(e)}"
        )


@legacy_router.post("/analyze-similarities-across-index")
def analyze_similarities_across_index_endpoint(request: dict):
    try:
        index_name = request.get("index_name")
        threshold = request.get("similarity_threshold", 0.85)
        if not index_name:
            raise HTTPException(status_code=400, detail="index_name is required")
        from api.app_utils import analyze_similarities_across_index

        similarity_results = analyze_similarities_across_index(index_name, threshold)
        return {
            "index_name": index_name,
            "similarity_analysis": similarity_results,
            "message": "Similarity analysis completed successfully",
        }
    except Exception as e:
        legacy_log.error(f"Error in analyze_similarities_across_index: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error analyzing similarities: {str(e)}"
        )


@legacy_router.get("/fetch_jira_stories")
async def fetch_stories_api(project_key: str):
    print("project key", project_key)
    jira_config = get_active_jira_config()
    jira = connect_to_jira(jira_config["jira_url"], jira_config["username"], jira_config["jira_api_token"])
    if jira:
        return fetch_jira_issues_to_dropdown(jira, project_key)
    raise HTTPException(status_code=400, detail="Failed to connect to Jira")


@legacy_router.get("/get_jira_story_details")
async def get_story_details(story_key: str):
    try:
        jira_config = get_active_jira_config()
        jira = connect_to_jira(jira_config["jira_url"], jira_config["username"], jira_config["jira_api_token"])
        if not jira:
            raise HTTPException(status_code=400, detail="Failed to connect to Jira")
        stories = fetch_stories(jira, story_key)
        if not stories:
            raise HTTPException(
                status_code=404, detail=f"No story found with key: {story_key}"
            )
        jira_story = stories[0]
        formatted_user_story = user_story_creation_for_jira(jira_story)
        test_cases = fetch_test_cases(jira, story_key)
        return {
            "Key": jira_story["Key"],
            "Description": jira_story["Description"],
            "formatted_user_story": formatted_user_story,
            "test_cases": test_cases,
        }
    except HTTPException:
        raise
    except Exception as e:
        legacy_log.error(f"Error in get_jira_story_details: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@legacy_router.post("/generate_jira_test_cases")
def generate_test_cases(story_input: StoryInput):
    try:
        formatted_user_story = story_input.formatted_user_story
        input_descriptions = formatted_user_story.get("Processed story format", None)
        jira_story_key = formatted_user_story.get("Story id", None)
        domain = getattr(story_input, "domain", None)
        sub_domain = getattr(story_input, "sub_domain", None)
        test_config = getattr(story_input, "test_config", None)
        legacy_log.info(f"Debug: jira_story_key = {jira_story_key}")
        legacy_log.info(f"Debug: input_descriptions type = {type(input_descriptions)}")
        legacy_log.info(
            f"Debug: formatted_user_story keys = {(list(formatted_user_story.keys()) if isinstance(formatted_user_story, dict) else 'Not a dict')}"
        )
        legacy_log.info(f"Debug: test_config received in Jira = {test_config}")
        legacy_log.info(f"Debug: test_config type = {type(test_config)}")
        if test_config:
            legacy_log.info(
                f"Debug: num_test_cases in Jira = {test_config.get('num_test_cases', 'Not found')}"
            )
        if not input_descriptions or not jira_story_key:
            raise HTTPException(
                status_code=400,
                detail="Missing required fields: Processed story format or Story id. Please ensure the user story has been properly formatted.",
            )
        jsonfiles_dir = os.path.join(
            os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
        )
        user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
        test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
        user_story_json_path = os.path.join(
            user_stories_dir, f"{jira_story_key}_user_story.json"
        )
        test_cases_json_path = os.path.join(
            test_cases_dir, f"{jira_story_key}_final_testcases_output.json"
        )
        format_user_stories_str = format_user_stories(input_descriptions)
        user_story_json = story_input.formatted_user_story
        try:
            user_story_input = {
                "user_stories": [
                    {
                        "user_story_id": jira_story_key,
                        "title": formatted_user_story.get("title", ""),
                        "description": formatted_user_story.get("description", ""),
                        "acceptance_criteria": formatted_user_story.get(
                            "acceptance_criteria", []
                        ),
                    }
                ]
            }
            if not Path(test_cases_json_path).is_file():
                legacy_log.info(f"Generating new test cases for {jira_story_key}")
                test_case = generate_test_case_from_user_story(
                    user_story_input,
                    story_input.uploaded_context,
                    domain,
                    sub_domain,
                    test_config,
                    apply_preset_per_story=True,
                )
                validate_and_save_json(test_case, test_cases_json_path)
            else:
                legacy_log.info(f"Loading existing test cases for {jira_story_key}")
                with open(user_story_json_path, "r") as file:
                    user_story_json = json.load(file)
                with open(test_cases_json_path, "r") as file:
                    test_case = json.load(file)
                x = validate_story_and_TestCase(user_story_json, test_case)
                match = re.search("(\\d)", x)
                if match and match.group(1) != "1":
                    legacy_log.info(
                        f"Regenerating test cases for {jira_story_key} due to validation failure"
                    )
                    test_case = generate_test_case_from_user_story(
                        user_story_input,
                        story_input.uploaded_context,
                        domain,
                        sub_domain,
                        test_config,
                        apply_preset_per_story=True,
                    )
                    validate_and_save_json(test_case, test_cases_json_path)
        except Exception as e:
            legacy_log.error(f"Error generating test cases: {str(e)}")
            raise HTTPException(
                status_code=500, detail=f"Failed to generate test cases: {str(e)}"
            )
        if not test_case or not isinstance(test_case, dict):
            raise HTTPException(
                status_code=500,
                detail="No valid test cases generated. Please check the user story format and try again.",
            )
        if "user_stories" not in test_case or not test_case["user_stories"]:
            raise HTTPException(
                status_code=500,
                detail="Generated test cases do not have the expected structure.",
            )
        total_test_cases = 0
        for story in test_case["user_stories"]:
            total_test_cases += len(story.get("test_cases", []))
        if total_test_cases == 0:
            raise HTTPException(
                status_code=500,
                detail="No valid test cases generated. Please check the user story format and try again.",
            )
        legacy_log.info(
            f"Successfully generated {total_test_cases} test cases for {jira_story_key}"
        )
        format_test_cases_str = format_test_cases_only(test_case)
        unique_id = fetch_user_story_id(test_case)
        sheets = export(test_cases_json_path)
        return {
            "test_case": test_case,
            "format_test_cases_str": format_test_cases_str,
            "user_story_json": user_story_json,
            "unique_id": unique_id,
            "final_json_file_path": test_cases_json_path,
            "sheets": sheets,
            "total_test_cases": total_test_cases,
        }
    except Exception as e:
        legacy_log.error(f"Error in generate_jira_test_cases: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to generate test cases: {str(e)}"
        )


@legacy_router.post("/update_jira_with_test_cases")
def update_jira_with_test_cases(story_input: StoryInput):
    try:
        jira_story_key = story_input.formatted_user_story.get("Story id", None)
        test_case_data = story_input.formatted_user_story.get("test_case", None)
        legacy_log.info(f"Debug: jira_story_key = {jira_story_key}")
        legacy_log.info(f"Debug: test_case_data type = {type(test_case_data)}")
        legacy_log.info(
            f"Debug: formatted_user_story keys = {(list(story_input.formatted_user_story.keys()) if isinstance(story_input.formatted_user_story, dict) else 'Not a dict')}"
        )
        if not jira_story_key:
            raise HTTPException(
                status_code=400, detail="Missing required field: Story id"
            )
        if not test_case_data:
            raise HTTPException(
                status_code=400,
                detail="Missing required field: test_case. Please ensure test cases have been generated before updating Jira.",
            )
        jira_config = get_active_jira_config()
        jira = connect_to_jira(jira_config["jira_url"], jira_config["username"], jira_config["jira_api_token"])
        if not jira:
            raise HTTPException(
                status_code=400,
                detail="Failed to connect to Jira. Please check your Jira credentials and network connection.",
            )
        update_jira_with_issue(jira, jira_story_key, test_case_data)
        return {
            "message": f"Successfully updated Jira story {jira_story_key} with test cases"
        }
    except HTTPException:
        raise
    except Exception as e:
        legacy_log.error(f"Error in update_jira_with_test_cases: {str(e)}")
        legacy_log.error(f"Error details: {type(e).__name__}: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to update Jira with test cases: {str(e)}"
        )


@legacy_router.get("/azure-index-schema/{index_name}")
def get_azure_index_schema(index_name: str):
    try:
        from json_to_azure_uploader import get_azure_search_config, get_index_schema

        azure_config = get_azure_search_config()
        if not azure_config:
            raise HTTPException(
                status_code=500, detail="Failed to load Azure Search configuration"
            )
        schema = get_index_schema(
            azure_config["search_endpoint"], azure_config["search_key"], index_name
        )
        if schema:
            return {"success": True, "index_name": index_name, "schema": schema}
        else:
            raise HTTPException(
                status_code=404, detail=f"Could not get schema for index: {index_name}"
            )
    except Exception as e:
        legacy_log.error(f"Error getting index schema: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Error getting index schema: {str(e)}"
        )


@legacy_router.get("/azure-config")
def get_azure_config():
    try:
        from json_to_azure_uploader import get_azure_search_config

        azure_config = get_azure_search_config()
        if not azure_config:
            raise HTTPException(
                status_code=500, detail="Failed to load Azure Search configuration"
            )
        return {
            "search_service": azure_config["search_service_name"],
            "endpoint": azure_config["search_endpoint"],
            "default_index": azure_config["default_index_name"],
            "status": "configured",
        }
    except Exception as e:
        legacy_log.error(f"Error getting Azure config: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Error getting Azure configuration: {str(e)}"
        )


@legacy_router.post("/upload-json-to-azure")
async def upload_json_to_azure(
    file: UploadFile = File(...),
    index_name: str = Form(""),
    generate_embeddings: bool = Form(True),
):
    try:
        from json_to_azure_uploader import (
            JSONToAzureUploader,
            get_azure_search_config,
            get_openai_config,
        )

        azure_config = get_azure_search_config()
        if not azure_config:
            raise HTTPException(
                status_code=500, detail="Failed to load Azure Search configuration"
            )
        openai_config = get_openai_config()
        if not openai_config:
            raise HTTPException(
                status_code=500, detail="Failed to load OpenAI configuration"
            )
        AZURE_SEARCH_ENDPOINT = azure_config["search_endpoint"]
        AZURE_SEARCH_KEY = azure_config["search_key"]
        DEFAULT_INDEX_NAME = azure_config["default_index_name"]
        OPENAI_API_KEY = openai_config["api_key"]
        if not index_name:
            index_name = DEFAULT_INDEX_NAME
        legacy_log.info(f"Using Azure Search endpoint: {AZURE_SEARCH_ENDPOINT}")
        legacy_log.info(f"Using index: {index_name}")
        legacy_log.info(f"Azure Search Service: {azure_config['search_service_name']}")
        if not file.filename.endswith(".json"):
            raise HTTPException(status_code=400, detail="File must be a JSON file")
        temp_file_path = f"temp_upload_{file.filename}"
        try:
            with open(temp_file_path, "wb") as buffer:
                content = await file.read()
                buffer.write(content)
            legacy_log.info(
                f"Processing uploaded file: {file.filename}, size: {len(content)} bytes"
            )
            uploader = JSONToAzureUploader(
                search_endpoint=AZURE_SEARCH_ENDPOINT,
                search_key=AZURE_SEARCH_KEY,
                openai_api_key=OPENAI_API_KEY,
            )
            result = uploader.process_json_file(
                file_path=temp_file_path,
                index_name=index_name,
                generate_embeddings=generate_embeddings,
            )
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
            if result["success"]:
                return {
                    "success": True,
                    "message": f"Successfully uploaded {result['uploaded']} documents to index '{index_name}'",
                    "details": result,
                    "azure_config": {
                        "search_service": azure_config["search_service_name"],
                        "endpoint": AZURE_SEARCH_ENDPOINT,
                        "index_name": index_name,
                    },
                }
            else:
                raise HTTPException(
                    status_code=500, detail=result.get("error", "Upload failed")
                )
        except Exception as e:
            if os.path.exists(temp_file_path):
                os.remove(temp_file_path)
            raise e
    except Exception as e:
        legacy_log.error(f"Error uploading JSON to Azure: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Error uploading to Azure: {str(e)}"
        )


@legacy_router.get("/check-index-structure/{index_name}")
def check_index_structure(index_name: str):
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        BASE_DIR = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        search_service = asc["service_name"]
        api_key = asc["admin_key"]
        if not search_service or not api_key:
            raise HTTPException(status_code=500, detail="Azure configuration not found")
        endpoint = f"https://{search_service}.search.windows.net"
        credential = AzureKeyCredential(api_key)
        search_client = SearchClient(
            endpoint=endpoint, index_name=index_name, credential=credential
        )
        search_results = search_client.search("*", select="*", top=3)
        sample_documents = []
        for result in search_results:
            doc_dict = dict(result)
            sample_documents.append(
                {
                    "keys": list(doc_dict.keys()),
                    "sample_data": {
                        k: str(v)[:100] + "..." if len(str(v)) > 100 else str(v)
                        for (k, v) in doc_dict.items()
                    },
                }
            )
        return {
            "index_name": index_name,
            "search_service": search_service,
            "sample_documents": sample_documents,
            "total_samples": len(sample_documents),
        }
    except Exception as e:
        legacy_log.error(f"Error checking index structure: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error checking index structure: {str(e)}"
        )


@legacy_router.get("/test-debug")
def test_debug():
    return {
        "message": "Debug endpoint working",
        "timestamp": datetime.now().isoformat(),
        "version": "updated",
    }


@legacy_router.get("/available-indices")
def get_available_indices():
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents.indexes import SearchIndexClient

        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        azure_search_service_name = asc["service_name"]
        azure_search_api_key = asc["admin_key"]
        azure_search_endpoint = (
            f"https://{azure_search_service_name}.search.windows.net"
        )
        if not azure_search_service_name or not azure_search_api_key:
            return JSONResponse(
                {
                    "success": False,
                    "error": "Azure Search configuration not found",
                    "indices": [],
                }
            )
        credential = AzureKeyCredential(azure_search_api_key)
        index_client = SearchIndexClient(
            endpoint=azure_search_endpoint, credential=credential
        )
        indices = []
        for index in index_client.list_indexes():
            indices.append(
                {
                    "name": index.name,
                    "fields": [field.name for field in index.fields],
                    "has_embeddings": any(
                        (field.name == "embedding" for field in index.fields)
                    ),
                }
            )
        legacy_log.info(f"Found {len(indices)} available indices")
        return JSONResponse({"success": True, "indices": indices})
    except ImportError as e:
        legacy_log.error(f"Azure Search SDK not available: {str(e)}")
        return JSONResponse(
            {"success": False, "error": "Azure Search SDK not available", "indices": []}
        )
    except Exception as e:
        legacy_log.error(f"Error getting available indices: {str(e)}")
        return JSONResponse(
            {
                "success": False,
                "error": f"Error getting indices: {str(e)}",
                "indices": [],
            }
        )


@legacy_router.get("/debug-index/{index_name}")
def debug_index(index_name: str):
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        BASE_DIR = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        search_service = asc["service_name"]
        api_key = asc["admin_key"]
        if not search_service or not api_key:
            return {"error": "Azure configuration not found"}
        endpoint = f"https://{search_service}.search.windows.net"
        credential = AzureKeyCredential(api_key)
        client = SearchClient(
            endpoint=endpoint, index_name=index_name, credential=credential
        )
        search_results = client.search("*", top=1000)
        search_results_list = list(search_results)
        all_test_case_ids = set()
        all_user_story_ids = set()
        for result in search_results_list:
            test_case_id = (
                result.get("test_case_id")
                or result.get("user_story_id")
                or result.get("id")
                or result.get("unique_id")
                or "unknown"
            )
            user_story_id = (
                result.get("user_story_id")
                or result.get("unique_id")
                or result.get("id")
                or result.get("story_id")
                or "unknown"
            )
            all_test_case_ids.add(test_case_id)
            all_user_story_ids.add(user_story_id)
        qtm_22914_found = (
            "QTM-TC-22914" in all_test_case_ids or "QTM-TC-22914" in all_user_story_ids
        )
        qtm_22913_found = (
            "QTM-TC-22913" in all_test_case_ids or "QTM-TC-22913" in all_user_story_ids
        )
        return {
            "index_name": index_name,
            "total_documents": len(search_results_list),
            "all_test_case_ids": sorted(list(all_test_case_ids)),
            "all_user_story_ids": sorted(list(all_user_story_ids)),
            "qtm_22914_found": qtm_22914_found,
            "qtm_22913_found": qtm_22913_found,
            "sample_document_keys": (
                list(search_results_list[0].keys()) if search_results_list else []
            ),
        }
    except Exception as e:
        return {"error": f"Error debugging index: {str(e)}"}


@legacy_router.get("/debug-user-story/{index_name}/{user_story_id}")
def debug_user_story(index_name: str, user_story_id: str):
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        BASE_DIR = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        search_service = asc["service_name"]
        api_key = asc["admin_key"]
        if not search_service or not api_key:
            return {"error": "Azure configuration not found"}
        endpoint = f"https://{search_service}.search.windows.net"
        credential = AzureKeyCredential(api_key)
        client = SearchClient(
            endpoint=endpoint, index_name=index_name, credential=credential
        )
        search_results = client.search(
            f"user_story_id:{user_story_id} OR unique_id:{user_story_id} OR id:{user_story_id}",
            top=10,
        )
        search_results_list = list(search_results)
        if not search_results_list:
            return {
                "error": f"User story {user_story_id} not found in index {index_name}"
            }
        result = search_results_list[0]
        result_dict = dict(result)
        test_cases = []
        content = result.get("content", "")
        if isinstance(result.get("test_cases"), list):
            test_cases = result["test_cases"]
        elif isinstance(result.get("testcases"), list):
            test_cases = result["testcases"]
        elif isinstance(result.get("test_case"), list):
            test_cases = result["test_case"]
        elif isinstance(result.get("testCases"), list):
            test_cases = result["testCases"]
        if not test_cases and content:
            try:
                if isinstance(content, str) and content.strip().startswith("{"):
                    content_data = json.loads(content)
                    test_cases = (
                        content_data.get("test_cases")
                        or content_data.get("testcases")
                        or content_data.get("test_case")
                        or content_data.get("testCases")
                        or []
                    )
            except json.JSONDecodeError:
                from api.app_utils import (
                    count_test_cases_in_content,
                    parse_test_cases_from_text,
                )

                test_cases = parse_test_cases_from_text(content)
                if not test_cases:
                    test_case_count = count_test_cases_in_content(content)
                    if test_case_count > 0:
                        for i in range(test_case_count):
                            test_cases.append(
                                {
                                    "test_case_id": f"extracted_tc_{i + 1}",
                                    "test_case_title": f"Extracted Test Case {i + 1}",
                                    "test_case_description": "Test case extracted from content",
                                    "test_steps": {"plain_english": [], "bdd": []},
                                    "expected_result": "",
                                }
                            )
        test_case_count_analysis = {}
        if content:
            from api.app_utils import count_test_cases_in_content

            test_case_count_analysis = {
                "content_test_case_count": count_test_cases_in_content(content),
                "structured_test_case_count": len(test_cases),
                "content_contains_qtm_tc_27037": "QTM-TC-27037" in content,
                "content_contains_test_steps": "test_step" in content.lower()
                or "step" in content.lower(),
            }
        return {
            "user_story_id": user_story_id,
            "index_name": index_name,
            "found": True,
            "document_keys": list(result_dict.keys()),
            "raw_test_cases_field": result.get("test_cases"),
            "raw_testcases_field": result.get("testcases"),
            "raw_test_case_field": result.get("test_case"),
            "raw_testCases_field": result.get("testCases"),
            "content_preview": content[:500] if content else None,
            "extracted_test_cases_count": len(test_cases),
            "extracted_test_cases": test_cases,
            "test_case_count_analysis": test_case_count_analysis,
            "title": result.get(
                "title",
                result.get("user_story_title", result.get("story_title", "No title")),
            ),
            "description": result.get(
                "description",
                result.get(
                    "user_story_description",
                    result.get("story_description", "No description"),
                ),
            ),
        }
    except Exception as e:
        return {"error": f"Error debugging user story: {str(e)}"}


@legacy_router.get("/test-case-count/{index_name}")
def test_case_count_analysis(index_name: str):
    try:
        from api.app_utils import count_test_cases_in_content
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        BASE_DIR = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        search_service = asc["service_name"]
        api_key = asc["admin_key"]
        if not search_service or not api_key:
            return {"error": "Azure configuration not found"}
        endpoint = f"https://{search_service}.search.windows.net"
        credential = AzureKeyCredential(api_key)
        client = SearchClient(
            endpoint=endpoint, index_name=index_name, credential=credential
        )
        search_results = client.search("QTM-TC-27037", top=10)
        search_results_list = list(search_results)
        analysis_results = []
        for result in search_results_list:
            content = result.get("content", "")
            user_story_id = result.get(
                "user_story_id", result.get("unique_id", result.get("id", "unknown"))
            )
            test_case_count = count_test_cases_in_content(content) if content else 0
            analysis_results.append(
                {
                    "user_story_id": user_story_id,
                    "test_case_count": test_case_count,
                    "contains_qtm_tc_27037": "QTM-TC-27037" in content,
                    "content_preview": content[:200] if content else None,
                }
            )
        return {
            "index_name": index_name,
            "total_documents_found": len(search_results_list),
            "analysis_results": analysis_results,
        }
    except Exception as e:
        return {"error": f"Error analyzing test case count: {str(e)}"}


@legacy_router.get("/debug-qtm-tc-26957/{index_name}")
def debug_qtm_tc_26957(index_name: str):
    try:
        import json

        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        BASE_DIR = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        search_service = asc["service_name"]
        api_key = asc["admin_key"]
        if not search_service or not api_key:
            return {"error": "Azure configuration not found"}
        endpoint = f"https://{search_service}.search.windows.net"
        credential = AzureKeyCredential(api_key)
        search_client = SearchClient(
            endpoint=endpoint, index_name=index_name, credential=credential
        )
        search_results = search_client.search("QTM-TC-26957", select="*", top=10)
        results_list = list(search_results)
        debug_info = {"total_results": len(results_list), "results": []}
        for i, result in enumerate(results_list):
            result_dict = dict(result)
            debug_info["results"].append(
                {
                    "result_index": i,
                    "keys": list(result_dict.keys()),
                    "user_story_id": result_dict.get("user_story_id"),
                    "id": result_dict.get("id"),
                    "content_length": len(result_dict.get("content", "")),
                    "content_preview": (
                        result_dict.get("content", "")[:500]
                        if result_dict.get("content")
                        else None
                    ),
                    "has_test_cases_field": "test_cases" in result_dict,
                    "has_testcases_field": "testcases" in result_dict,
                    "has_test_case_field": "test_case" in result_dict,
                    "has_testCases_field": "testCases" in result_dict,
                }
            )
        return debug_info
    except Exception as e:
        legacy_log.error(f"Error debugging QTM-TC-26957: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error debugging QTM-TC-26957: {str(e)}"
        )


@legacy_router.post("/content-similarity-assessment")
def run_content_similarity_assessment(request: dict):
    try:
        from api.app_utils import (
            analyze_similarities_across_index,
            calculate_content_component_similarity,
        )

        index_name = request.get("index_name", "testcases")
        threshold = request.get("threshold", 0.75)
        max_results = request.get("max_results", 50)
        show_component_details = request.get("show_component_details", True)
        show_content_preview = request.get("show_content_preview", True)
        debug_mode = request.get("debug_mode", False)
        legacy_log.info(
            f"Starting content similarity assessment for index: {index_name}"
        )
        legacy_log.info(f"Parameters: threshold={threshold}, max_results={max_results}")
        similarity_results = analyze_similarities_across_index(index_name, threshold)
        test_case_similarities = similarity_results.get("test_case_similarities", [])
        user_story_similarities = similarity_results.get("user_story_similarities", [])
        summary = similarity_results.get("summary", {})
        total_test_cases = summary.get("total_test_cases", 0)
        total_user_stories = summary.get("total_user_stories", 0)
        potential_duplicates = len(test_case_similarities)
        high_risk = []
        medium_risk = []
        for similarity in test_case_similarities:
            overall_sim = similarity.get("similarity_scores", {}).get("overall", 0)
            tc1_content = similarity.get("test_case1", {}).get("content", "")
            tc2_content = similarity.get("test_case2", {}).get("content", "")
            if tc1_content and tc2_content:
                component_similarity = calculate_content_component_similarity(
                    tc1_content, tc2_content
                )
                overall_sim = component_similarity["overall_similarity"]
                title_sim = component_similarity["title_similarity"]
                desc_sim = component_similarity["description_similarity"]
                steps_sim = component_similarity["steps_similarity"]
                expected_sim = component_similarity["expected_similarity"]
                components1 = component_similarity["components1"]
                components2 = component_similarity["components2"]
            else:
                title_sim = similarity.get("similarity_scores", {}).get("title", 0)
                desc_sim = similarity.get("similarity_scores", {}).get("description", 0)
                steps_sim = similarity.get("similarity_scores", {}).get("steps", 0)
                expected_sim = similarity.get("similarity_scores", {}).get(
                    "expected_result", 0
                )
                components1 = {}
                components2 = {}
            result_item = {
                "test_case_1": similarity.get("test_case1", {}).get(
                    "test_case_id", "Unknown"
                ),
                "test_case_1_title": similarity.get("test_case1", {}).get(
                    "test_case_title", "Unknown"
                ),
                "user_story_1": similarity.get("test_case1", {}).get(
                    "source_user_story_id", "Unknown"
                ),
                "user_story_1_title": similarity.get("test_case1", {}).get(
                    "source_user_story_title", "Unknown"
                ),
                "test_case_2": similarity.get("test_case2", {}).get(
                    "test_case_id", "Unknown"
                ),
                "test_case_2_title": similarity.get("test_case2", {}).get(
                    "test_case_title", "Unknown"
                ),
                "user_story_2": similarity.get("test_case2", {}).get(
                    "source_user_story_id", "Unknown"
                ),
                "user_story_2_title": similarity.get("test_case2", {}).get(
                    "source_user_story_title", "Unknown"
                ),
                "similarity": overall_sim,
                "title_similarity": title_sim,
                "description_similarity": desc_sim,
                "steps_similarity": steps_sim,
                "expected_similarity": expected_sim,
                "components1": components1,
                "components2": components2,
                "test_case_1_steps": similarity.get("test_case1", {})
                .get("test_steps", {})
                .get("plain_english", []),
                "test_case_2_steps": similarity.get("test_case2", {})
                .get("test_steps", {})
                .get("plain_english", []),
            }
            if show_content_preview:
                result_item["content_preview1"] = (
                    tc1_content[:200] + "..." if len(tc1_content) > 200 else tc1_content
                )
                result_item["content_preview2"] = (
                    tc2_content[:200] + "..." if len(tc2_content) > 200 else tc2_content
                )
            if overall_sim >= 0.75:
                high_risk.append(result_item)
            elif overall_sim >= threshold:
                medium_risk.append(result_item)
        recommendations = []
        if high_risk:
            recommendations.append("Review high-risk duplicates immediately")
        if medium_risk:
            recommendations.append("Consider consolidating similar test cases")
        if len(high_risk) + len(medium_risk) > 0:
            recommendations.append("Implement automated deduplication processes")
        if not high_risk and (not medium_risk):
            recommendations.append(
                "No significant duplicates found. Your test suite appears well-organized."
            )
        if total_test_cases > 0:
            duplicate_percentage = (
                (len(high_risk) + len(medium_risk)) / total_test_cases * 100
            )
            if duplicate_percentage > 20:
                recommendations.append(
                    "High duplicate percentage detected. Consider implementing automated deduplication processes."
                )
            elif duplicate_percentage > 10:
                recommendations.append(
                    "Moderate duplicate percentage. Regular deduplication reviews recommended."
                )
        assessment_results = {
            "summary": {
                "total_records": total_user_stories,
                "total_test_cases": total_test_cases,
                "potential_duplicates": potential_duplicates,
                "high_risk": len(high_risk),
                "medium_risk": len(medium_risk),
                "duplicate_percentage": round(
                    (len(high_risk) + len(medium_risk))
                    / max(total_test_cases, 1)
                    * 100,
                    2,
                ),
            },
            "risk_analysis": {
                "high_risk": high_risk[:10],
                "medium_risk": medium_risk[:10],
            },
            "similarity_breakdown": {
                "high_risk": high_risk,
                "medium_risk": medium_risk,
            },
            "recommendations": recommendations,
            "analysis_metadata": {
                "index_name": index_name,
                "threshold": threshold,
                "max_results": max_results,
                "show_component_details": show_component_details,
                "show_content_preview": show_content_preview,
                "debug_mode": debug_mode,
                "timestamp": datetime.now().isoformat(),
            },
        }
        legacy_log.info(
            f"Content similarity assessment completed. Found {len(high_risk)} high-risk and {len(medium_risk)} medium-risk duplicates."
        )
        return assessment_results
    except Exception as e:
        legacy_log.error(f"Error in content similarity assessment: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error in content similarity assessment: {str(e)}"
        )


@legacy_router.post("/embedding-deduplication")
def run_embedding_deduplication(request: dict):
    try:
        legacy_log.info(f"Starting embedding deduplication with request: {request}")
        index_name = request.get("index_name", "assurealphapoc")
        similarity_threshold = request.get("similarity_threshold", 0.8)
        max_comparisons = request.get("max_comparisons", 100)
        show_content_preview = request.get("show_content_preview", True)
        debug_mode = request.get("debug_mode", False)
        legacy_log.info(
            f"Starting embedding deduplication analysis for index: {index_name}"
        )
        try:
            documents = get_documents_from_index(index_name)
            legacy_log.info(f"Retrieved {len(documents)} documents from index")
        except Exception as e:
            legacy_log.error(f"Error getting documents: {str(e)}")
            return JSONResponse(
                {"success": False, "error": f"Error getting documents: {str(e)}"}
            )
        if not documents:
            return JSONResponse(
                {
                    "success": False,
                    "error": f"No documents found in index '{index_name}'",
                }
            )
        embeddings_data = []
        docs_without_embeddings = []
        try:
            for i, doc in enumerate(documents):
                legacy_log.info(
                    f"Processing document {i + 1}/{len(documents)}: {doc.get('id', 'unknown')}"
                )
                embedding = doc.get(
                    "content_vector", doc.get("embedding", doc.get("vector", []))
                )
                if doc.get("content_vector"):
                    field_name = "content_vector"
                elif doc.get("embedding"):
                    field_name = "embedding"
                elif doc.get("vector"):
                    field_name = "vector"
                else:
                    field_name = "none"
                legacy_log.info(
                    f"Raw embedding type: {type(embedding)}, length: {(len(embedding) if isinstance(embedding, list) else 'N/A')}, field: {field_name}"
                )
                if isinstance(embedding, str):
                    try:
                        import json

                        embedding = json.loads(embedding)
                        legacy_log.info(
                            f"Converted string embedding to list, length: {len(embedding)}"
                        )
                    except Exception as e:
                        legacy_log.warning(
                            f"Could not parse embedding string for doc {doc.get('id')}: {str(e)}"
                        )
                        embedding = []
                if isinstance(embedding, list) and embedding:
                    if all((isinstance(x, (int, float)) for x in embedding[:10])):
                        doc_data = {
                            "id": doc.get("id", "unknown"),
                            "title": doc.get("title", "No Title"),
                            "content": doc.get("content", ""),
                            "embedding": embedding,
                            "metadata": doc.get("metadata", {}),
                        }
                        embeddings_data.append(doc_data)
                        legacy_log.info(
                            f"Added document with embedding, length: {len(embedding)}"
                        )
                    else:
                        legacy_log.warning(
                            f"Embedding for doc {doc.get('id')} contains non-numeric values"
                        )
                        docs_without_embeddings.append(
                            {
                                "id": doc.get("id", "unknown"),
                                "title": doc.get("title", "No Title"),
                                "content": doc.get("content", ""),
                                "embedding": [],
                                "metadata": doc.get("metadata", {}),
                            }
                        )
                else:
                    docs_without_embeddings.append(
                        {
                            "id": doc.get("id", "unknown"),
                            "title": doc.get("title", "No Title"),
                            "content": doc.get("content", ""),
                            "embedding": [],
                            "metadata": doc.get("metadata", {}),
                        }
                    )
                    legacy_log.info(f"Document {doc.get('id')} has no valid embedding")
        except Exception as e:
            legacy_log.error(f"Error processing documents: {str(e)}")
            return JSONResponse(
                {"success": False, "error": f"Error processing documents: {str(e)}"}
            )
        legacy_log.info(f"Found {len(embeddings_data)} documents with embeddings")
        legacy_log.info(
            f"Found {len(docs_without_embeddings)} documents without embeddings"
        )
        if not embeddings_data:
            return JSONResponse(
                {
                    "success": False,
                    "error": f"No embeddings found in documents. Total documents: {len(documents)}, Documents with embeddings: {len(embeddings_data)}",
                }
            )
        similarities = []
        comparison_count = 0
        legacy_log.info(
            f"Starting similarity calculations for {len(embeddings_data)} documents"
        )
        for i in range(len(embeddings_data)):
            for j in range(i + 1, len(embeddings_data)):
                if comparison_count >= max_comparisons:
                    break
                try:
                    doc1 = embeddings_data[i]
                    doc2 = embeddings_data[j]
                    legacy_log.info(
                        f"Processing comparison {comparison_count + 1}: {doc1['id']} ↔ {doc2['id']}"
                    )
                    if debug_mode:
                        legacy_log.info(
                            f"Debug: Doc1 available fields: {list(doc1.keys())}"
                        )
                        legacy_log.info(
                            f"Debug: Doc1 test_case_title: {doc1.get('test_case_title', 'NOT FOUND')}"
                        )
                        legacy_log.info(
                            f"Debug: Doc1 test_steps: {(doc1.get('test_steps', 'NOT FOUND')[:100] if doc1.get('test_steps') else 'NOT FOUND')}"
                        )
                        legacy_log.info(
                            f"Debug: Doc1 expected_result: {(doc1.get('expected_result', 'NOT FOUND')[:100] if doc1.get('expected_result') else 'NOT FOUND')}"
                        )
                        legacy_log.info(
                            f"Debug: Doc2 available fields: {list(doc2.keys())}"
                        )
                        legacy_log.info(
                            f"Debug: Doc2 test_case_title: {doc2.get('test_case_title', 'NOT FOUND')}"
                        )
                        legacy_log.info(
                            f"Debug: Doc2 test_steps: {(doc2.get('test_steps', 'NOT FOUND')[:100] if doc2.get('test_steps') else 'NOT FOUND')}"
                        )
                        legacy_log.info(
                            f"Debug: Doc2 expected_result: {(doc2.get('expected_result', 'NOT FOUND')[:100] if doc2.get('expected_result') else 'NOT FOUND')}"
                        )
                    doc1_components = extract_test_case_components(doc1)
                    doc2_components = extract_test_case_components(doc2)
                    if debug_mode:
                        legacy_log.info(
                            f"Debug: Doc1 extracted components: {doc1_components}"
                        )
                        legacy_log.info(
                            f"Debug: Doc2 extracted components: {doc2_components}"
                        )
                    component_similarities = calculate_component_similarities(
                        doc1_components, doc2_components
                    )
                    overall_similarity = calculate_cosine_similarity(
                        doc1["embedding"], doc2["embedding"]
                    )
                    title_sim = component_similarities.get("title", 0.0)
                    desc_sim = component_similarities.get("description", 0.0)
                    steps_sim = component_similarities.get("steps", 0.0)
                    expected_sim = component_similarities.get("expected_results", 0.0)
                    if title_sim >= 0.95 and expected_sim >= 0.9:
                        weighted_similarity = (
                            title_sim * 0.35
                            + desc_sim * 0.15
                            + steps_sim * 0.25
                            + expected_sim * 0.25
                        )
                    elif steps_sim >= 0.95:
                        weighted_similarity = (
                            title_sim * 0.25
                            + desc_sim * 0.15
                            + steps_sim * 0.35
                            + expected_sim * 0.25
                        )
                    elif title_sim >= 0.9 and expected_sim >= 0.85:
                        weighted_similarity = (
                            title_sim * 0.3
                            + desc_sim * 0.2
                            + steps_sim * 0.25
                            + expected_sim * 0.25
                        )
                    else:
                        weighted_similarity = (
                            title_sim * 0.3
                            + desc_sim * 0.2
                            + steps_sim * 0.25
                            + expected_sim * 0.25
                        )
                    if debug_mode:
                        legacy_log.info(f"Debug: Comparing {doc1['id']} ↔ {doc2['id']}")
                        legacy_log.info(
                            f"Debug: Overall embedding similarity = {overall_similarity:.6f}"
                        )
                        legacy_log.info(
                            f"Debug: Weighted component similarity = {weighted_similarity:.6f}"
                        )
                        legacy_log.info(f"Debug: Title similarity = {title_sim:.6f}")
                        legacy_log.info(
                            f"Debug: Description similarity = {desc_sim:.6f}"
                        )
                        legacy_log.info(f"Debug: Steps similarity = {steps_sim:.6f}")
                        legacy_log.info(
                            f"Debug: Expected results similarity = {expected_sim:.6f}"
                        )
                    similarity_data = {
                        "doc1_id": doc1["id"],
                        "doc1_title": doc1.get(
                            "test_case_title", doc1.get("title", "")
                        ),
                        "doc2_id": doc2["id"],
                        "doc2_title": doc2.get(
                            "test_case_title", doc2.get("title", "")
                        ),
                        "overall_similarity": overall_similarity,
                        "weighted_similarity": weighted_similarity,
                        "component_similarities": component_similarities,
                        "doc1_components": doc1_components,
                        "doc2_components": doc2_components,
                        "similarity_analysis": {
                            "high_title_similarity": title_sim >= 0.9,
                            "high_steps_similarity": steps_sim >= 0.85,
                            "high_expected_similarity": expected_sim >= 0.85,
                            "very_high_title_similarity": title_sim >= 0.95,
                            "very_high_steps_similarity": steps_sim >= 0.95,
                            "very_high_expected_similarity": expected_sim >= 0.95,
                        },
                    }
                    if show_content_preview:
                        similarity_data["doc1_content"] = (
                            doc1["content"][:200] + "..."
                            if len(doc1["content"]) > 200
                            else doc1["content"]
                        )
                        similarity_data["doc2_content"] = (
                            doc2["content"][:200] + "..."
                            if len(doc2["content"]) > 200
                            else doc2["content"]
                        )
                    similarities.append(similarity_data)
                    comparison_count += 1
                    legacy_log.info(
                        f"Successfully processed comparison {comparison_count}"
                    )
                except Exception as e:
                    legacy_log.error(f"Error comparing documents {i} and {j}: {str(e)}")
                    import traceback

                    legacy_log.error(f"Traceback: {traceback.format_exc()}")
                    continue
            if comparison_count >= max_comparisons:
                break
        similarities.sort(key=lambda x: x["overall_similarity"], reverse=True)
        high_similarities = []
        for sim in similarities:
            try:
                overall_sim = sim["overall_similarity"]
                weighted_sim = sim.get("weighted_similarity", 0.0)
                component_sims = sim["component_similarities"]
                similarity_analysis = sim.get("similarity_analysis", {})
                high_component_sim = any(
                    (score >= similarity_threshold for score in component_sims.values())
                )
                very_high_title = similarity_analysis.get(
                    "very_high_title_similarity", False
                )
                very_high_steps = similarity_analysis.get(
                    "very_high_steps_similarity", False
                )
                very_high_expected = similarity_analysis.get(
                    "very_high_expected_similarity", False
                )
                high_title = similarity_analysis.get("high_title_similarity", False)
                high_steps = similarity_analysis.get("high_steps_similarity", False)
                high_expected = similarity_analysis.get(
                    "high_expected_similarity", False
                )
                should_include = False
                if overall_sim >= similarity_threshold:
                    should_include = True
                elif weighted_sim >= similarity_threshold:
                    should_include = True
                elif high_component_sim:
                    should_include = True
                elif very_high_title or very_high_steps or very_high_expected:
                    should_include = True
                elif high_title and high_expected or (high_steps and high_expected):
                    should_include = True
                if should_include:
                    sim["duplicate_reasons"] = []
                    if very_high_title:
                        sim["duplicate_reasons"].append(
                            f"Very high title similarity: {component_sims.get('title', 0):.3f}"
                        )
                    elif high_title:
                        sim["duplicate_reasons"].append(
                            f"High title similarity: {component_sims.get('title', 0):.3f}"
                        )
                    if very_high_steps:
                        sim["duplicate_reasons"].append(
                            f"Very high steps similarity: {component_sims.get('steps', 0):.3f}"
                        )
                    elif high_steps:
                        sim["duplicate_reasons"].append(
                            f"High steps similarity: {component_sims.get('steps', 0):.3f}"
                        )
                    if very_high_expected:
                        sim["duplicate_reasons"].append(
                            f"Very high expected result similarity: {component_sims.get('expected_results', 0):.3f}"
                        )
                    elif high_expected:
                        sim["duplicate_reasons"].append(
                            f"High expected result similarity: {component_sims.get('expected_results', 0):.3f}"
                        )
                    if high_title and high_expected:
                        sim["duplicate_reasons"].append(
                            "High title and expected result combination"
                        )
                    if high_steps and high_expected:
                        sim["duplicate_reasons"].append(
                            "High steps and expected result combination"
                        )
                    high_similarities.append(sim)
            except Exception as e:
                legacy_log.error(
                    f"Error processing similarity: {str(e)}, similarity data: {sim}"
                )
                continue
        if debug_mode:
            legacy_log.info(f"Debug: Threshold = {similarity_threshold}")
            legacy_log.info(f"Debug: Total similarities = {len(similarities)}")
            legacy_log.info(
                f"Debug: High similarities (>= {similarity_threshold}) = {len(high_similarities)}"
            )
            if similarities:
                sample_sims = similarities[:5]
                for sim in sample_sims:
                    legacy_log.info(
                        f"Debug: Sample similarity {sim['doc1_id']} ↔ {sim['doc2_id']}: {sim['overall_similarity']:.6f}"
                    )
        similar_groups = group_similar_documents(high_similarities)
        results = {
            "success": True,
            "total_documents": len(documents),
            "total_embeddings": len(embeddings_data),
            "total_comparisons": len(similarities),
            "high_similarity_pairs": len(high_similarities),
            "similarity_groups": similar_groups,
            "all_similarities": similarities,
            "threshold": similarity_threshold,
            "index_name": index_name,
        }
        if debug_mode:
            legacy_log.info(
                f"Debug mode: Processed {len(embeddings_data)} documents with embeddings"
            )
            legacy_log.info(
                f"Debug mode: Performed {len(similarities)} similarity comparisons"
            )
            legacy_log.info(
                f"Debug mode: Found {len(high_similarities)} pairs above threshold {similarity_threshold}"
            )
        legacy_log.info(
            f"Embedding deduplication analysis completed. Found {len(high_similarities)} high similarity pairs."
        )
        return JSONResponse(results)
    except Exception as e:
        legacy_log.error(f"Error in embedding deduplication: {str(e)}")
        return JSONResponse(
            {"success": False, "error": f"Error during embedding analysis: {str(e)}"}
        )


@legacy_router.post("/parse-image-requirement/")
async def parse_image_requirement(
    file: UploadFile = File(...), context_content: str = Form("")
):
    try:
        file_bytes = await file.read()
        extracted_images = []
        if (
            file.content_type
            == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ):
            extracted_images = extract_images_from_docx(file_bytes)
        elif file.content_type == "application/pdf":
            extracted_images = extract_images_from_pdf(file_bytes)
        else:
            raise HTTPException(
                status_code=400, detail=f"Unsupported file type: {file.content_type}"
            )
        if not extracted_images:
            raise HTTPException(
                status_code=400, detail="No images found in the uploaded file."
            )
        legacy_log.info(
            f"Extracted {len(extracted_images)} images from file: {file.filename}"
        )
        all_user_stories = []
        all_test_cases = []
        unique_ids = []
        formatted_user_stories_list = []
        formatted_test_cases_list = []
        sheets_dict = {}
        for idx, img_bytes in enumerate(extracted_images, start=1):
            legacy_log.info(f"Processing image {idx}/{len(extracted_images)}")
            result = parse_image_with_azure(img_bytes, context_content)
            user_story_format = load_json_as_text("templates/user_story_template.json")
            user_story_data = parse_image_requirements_text(
                json.dumps(result), context_content, user_story_format
            )
            if (
                not isinstance(user_story_data, dict)
                or "user_stories" not in user_story_data
            ):
                legacy_log.warning(f"Invalid user story for image {idx}, skipping.")
                continue
            all_criteria = []
            base_story = None
            for story in user_story_data["user_stories"]:
                if "acceptance_criteria" in story:
                    all_criteria.extend(story["acceptance_criteria"])
                if not base_story:
                    base_story = story
            if not base_story:
                legacy_log.warning(
                    f"No valid base user story for image {idx}. Skipping."
                )
                continue
            base_story["acceptance_criteria"] = list(set(all_criteria))
            single_image_story = {"user_stories": [base_story]}
            single_image_story = update_user_story_ids(single_image_story)
            test_case = generate_test_case_from_user_story(
                single_image_story, context_content
            )
            unique_id = fetch_user_story_id(test_case)
            if not unique_id:
                raise HTTPException(
                    status_code=500,
                    detail=f"Failed to generate unique ID for image {idx}",
                )
            jsonfiles_dir = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), "jsonfiles"
            )
            user_stories_dir = os.path.join(jsonfiles_dir, "user_stories_jsons")
            test_cases_dir = os.path.join(jsonfiles_dir, "final_test_cases_jsons")
            os.makedirs(user_stories_dir, exist_ok=True)
            os.makedirs(test_cases_dir, exist_ok=True)
            user_story_path = os.path.join(
                user_stories_dir, f"{unique_id}_user_story.json"
            )
            test_case_path = os.path.join(
                test_cases_dir, f"{unique_id}_final_testcases_output.json"
            )
            validate_and_save_json(single_image_story, output_file=user_story_path)
            validate_and_save_json(test_case, output_file=test_case_path)
            formatted_user_story = format_user_stories(single_image_story)
            formatted_test_case = format_test_cases_only(test_case)
            formatted_user_stories_list.append(formatted_user_story)
            formatted_test_cases_list.append(formatted_test_case)
            create_vector_azure_ada(unique_id, context_content=context_content)
            sheets = export(test_case_path)
            sheets_dict[unique_id] = sheets or {}
            with open(user_story_path, "r") as file:
                user_story_json = json.load(file)
            with open(test_case_path, "r") as file:
                test_case_json = json.load(file)
            all_user_stories.append(user_story_json)
            all_test_cases.append(test_case_json)
            unique_ids.append(unique_id)
            legacy_log.info(
                f"Processed user story {unique_id} with {len(all_criteria)} acceptance criteria."
            )
        if not all_user_stories:
            raise HTTPException(
                status_code=500, detail="No valid user stories generated from images."
            )
        return {
            "unique_id": unique_ids[-1],
            "unique_ids": unique_ids,
            "formatted_user_stories": "\n\n".join(formatted_user_stories_list),
            "formatted_test_cases": "\n\n".join(formatted_test_cases_list),
            "user_story_json": {
                "user_stories": [s for u in all_user_stories for s in u["user_stories"]]
            },
            "test_case_json": {
                "user_stories": [s for u in all_test_cases for s in u["user_stories"]]
            },
            "sheets": sheets_dict,
        }
    except HTTPException as e:
        raise e
    except Exception as e:
        legacy_log.error(f"Error parsing images: {str(e)}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Image parsing failed: {str(e)}")


def calculate_cosine_similarity(
    embedding1: List[float], embedding2: List[float]
) -> float:
    try:
        import numpy as np

        if not isinstance(embedding1, list) or not isinstance(embedding2, list):
            legacy_log.error(
                f"Invalid embedding types: {type(embedding1)}, {type(embedding2)}"
            )
            return 0.0
        if not embedding1 or not embedding2:
            legacy_log.error("Empty embeddings provided")
            return 0.0
        if not all((isinstance(x, (int, float)) for x in embedding1)) or not all(
            (isinstance(x, (int, float)) for x in embedding2)
        ):
            legacy_log.error("Non-numeric values in embeddings")
            return 0.0
        vec1 = np.array(embedding1, dtype=float)
        vec2 = np.array(embedding2, dtype=float)
        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)
        if norm1 == 0 or norm2 == 0:
            return 0.0
        similarity = dot_product / (norm1 * norm2)
        return float(similarity)
    except ImportError as e:
        legacy_log.error(f"Numpy not available: {str(e)}")
        try:
            if not embedding1 or not embedding2:
                return 0.0
            dot_product = sum((a * b for (a, b) in zip(embedding1, embedding2)))
            norm1 = sum((a * a for a in embedding1)) ** 0.5
            norm2 = sum((b * b for b in embedding2)) ** 0.5
            if norm1 == 0 or norm2 == 0:
                return 0.0
            similarity = dot_product / (norm1 * norm2)
            return float(similarity)
        except Exception as e2:
            legacy_log.error(f"Error in manual calculation: {str(e2)}")
            return 0.0
    except Exception as e:
        legacy_log.error(f"Error calculating similarity: {str(e)}")
        return 0.0


def group_similar_documents(similarities: List[Dict]) -> List[List[str]]:
    if not similarities:
        return []
    similar_docs = {}
    for sim in similarities:
        doc1_id = sim["doc1_id"]
        doc2_id = sim["doc2_id"]
        if doc1_id not in similar_docs:
            similar_docs[doc1_id] = set()
        if doc2_id not in similar_docs:
            similar_docs[doc2_id] = set()
        similar_docs[doc1_id].add(doc2_id)
        similar_docs[doc2_id].add(doc1_id)
    visited = set()
    groups = []
    for doc_id in similar_docs:
        if doc_id not in visited:
            group = set()
            stack = [doc_id]
            while stack:
                current = stack.pop()
                if current not in visited:
                    visited.add(current)
                    group.add(current)
                    if current in similar_docs:
                        for neighbor in similar_docs[current]:
                            if neighbor not in visited:
                                stack.append(neighbor)
            if len(group) > 1:
                groups.append(list(group))
    return groups


def get_documents_from_index(index_name: str) -> List[Dict]:
    try:
        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents import SearchClient

        from api.app_utils import _get_azure_search_config
        asc = _get_azure_search_config()
        azure_search_service_name = asc["service_name"]
        azure_search_api_key = asc["admin_key"]
        azure_search_endpoint = (
            f"https://{azure_search_service_name}.search.windows.net"
        )
        legacy_log.info(
            f"Connecting to Azure Search: {azure_search_service_name}, Index: {index_name}"
        )
        if not azure_search_service_name or not azure_search_api_key:
            legacy_log.error("Azure Search configuration not found")
            legacy_log.error(f"Service Name: {azure_search_service_name}")
            legacy_log.error(
                f"API Key: {('Present' if azure_search_api_key else 'Missing')}"
            )
            return []
        credential = AzureKeyCredential(azure_search_api_key)
        search_client = SearchClient(
            endpoint=azure_search_endpoint, index_name=index_name, credential=credential
        )
        legacy_log.info(
            f"Searching for documents in index '{index_name}' with select=['*']..."
        )
        try:
            search_results = search_client.search(
                search_text="*", select=["*"], top=1000
            )
            documents = []
            embedding_count = 0
            field_names = set()
            for result in search_results:
                if len(documents) == 0:
                    legacy_log.info(
                        f"Available fields in first document: {list(result.keys())}"
                    )
                embedding = result.get(
                    "content_vector", result.get("embedding", result.get("vector", []))
                )
                doc = dict(result)
                doc["embedding"] = embedding
                documents.append(doc)
                if doc["embedding"] and len(doc["embedding"]) > 0:
                    embedding_count += 1
                field_names.update(result.keys())
            legacy_log.info(
                f"Retrieved {len(documents)} total documents from index '{index_name}'"
            )
            legacy_log.info(f"Found {embedding_count} documents with embeddings")
            legacy_log.info(f"Available fields: {sorted(list(field_names))}")
            if len(documents) == 0:
                legacy_log.warning(
                    f"No documents found in index '{index_name}', trying alternative search..."
                )
                field_combinations = [
                    ["id", "test_case_title", "test_case_description", "vector"],
                    ["id", "title", "content", "vector"],
                    ["id", "test_case_title", "test_case_description", "embedding"],
                    ["id", "title", "content", "embedding"],
                    ["id", "test_case_title", "test_case_description"],
                    ["id", "title", "content"],
                    ["id", "vector"],
                    ["id", "embedding"],
                ]
                for fields in field_combinations:
                    legacy_log.info(f"Trying fields: {fields}")
                    try:
                        search_results = search_client.search(
                            search_text="*", select=fields, top=1000
                        )
                        for result in search_results:
                            embedding = result.get(
                                "embedding", result.get("vector", [])
                            )
                            doc = {
                                "id": result.get("id", ""),
                                "title": result.get(
                                    "test_case_title", result.get("title", "No Title")
                                ),
                                "content": result.get(
                                    "test_case_description", result.get("content", "")
                                ),
                                "embedding": embedding,
                                "metadata": {},
                            }
                            documents.append(doc)
                            if doc["embedding"] and len(doc["embedding"]) > 0:
                                embedding_count += 1
                        if documents:
                            legacy_log.info(
                                f"Alternative search with {fields} found {len(documents)} documents, {embedding_count} with embeddings"
                            )
                            break
                    except Exception as e:
                        legacy_log.warning(f"Error with fields {fields}: {str(e)}")
                        continue
            if len(documents) == 0:
                legacy_log.error(
                    f"No documents found in index '{index_name}' with any field combination"
                )
                return []
            return documents
        except Exception as search_error:
            legacy_log.error(f"Search error: {str(search_error)}")
            return []
    except ImportError as e:
        legacy_log.error(f"Azure Search SDK not available: {str(e)}")
        legacy_log.info("Falling back to mock data for demonstration")
        return get_mock_documents()
    except Exception as e:
        legacy_log.error(f"Error getting documents from index '{index_name}': {str(e)}")
        legacy_log.info("Falling back to mock data for demonstration")
        return get_mock_documents()


def extract_test_case_components(doc: Dict) -> Dict[str, str]:
    components = {
        "title": "",
        "description": "",
        "steps": "",
        "expected_results": "",
        "test_case_id": "",
    }
    if doc.get("test_case_title"):
        components["title"] = doc.get("test_case_title", "")
    if doc.get("test_case_description"):
        components["description"] = doc.get("test_case_description", "")
    if doc.get("test_steps_plain_english"):
        components["steps"] = doc.get("test_steps_plain_english", "")
    if doc.get("expected_result"):
        components["expected_results"] = doc.get("expected_result", "")
    if doc.get("test_case_id"):
        components["test_case_id"] = doc.get("test_case_id", "")
    if components["title"]:
        return components
    if doc.get("content"):
        try:
            content_data = json.loads(doc["content"])
            if isinstance(content_data, dict):
                test_case = content_data.get("test_case", {})
                if not test_case:
                    user_stories = content_data.get("user_stories", [])
                    for story in user_stories:
                        test_cases = story.get("test_cases", [])
                        if test_cases:
                            test_case = test_cases[0]
                            break
                if test_case:
                    components["title"] = test_case.get("test_case_title", "")
                    components["description"] = test_case.get(
                        "test_case_description", ""
                    )
                    test_steps = test_case.get("test_steps", {})
                    if isinstance(test_steps, dict):
                        plain_english = test_steps.get("plain_english", [])
                        if isinstance(plain_english, list):
                            components["steps"] = "\n".join(plain_english)
                        else:
                            components["steps"] = str(plain_english)
                    else:
                        components["steps"] = str(test_steps)
                    components["expected_results"] = test_case.get(
                        "expected_result", ""
                    )
                    components["test_case_id"] = test_case.get("test_case_id", "")
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            legacy_log.warning(f"Error parsing content field: {e}")
    return components


def calculate_component_similarities(
    components1: Dict[str, str], components2: Dict[str, str]
) -> Dict[str, float]:
    similarities = {}
    for component in ["title", "description", "steps", "expected_results"]:
        text1 = components1.get(component, "")
        text2 = components2.get(component, "")
        if text1 and text2:
            if component == "steps":
                similarity = calculate_enhanced_steps_similarity(text1, text2)
            elif component == "expected_results":
                similarity = calculate_enhanced_expected_result_similarity(text1, text2)
            else:
                similarity = calculate_text_similarity(text1, text2)
        else:
            similarity = 0.0
        similarities[component] = similarity
    return similarities


def calculate_enhanced_steps_similarity(steps1: str, steps2: str) -> float:
    try:
        steps1_list = [step.strip() for step in steps1.split("\n") if step.strip()]
        steps2_list = [step.strip() for step in steps2.split("\n") if step.strip()]
        if not steps1_list and (not steps2_list):
            return 1.0
        elif not steps1_list or not steps2_list:
            return 0.0
        step_similarities = []
        max_steps = max(len(steps1_list), len(steps2_list))
        for i in range(max_steps):
            step1 = steps1_list[i] if i < len(steps1_list) else ""
            step2 = steps2_list[i] if i < len(steps2_list) else ""
            if step1 and step2:
                step_sim = calculate_text_similarity(step1, step2)
                step_similarities.append(step_sim)
            elif step1 or step2:
                step_similarities.append(0.0)
        if step_similarities:
            weighted_sum = 0.0
            total_weight = 0.0
            for i, sim in enumerate(step_similarities):
                weight = 1.0 / (i + 1)
                weighted_sum += sim * weight
                total_weight += weight
            return weighted_sum / total_weight if total_weight > 0 else 0.0
        else:
            return 0.0
    except Exception as e:
        legacy_log.error(f"Error calculating enhanced steps similarity: {str(e)}")
        return calculate_text_similarity(steps1, steps2)


def calculate_enhanced_expected_result_similarity(result1: str, result2: str) -> float:
    try:
        base_similarity = calculate_text_similarity(result1, result2)
        result1_lower = result1.lower()
        result2_lower = result2.lower()
        success_patterns = [
            "success",
            "successful",
            "should be",
            "will be",
            "must be",
            "expected",
        ]
        error_patterns = [
            "error",
            "fail",
            "invalid",
            "denied",
            "rejected",
            "should not",
        ]
        result1_success = any(
            (pattern in result1_lower for pattern in success_patterns)
        )
        result2_success = any(
            (pattern in result2_lower for pattern in success_patterns)
        )
        result1_error = any((pattern in result1_lower for pattern in error_patterns))
        result2_error = any((pattern in result2_lower for pattern in error_patterns))
        pattern_boost = 0.0
        if result1_success and result2_success:
            pattern_boost = 0.1
        elif result1_error and result2_error:
            pattern_boost = 0.1
        elif result1_success and result2_error or (result1_error and result2_success):
            pattern_boost = -0.1
        enhanced_similarity = min(1.0, max(0.0, base_similarity + pattern_boost))
        return enhanced_similarity
    except Exception as e:
        legacy_log.error(
            f"Error calculating enhanced expected result similarity: {str(e)}"
        )
        return calculate_text_similarity(result1, result2)


def calculate_text_similarity(text1: str, text2: str) -> float:
    try:
        words1 = set(text1.lower().split())
        words2 = set(text2.lower().split())
        if not words1 and (not words2):
            return 1.0
        elif not words1 or not words2:
            return 0.0
        intersection = words1.intersection(words2)
        union = words1.union(words2)
        jaccard_similarity = len(intersection) / len(union)
        from collections import Counter

        counter1 = Counter(words1)
        counter2 = Counter(words2)
        all_words = set(counter1.keys()).union(set(counter2.keys()))
        vec1 = [counter1.get(word, 0) for word in all_words]
        vec2 = [counter2.get(word, 0) for word in all_words]
        cosine_sim = calculate_cosine_similarity(vec1, vec2)
        combined_similarity = 0.6 * jaccard_similarity + 0.4 * cosine_sim
        return combined_similarity
    except Exception as e:
        legacy_log.error(f"Error calculating text similarity: {str(e)}")
        return 0.0


def get_mock_documents() -> List[Dict]:
    return [
        {
            "id": "QTM-TC-23327",
            "title": "User Login Test Case",
            "content": "Test Case ID: QTM-TC-23327\nTitle: User Login Test Case\nDescription: Verify user can login with valid credentials\nSteps: 1. Enter username 2. Enter password 3. Click login\nExpected Results: User should be logged in successfully",
            "embedding": [0.1] * 1536,
            "metadata": {"created_date": "2024-01-15"},
        },
        {
            "id": "QTM-TC-23328",
            "title": "User Login Verification",
            "content": "Test Case ID: QTM-TC-23328\nTitle: User Login Verification\nDescription: Test user login functionality with valid credentials\nSteps: 1. Enter valid username 2. Enter valid password 3. Click login button\nExpected Results: User should be logged in successfully",
            "embedding": [0.2] * 1536,
            "metadata": {"created_date": "2024-01-15"},
        },
    ]


@legacy_router.post("/deduplication-assessment")
def run_deduplication_assessment(request: dict):
    try:
        from api.app_utils import analyze_similarities_across_index

        index_name = request.get("index_name", "testcases")
        threshold = request.get("threshold", 0.85)
        analysis_type = request.get("analysis_type", "Comprehensive")
        include_test_steps = request.get("include_test_steps", True)
        include_user_stories = request.get("include_user_stories", True)
        show_details = request.get("show_details", True)
        legacy_log.info(f"Starting deduplication assessment for index: {index_name}")
        legacy_log.info(
            f"Parameters: threshold={threshold}, analysis_type={analysis_type}"
        )
        similarity_results = analyze_similarities_across_index(index_name, threshold)
        test_case_similarities = similarity_results.get("test_case_similarities", [])
        user_story_similarities = similarity_results.get("user_story_similarities", [])
        summary = similarity_results.get("summary", {})
        total_test_cases = summary.get("total_test_cases", 0)
        total_user_stories = summary.get("total_user_stories", 0)
        potential_duplicates = len(test_case_similarities)
        high_risk = []
        medium_risk = []
        for similarity in test_case_similarities:
            overall_sim = similarity.get("similarity_scores", {}).get("overall", 0)
            if overall_sim >= 0.75:
                tc1 = similarity.get("test_case1", {})
                tc2 = similarity.get("test_case2", {})
                scores = similarity.get("similarity_scores", {})
                high_risk.append(
                    {
                        "test_case_1": tc1.get("test_case_id", "Unknown"),
                        "test_case_1_title": tc1.get("test_case_title", "Unknown")
                        or "Unknown",
                        "test_case_1_steps": tc1.get("test_steps", {}).get(
                            "plain_english", []
                        ),
                        "user_story_1": tc1.get("user_story_id", "Unknown"),
                        "user_story_1_title": tc1.get("user_story_title", "Unknown")
                        or "Unknown",
                        "test_case_2": tc2.get("test_case_id", "Unknown"),
                        "test_case_2_title": tc2.get("test_case_title", "Unknown")
                        or "Unknown",
                        "test_case_2_steps": tc2.get("test_steps", {}).get(
                            "plain_english", []
                        ),
                        "user_story_2": tc2.get("user_story_id", "Unknown"),
                        "user_story_2_title": tc2.get("user_story_title", "Unknown")
                        or "Unknown",
                        "similarity": overall_sim,
                        "title_similarity": scores.get("title", 0),
                        "description_similarity": scores.get("description", 0),
                        "steps_similarity": scores.get("steps", 0),
                        "expected_similarity": scores.get("expected_result", 0),
                    }
                )
            elif overall_sim >= threshold:
                tc1 = similarity.get("test_case1", {})
                tc2 = similarity.get("test_case2", {})
                scores = similarity.get("similarity_scores", {})
                medium_risk.append(
                    {
                        "test_case_1": tc1.get("test_case_id", "Unknown"),
                        "test_case_1_title": tc1.get("test_case_title", "Unknown")
                        or "Unknown",
                        "test_case_1_steps": tc1.get("test_steps", {}).get(
                            "plain_english", []
                        ),
                        "user_story_1": tc1.get("user_story_id", "Unknown"),
                        "user_story_1_title": tc1.get("user_story_title", "Unknown")
                        or "Unknown",
                        "test_case_2": tc2.get("test_case_id", "Unknown"),
                        "test_case_2_title": tc2.get("test_case_title", "Unknown")
                        or "Unknown",
                        "test_case_2_steps": tc2.get("test_steps", {}).get(
                            "plain_english", []
                        ),
                        "user_story_2": tc2.get("user_story_id", "Unknown"),
                        "user_story_2_title": tc2.get("user_story_title", "Unknown")
                        or "Unknown",
                        "similarity": overall_sim,
                        "title_similarity": scores.get("title", 0),
                        "description_similarity": scores.get("description", 0),
                        "steps_similarity": scores.get("steps", 0),
                        "expected_similarity": scores.get("expected_result", 0),
                    }
                )
        recommendations = []
        if high_risk:
            recommendations.append(
                f"Found {len(high_risk)} high-risk duplicate pairs (≥75% similarity). Consider immediate review and consolidation."
            )
        if medium_risk:
            recommendations.append(
                f"Found {len(medium_risk)} medium-risk duplicate pairs (≥{threshold * 100}% similarity). Review for potential consolidation."
            )
        if not high_risk and (not medium_risk):
            recommendations.append(
                "No significant duplicates found. Your test suite appears well-organized."
            )
        if total_test_cases > 0:
            duplicate_percentage = (
                (len(high_risk) + len(medium_risk)) / total_test_cases * 100
            )
            if duplicate_percentage > 20:
                recommendations.append(
                    "High duplicate percentage detected. Consider implementing automated deduplication processes."
                )
            elif duplicate_percentage > 10:
                recommendations.append(
                    "Moderate duplicate percentage. Regular deduplication reviews recommended."
                )
        assessment_results = {
            "summary": {
                "total_records": total_user_stories,
                "total_test_cases": total_test_cases,
                "potential_duplicates": potential_duplicates,
                "high_risk": len(high_risk),
                "medium_risk": len(medium_risk),
                "duplicate_percentage": round(
                    (len(high_risk) + len(medium_risk))
                    / max(total_test_cases, 1)
                    * 100,
                    2,
                ),
            },
            "risk_analysis": {
                "high_risk": high_risk[:10],
                "medium_risk": medium_risk[:10],
            },
            "similarity_breakdown": {
                "high_risk": high_risk,
                "medium_risk": medium_risk,
            },
            "recommendations": recommendations,
            "analysis_metadata": {
                "index_name": index_name,
                "threshold": threshold,
                "analysis_type": analysis_type,
                "include_test_steps": include_test_steps,
                "include_user_stories": include_user_stories,
                "timestamp": datetime.now().isoformat(),
            },
        }
        legacy_log.info(
            f"Deduplication assessment completed. Found {len(high_risk)} high-risk and {len(medium_risk)} medium-risk duplicates."
        )
        return assessment_results
    except Exception as e:
        legacy_log.error(f"Error in deduplication assessment: {e}")
        raise HTTPException(
            status_code=500, detail=f"Error in deduplication assessment: {str(e)}"
        )


@legacy_router.post("/poc-similarity-analysis")
def run_poc_similarity_analysis(request: dict):
    try:
        index_name = request.get("index_name", "poc")
        similarity_threshold = request.get("similarity_threshold", 0.1)
        max_results = request.get("max_results", 50)
        debug_mode = request.get("debug_mode", False)
        legacy_log.info(f"Starting simple embedding comparison for index: {index_name}")
        documents = get_documents_from_index(index_name)
        if not documents:
            return {
                "success": False,
                "error": f"No documents found in index {index_name}",
            }
        legacy_log.info(f"Found {len(documents)} documents in index {index_name}")
        similarities = []
        for i in range(len(documents)):
            for j in range(i + 1, len(documents)):
                doc1 = documents[i]
                doc2 = documents[j]
                embedding1 = doc1.get("embedding", [])
                embedding2 = doc2.get("embedding", [])
                if embedding1 and embedding2 and (len(embedding1) == len(embedding2)):
                    similarity = calculate_cosine_similarity(embedding1, embedding2)
                else:
                    text1 = f"{doc1.get('test_case_title', '')} {doc1.get('test_case_description', '')} {doc1.get('expected_result', '')}"
                    text2 = f"{doc2.get('test_case_title', '')} {doc2.get('test_case_description', '')} {doc2.get('expected_result', '')}"
                    similarity = fast_cosine_similarity(text1, text2)
                similarity_result = {
                    "doc1_id": doc1.get("id", ""),
                    "doc2_id": doc2.get("id", ""),
                    "doc1_test_case_id": doc1.get("test_case_id", ""),
                    "doc2_test_case_id": doc2.get("test_case_id", ""),
                    "cosine_similarity": round(similarity, 4),
                    "doc1_data": {
                        "title": doc1.get("test_case_title", ""),
                        "description": doc1.get("test_case_description", ""),
                        "test_steps": doc1.get("test_steps_plain_english", ""),
                        "expected_result": doc1.get("expected_result", ""),
                        "user_story_id": doc1.get("user_story_id", ""),
                    },
                    "doc2_data": {
                        "title": doc2.get("test_case_title", ""),
                        "description": doc2.get("test_case_description", ""),
                        "test_steps": doc2.get("test_steps_plain_english", ""),
                        "expected_result": doc2.get("expected_result", ""),
                        "user_story_id": doc2.get("user_story_id", ""),
                    },
                }
                similarities.append(similarity_result)
        similarities.sort(key=lambda x: x["cosine_similarity"], reverse=True)
        similarities = similarities[:max_results]
        legacy_log.info(
            f"Completed simple comparison: {len(similarities)} pairs analyzed"
        )
        return {
            "success": True,
            "total_documents": len(documents),
            "total_comparisons": len(documents) * (len(documents) - 1) // 2,
            "similarities_shown": len(similarities),
            "similarities": similarities,
            "debug_info": (
                {
                    "index_name": index_name,
                    "analysis_timestamp": time.time(),
                    "method": "simple_cosine_similarity",
                    "embedding_field": "content_vector",
                }
                if debug_mode
                else None
            ),
        }
    except Exception as e:
        legacy_log.error(f"Error in simple embedding comparison: {str(e)}")
        return {
            "success": False,
            "error": f"Error in simple embedding comparison: {str(e)}",
        }


def fast_cosine_similarity(str1: str, str2: str) -> float:
    if not str1 or not str2:
        return 0.0
    words1 = str1.lower().split()
    words2 = str2.lower().split()
    if not words1 and (not words2):
        return 1.0
    elif not words1 or not words2:
        return 0.0
    freq1 = {}
    freq2 = {}
    for word in words1:
        freq1[word] = freq1.get(word, 0) + 1
    for word in words2:
        freq2[word] = freq2.get(word, 0) + 1
    all_words = set(freq1.keys()).union(set(freq2.keys()))
    if not all_words:
        return 0.0
    dot_product = 0.0
    mag1 = 0.0
    mag2 = 0.0
    for word in all_words:
        val1 = freq1.get(word, 0)
        val2 = freq2.get(word, 0)
        dot_product += val1 * val2
        mag1 += val1 * val1
        mag2 += val2 * val2
    if mag1 == 0 or mag2 == 0:
        return 0.0
    return dot_product / (mag1**0.5 * mag2**0.5)


def generate_field_embeddings(text: str) -> List[float]:
    try:
        from api.app_utils import generate_embedding

        return generate_embedding(text)
    except Exception as e:
        legacy_log.warning(f"Could not generate embedding for text: {e}")
        return []


def compare_field_embeddings(doc1: Dict, doc2: Dict, field_name: str) -> float:
    try:
        value1 = doc1.get(field_name, "")
        value2 = doc2.get(field_name, "")
        if not value1 or not value2:
            return 0.0
        embedding1 = doc1.get(f"{field_name}_vector", [])
        embedding2 = doc2.get(f"{field_name}_vector", [])
        if not embedding1:
            embedding1 = generate_field_embeddings(str(value1))
        if not embedding2:
            embedding2 = generate_field_embeddings(str(value2))
        if embedding1 and embedding2 and (len(embedding1) == len(embedding2)):
            return calculate_cosine_similarity(embedding1, embedding2)
        else:
            return fast_cosine_similarity(str(value1), str(value2))
    except Exception as e:
        legacy_log.warning(f"Error comparing embeddings for {field_name}: {e}")
        return 0.0


@legacy_router.post("/save-to-index")
def save_to_index(body: dict = Body(...)):
    try:
        unique_id = body.get("unique_id")
        context_content = body.get("context_content", "")
        storage_provider = body.get("storage_provider")
        test_cases_data = body.get("test_cases_data") or body.get("test_cases")
        metadata = body.get("metadata", {})
        index_name = body.get("index_name") or "test_jira"
        
        if not unique_id and (not test_cases_data):
            raise HTTPException(
                status_code=400,
                detail="unique_id or test_cases/test_cases_data is required",
            )
        
        from api.unified_vector_service import get_unified_vector_service
        
        unified_service = get_unified_vector_service()
        
        if storage_provider:
            detected_provider = storage_provider
        else:
            detected_provider = unified_service.detect_provider(index_name)
        
        legacy_log.info(f"Using provider '{detected_provider}' for index '{index_name}'")
        
        user_story_id = unique_id
        if not user_story_id and metadata:
            user_story_id = metadata.get("user_story_id") or metadata.get("story_key", "unknown")
        if not user_story_id:
            user_story_id = "unknown"
        
        json_saved = False
        if test_cases_data:
            if isinstance(test_cases_data, list) and len(test_cases_data) == 0:
                raise HTTPException(
                    status_code=400,
                    detail="No test cases provided to save. Please provide at least one test case.",
                )
            
            try:
                import os
                from api.app_utils import validate_and_save_json
                
                BASE_DIR = os.path.dirname(os.path.dirname(__file__))
                os.makedirs(
                    os.path.join(BASE_DIR, "jsonfiles", "user_stories_jsons"),
                    exist_ok=True,
                )
                os.makedirs(
                    os.path.join(BASE_DIR, "jsonfiles", "final_test_cases_jsons"),
                    exist_ok=True,
                )
                
                user_story_title = metadata.get("user_story_title", user_story_id)
                user_story_description = metadata.get("user_story_description", "")
                
                json_data = {
                    "user_stories": [
                        {
                            "user_story_id": user_story_id,
                            "title": user_story_title,
                            "description": user_story_description,
                            "test_cases": (
                                test_cases_data
                                if isinstance(test_cases_data, list)
                                else [test_cases_data]
                            ),
                        }
                    ]
                }
                
                user_story_path = os.path.join(
                    BASE_DIR,
                    "jsonfiles",
                    "user_stories_jsons",
                    f"{user_story_id}_user_story.json",
                )
                validate_and_save_json(json_data, output_file=user_story_path)
                
                test_case_path = os.path.join(
                    BASE_DIR,
                    "jsonfiles",
                    "final_test_cases_jsons",
                    f"{user_story_id}_final_testcases_output.json",
                )
                validate_and_save_json(json_data, output_file=test_case_path)
                
                legacy_log.info(f"Saved JSON files: {user_story_path} and {test_case_path}")
                json_saved = True
            except Exception as json_error:
                legacy_log.warning(f"Failed to save JSON files: {str(json_error)}")
            
            result = unified_service.save_to_index(
                test_cases_data=test_cases_data,
                index_name=index_name,
                context_content=context_content,
                metadata=metadata,
                user_story_id=user_story_id
            )
            
            if result.get("success"):
                return {
                    "message": "Saved successfully",
                    "provider": result.get("provider"),
                    "index_name": index_name,
                    "success": True,
                }
            if json_saved:
                return {
                    "message": "Saved to local files only (vector index temporarily unavailable due to rate limits)",
                    "provider": result.get("provider"),
                    "index_name": index_name,
                    "success": True,
                    "partial": True,
                }
            raise HTTPException(
                status_code=500,
                detail="Save to index failed",
            )
        else:
            if not unique_id:
                raise HTTPException(
                    status_code=400,
                    detail="unique_id is required when test_cases_data is not provided",
                )
            
            if detected_provider == "aws":
                from api.aws_vector_utils import create_vector_aws_bedrock
                success = create_vector_aws_bedrock(unique_id, context_content, None)
                if success:
                    return {
                        "message": f"Successfully saved to AWS index with unique_id: {unique_id}",
                        "provider": "aws",
                    }
                else:
                    raise HTTPException(status_code=500, detail="Failed to save to AWS index")
            else:
                from api.app_utils import create_vector_azure_ada
                create_vector_azure_ada(unique_id, context_content)
                return {
                    "message": f"Successfully saved to Azure index with unique_id: {unique_id}",
                    "provider": "azure",
                }
    except HTTPException:
        raise
    except Exception as e:
        legacy_log.error(f"Error saving to index: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to save to index: {str(e)}"
        )


@legacy_router.post("/search-vectors")
def search_vectors(request: dict):
    try:
        query = request.get("query", "")
        limit = request.get("limit", 1000)
        filter_by_story = request.get("filter_by_story", False)
        index_name = request.get("index_name", "test_jira")
        if not query:
            raise HTTPException(status_code=400, detail="query is required")
        user_story_id = query.strip()
        if filter_by_story and len(user_story_id) < 4:
            return {
                "results": [],
                "provider": "json+vector",
                "query": query,
                "user_story_title": "",
                "user_story_description": "",
                "user_story_acceptance_criteria": [],
                "json_file_exists": False,
            }
        all_test_cases = []
        user_story_title = ""
        user_story_description = ""
        user_story_acceptance_criteria = []
        BASE_DIR = os.path.dirname(os.path.dirname(__file__))
        json_file_path = os.path.join(
            BASE_DIR,
            "jsonfiles",
            "final_test_cases_jsons",
            f"{user_story_id}_final_testcases_output.json",
        )
        log = putlog("SearchVectors")
        log.info(
            f"Step 1: Checking local JSON file for {user_story_id}: {json_file_path}"
        )
        json_data_found = False
        json_file_exists = os.path.exists(json_file_path)
        if json_file_exists:
            try:
                with open(json_file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    if "user_stories" in data:
                        stories = data.get("user_stories", [])
                        for story in stories:
                            if story.get("user_story_id") == user_story_id:
                                if not user_story_title:
                                    user_story_title = story.get(
                                        "title", story.get("user_story_title", "")
                                    )
                                if not user_story_description:
                                    user_story_description = story.get(
                                        "description",
                                        story.get("user_story_description", ""),
                                    )
                                if not user_story_acceptance_criteria:
                                    acceptance_criteria = story.get(
                                        "acceptance_criteria", []
                                    )
                                    if isinstance(acceptance_criteria, list):
                                        user_story_acceptance_criteria = (
                                            acceptance_criteria
                                        )
                                    elif isinstance(acceptance_criteria, str):
                                        user_story_acceptance_criteria = (
                                            [acceptance_criteria]
                                            if acceptance_criteria.strip()
                                            else []
                                        )
                                test_cases = story.get("test_cases", [])
                                if isinstance(test_cases, list):
                                    for tc in test_cases:
                                        if isinstance(tc, dict):
                                            tc_copy = dict(tc)
                                            tc_copy["user_story_id"] = user_story_id
                                            all_test_cases.append(tc_copy)
                    if "test_case" in data:
                        test_case_data = data.get("test_case", {})
                        if isinstance(test_case_data, dict):
                            if "user_stories" in test_case_data:
                                for story in test_case_data.get("user_stories", []):
                                    if story.get("user_story_id") == user_story_id:
                                        test_cases = story.get("test_cases", [])
                                        if isinstance(test_cases, list):
                                            for tc in test_cases:
                                                if isinstance(tc, dict):
                                                    tc_copy = dict(tc)
                                                    tc_copy["user_story_id"] = user_story_id
                                                    all_test_cases.append(tc_copy)
                json_data_found = True
                log.info(f"Found data in JSON file: {json_file_path}")
            except Exception as e:
                log.warning(f"Error reading JSON file {json_file_path}: {e}")
        if not json_file_exists or not json_data_found or (not all_test_cases):
            if not json_file_exists:
                log.info(
                    f"Step 2: JSON file not found, checking vector database for user_story_id: {user_story_id}"
                )
            elif not json_data_found:
                log.info(
                    f"Step 2: JSON file exists but data not found, checking vector database for user_story_id: {user_story_id}"
                )
            else:
                log.info(
                    f"Step 2: JSON found but missing test cases, checking vector database for user_story_id: {user_story_id}"
                )
            from azure.core.credentials import AzureKeyCredential
            from azure.search.documents import SearchClient

            from api.app_utils import _get_azure_search_config
            asc = _get_azure_search_config()
            search_service = asc["service_name"]
            api_key = asc["admin_key"]
            if not search_service or not api_key:
                if all_test_cases:
                    return {
                        "results": all_test_cases,
                        "provider": "json",
                        "query": query,
                    }
                raise HTTPException(
                    status_code=500, detail="Azure Search configuration not found"
                )
            endpoint = f"https://{search_service}.search.windows.net"
            credential = AzureKeyCredential(api_key)
            search_client = SearchClient(
                endpoint=endpoint, index_name=index_name, credential=credential
            )
            filter_query = f"user_story_id eq '{user_story_id}'"
            log.info(f"Searching with filter: {filter_query}")
            try:
                search_results = search_client.search(
                    search_text=user_story_id,
                    filter=filter_query,
                    select=["*"],
                    top=limit,
                )
                search_results_list = list(search_results)
                log.info(
                    f"Found {len(search_results_list)} documents in vector database"
                )
                if not search_results_list:
                    search_results = search_client.search(
                        search_text="*", filter=filter_query, select=["*"], top=limit
                    )
                    search_results_list = list(search_results)
                    log.info(f"Retry search found {len(search_results_list)} documents")
                for doc in search_results_list:
                    doc_dict = dict(doc)
                    doc_user_story_id = doc_dict.get("user_story_id", "")
                    if doc_user_story_id == user_story_id:
                        if not user_story_title:
                            user_story_title = doc_dict.get(
                                "user_story_title", doc_dict.get("title", "")
                            )
                        if not user_story_description:
                            user_story_description = doc_dict.get(
                                "user_story_description",
                                doc_dict.get("description", ""),
                            )
                        if not user_story_acceptance_criteria:
                            acceptance_criteria = doc_dict.get(
                                "acceptance_criteria", []
                            )
                            if isinstance(acceptance_criteria, list):
                                user_story_acceptance_criteria = acceptance_criteria
                            elif isinstance(acceptance_criteria, str):
                                user_story_acceptance_criteria = (
                                    [acceptance_criteria]
                                    if acceptance_criteria.strip()
                                    else []
                                )
                            elif acceptance_criteria:
                                user_story_acceptance_criteria = [
                                    str(acceptance_criteria)
                                ]
                        test_case_title = (
                            doc_dict.get("test_case_title")
                            or doc_dict.get("title")
                            or ""
                        )
                        test_case_desc = (
                            doc_dict.get("test_case_description")
                            or doc_dict.get("description")
                            or ""
                        )
                        if test_case_title or test_case_desc:
                            test_case = {
                                "test_case_title": test_case_title,
                                "test_case_description": test_case_desc,
                                "expected_result": doc_dict.get("expected_result", ""),
                                "test_steps": doc_dict.get(
                                    "test_steps",
                                    doc_dict.get("test_steps_plain_english", {}),
                                ),
                                "user_story_id": user_story_id,
                            }
                            all_test_cases.append(test_case)
            except Exception as e:
                log.warning(f"Vector database search failed: {e}")
            if not all_test_cases and not filter_by_story:
                log.info(
                    f"Step 3: Checking vector database for test_case_id: {user_story_id}"
                )
                try:
                    filter_query = (
                        f"test_case_id eq '{user_story_id}' or id eq '{user_story_id}'"
                    )
                    search_results = search_client.search(
                        search_text=user_story_id,
                        filter=filter_query,
                        select=["*"],
                        top=limit,
                    )
                    search_results_list = list(search_results)
                    log.info(
                        f"Found {len(search_results_list)} documents by test_case_id"
                    )
                    for doc in search_results_list:
                        doc_dict = dict(doc)
                        test_case_title = (
                            doc_dict.get("test_case_title")
                            or doc_dict.get("title")
                            or ""
                        )
                        test_case_desc = (
                            doc_dict.get("test_case_description")
                            or doc_dict.get("description")
                            or ""
                        )
                        if test_case_title or test_case_desc:
                            test_case = {
                                "test_case_title": test_case_title,
                                "test_case_description": test_case_desc,
                                "expected_result": doc_dict.get("expected_result", ""),
                                "test_steps": doc_dict.get(
                                    "test_steps",
                                    doc_dict.get("test_steps_plain_english", {}),
                                ),
                            }
                            all_test_cases.append(test_case)
                except Exception as e:
                    log.warning(f"Test case ID search failed: {e}")
        if filter_by_story:
            all_test_cases = [
                tc for tc in all_test_cases
                if (tc.get("user_story_id") or "").strip() == user_story_id.strip()
            ]
        return {
            "results": all_test_cases[:limit],
            "provider": "json+vector",
            "query": query,
            "user_story_title": user_story_title,
            "user_story_description": user_story_description,
            "user_story_acceptance_criteria": user_story_acceptance_criteria,
            "json_file_exists": json_file_exists,
        }
    except Exception as e:
        legacy_log.error(f"Error searching vectors: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to search vectors: {str(e)}"
        )


@legacy_router.get("/test-aws-connection")
def test_aws_connection():
    try:
        import json
        import os

        from connectors.aws_bedrock_embedding import test_aws_bedrock_embedding
        from connectors.aws_opensearch_vector import test_aws_opensearch_vector
        from postgresDB.fetch_config import get_app_config_safe

        config = get_app_config_safe()
        if not config:
            return {"success": False, "message": "Configuration not found"}
        aws_config = config.get("AWS", {})
        bedrock_config = config.get("AWSBedrock", {})
        opensearch_config = config.get("AWSOpenSearch", {})
        region_name = aws_config.get("Region", "ap-south-1")
        model_id = bedrock_config.get("ModelId", "amazon.titan-embed-text-v2:0")
        opensearch_endpoint = opensearch_config.get("Endpoint")
        results = {
            "aws_credentials": True,
            "bedrock_connection": False,
            "opensearch_connection": False,
            "local_storage": False,
        }
        try:
            bedrock_success = test_aws_bedrock_embedding(region_name, model_id)
            results["bedrock_connection"] = bedrock_success
        except Exception as e:
            legacy_log.error(f"Bedrock connection test failed: {e}")
        if opensearch_endpoint:
            try:
                opensearch_success = test_aws_opensearch_vector(
                    opensearch_endpoint, region_name, "test-cases-vector1"
                )
                results["opensearch_connection"] = opensearch_success
            except Exception as e:
                legacy_log.error(f"OpenSearch connection test failed: {e}")
        try:
            storage_dir = "backend/vector_storage"
            index_file = os.path.join(storage_dir, "vector_index.json")
            results["local_storage"] = os.path.exists(index_file)
        except Exception as e:
            legacy_log.error(f"Local storage test failed: {e}")
        overall_success = results["bedrock_connection"] or results["local_storage"]
        return {
            "success": overall_success,
            "message": "AWS connection test completed",
            "results": results,
        }
    except Exception as e:
        legacy_log.error(f"Error testing AWS connection: {str(e)}")
        return {"success": False, "message": f"AWS connection test failed: {str(e)}"}


@legacy_router.get("/test-azure-connection")
def test_azure_connection():
    try:
        import json
        import os

        from azure.core.credentials import AzureKeyCredential
        from azure.search.documents.indexes import SearchIndexClient

        from api.app_utils import _get_azure_search_config, _get_azure_credentials
        asc = _get_azure_search_config()
        endpoint = asc["endpoint"] or f"https://{asc['service_name']}.search.windows.net"
        key = asc["admin_key"]
        results = {"azure_search": False, "openai": False}
        try:
            if key and endpoint:
                credential = AzureKeyCredential(key)
                client = SearchIndexClient(endpoint=endpoint, credential=credential)
                indexes = list(client.list_indexes())
                results["azure_search"] = True
        except Exception as e:
            legacy_log.error(f"Azure Search connection test failed: {e}")
        try:
            api_key, api_base, api_version = _get_azure_credentials()
            if api_key and api_base:
                from openai import AzureOpenAI
                client = AzureOpenAI(
                    api_key=api_key,
                    api_version=api_version,
                    azure_endpoint=api_base,
                )
                client.chat.completions.create(
                    model=os.getenv("AZURE_OPENAI_ENGINE", "gpt-4-32k"),
                    messages=[{"role": "user", "content": "Hi"}],
                    max_tokens=5,
                )
                results["openai"] = True
        except Exception as e:
            legacy_log.error(f"OpenAI connection test failed: {e}")
        overall_success = results["azure_search"] and results["openai"]
        return {
            "success": overall_success,
            "message": "Azure connection test completed",
            "results": results,
        }
    except Exception as e:
        legacy_log.error(f"Error testing Azure connection: {str(e)}")
        return {"success": False, "message": f"Azure connection test failed: {str(e)}"}


@legacy_router.get("/system-settings")
def get_system_settings():
    try:
        import json
        import os

        from postgresDB.fetch_config import get_app_config_safe
        config = get_app_config_safe()
        if not config:
            return {
                "storage_provider": "azure",
                "default_model": {"type": "openai", "model": "gpt-4-32k"},
            }
        settings = {
            "storage_provider": config.get("storage_provider", "azure"),
            "default_model": {
                "type": config.get("default_model_type", "openai"),
                "model": config.get("default_model", "gpt-4-32k"),
            },
            "aws_config": config.get("aws_config", {}),
            "azure_config": config.get("azure_config", {}),
        }
        return settings
    except Exception as e:
        legacy_log.error(f"Error getting system settings: {str(e)}")
        return {
            "storage_provider": "azure",
            "default_model": {"type": "openai", "model": "gpt-4-32k"},
        }


@legacy_router.post("/system-settings")
def save_system_settings(request: dict):
    try:
        from postgresDB.fetch_config import get_app_config_safe
        from postgresDB.write_config import upsert_app_config

        config = get_app_config_safe()
        if not config:
            config = {
                "Openai": {"API_Key": "", "API_Base": "", "API_Version": ""},
                "AzureCognitiveSearch": {
                    "SearchServiceName": "",
                    "SearchServiceEndpoint": "",
                    "SearchAdminKey": "",
                    "IndexName": "",
                },
                "AWS": {
                    "Region": "ap-south-1",
                    "BedrockModel": "amazon.titan-embed-text-v2:0",
                    "OpenSearchEndpoint": "",
                    "OpenSearchIndex": "test-cases-vector1",
                },
            }
        for key, value in request.items():
            config[key] = value
        upsert_app_config(config)
        return {"message": "Settings saved successfully"}
    except Exception as e:
        legacy_log.error(f"Error saving system settings: {str(e)}")
        raise HTTPException(
            status_code=500, detail=f"Failed to save settings: {str(e)}"
        )


@router.post("/preview-import-file")
async def preview_import_file(file: UploadFile = File(...)):
    try:
        log = putlog("ImportTestCases")
        filename = file.filename.lower()
        content = await file.read()
        
        headers = []
        preview_rows = []
        total_rows = 0
        
        if filename.endswith('.json'):
            data = json.loads(content.decode('utf-8'))
            if isinstance(data, list):
                if len(data) > 0:
                    headers = list(data[0].keys())
                    preview_rows = data[:10]
                    total_rows = len(data)
            elif isinstance(data, dict):
                if 'test_cases' in data:
                    test_cases = data['test_cases']
                    if len(test_cases) > 0:
                        headers = list(test_cases[0].keys())
                        preview_rows = test_cases[:10]
                        total_rows = len(test_cases)
                elif 'user_stories' in data:
                    all_test_cases = []
                    for story in data['user_stories']:
                        all_test_cases.extend(story.get('test_cases', []))
                    if len(all_test_cases) > 0:
                        headers = list(all_test_cases[0].keys())
                        preview_rows = all_test_cases[:10]
                        total_rows = len(all_test_cases)
                else:
                    headers = list(data.keys())
                    preview_rows = [data]
                    total_rows = 1
        
        elif filename.endswith('.csv'):
            df = pd.read_csv(io.BytesIO(content))
            headers = df.columns.tolist()
            preview_rows = df.head(10).to_dict('records')
            total_rows = len(df)
        
        elif filename.endswith(('.xlsx', '.xls')):
            df = pd.read_excel(io.BytesIO(content))
            headers = df.columns.tolist()
            preview_rows = df.head(10).to_dict('records')
            total_rows = len(df)
        
        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file format. Please upload JSON, CSV, or Excel file."
            )
        
        log.info(f"Preview generated for {filename}: {total_rows} rows, {len(headers)} columns")
        
        return {
            "success": True,
            "filename": file.filename,
            "headers": headers,
            "preview_rows": preview_rows,
            "total_rows": total_rows
        }
    
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON format: {str(e)}")
    except Exception as e:
        log = putlog("ImportTestCases")
        log.error(f"Error previewing import file: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to preview file: {str(e)}")


@router.post("/import-test-cases")
async def import_test_cases(
    file: UploadFile = File(...),
    field_mapping: str = Form("{}")
):
    try:
        log = putlog("ImportTestCases")
        filename = file.filename.lower()
        content = await file.read()
        mapping = json.loads(field_mapping)
        
        rows = []
        
        if filename.endswith('.json'):
            data = json.loads(content.decode('utf-8'))
            if isinstance(data, list):
                rows = data
            elif isinstance(data, dict):
                if 'test_cases' in data:
                    rows = data['test_cases']
                elif 'user_stories' in data:
                    for story in data['user_stories']:
                        rows.extend(story.get('test_cases', []))
                else:
                    rows = [data]
        
        elif filename.endswith('.csv'):
            df = pd.read_csv(io.BytesIO(content))
            rows = df.to_dict('records')
        
        elif filename.endswith(('.xlsx', '.xls')):
            df = pd.read_excel(io.BytesIO(content))
            rows = df.to_dict('records')
        
        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file format."
            )
        
        imported_test_cases = []
        for row in rows:
            test_case = {}
            for source_field, target_field in mapping.items():
                if target_field != 'ignore' and source_field in row:
                    value = row[source_field]
                    if pd.isna(value):
                        value = ""
                    test_case[target_field] = str(value) if value else ""
            
            if 'title' not in test_case:
                test_case['title'] = test_case.get('test_case_title', 'Untitled')
            if 'description' not in test_case:
                test_case['description'] = test_case.get('test_case_description', '')
            
            imported_test_cases.append(test_case)
        
        log.info(f"Imported {len(imported_test_cases)} test cases from {file.filename}")
        
        return {
            "success": True,
            "imported_count": len(imported_test_cases),
            "test_cases": imported_test_cases
        }
    
    except json.JSONDecodeError as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON in field mapping: {str(e)}")
    except Exception as e:
        log = putlog("ImportTestCases")
        log.error(f"Error importing test cases: {str(e)}")
        raise HTTPException(status_code=500, detail=f"Failed to import test cases: {str(e)}")


@router.post("/download-docx")
async def download_docx(request: dict):
    try:
        import re
        from io import BytesIO

        from docx import Document
        from docx.shared import RGBColor
        from fastapi.responses import StreamingResponse

        test_case_data = request.get("test_case_json", {})
        if not test_case_data:
            test_case_data = request
        if isinstance(test_case_data, str):
            test_case_data = json.loads(test_case_data)
        doc = Document()
        user_stories = []
        if isinstance(test_case_data, dict):
            if "user_stories" in test_case_data:
                user_stories = test_case_data["user_stories"]
            elif "test_cases" in test_case_data:
                user_stories = [{"test_cases": test_case_data["test_cases"]}]
        elif isinstance(test_case_data, list):
            if len(test_case_data) > 0 and "test_cases" in test_case_data[0]:
                user_stories = test_case_data
            else:
                user_stories = [{"test_cases": test_case_data}]
        for story in user_stories:
            test_cases = story.get("test_cases", [])
            for tc in test_cases:
                title = tc.get("test_case_title", "Untitled Test Case")
                formatted_title = title.replace(" ", "_")
                title_para = doc.add_paragraph()
                title_run = title_para.add_run(f"Test Case_{formatted_title}:")
                title_run.italic = True
                title_run.font.color.rgb = RGBColor(0, 112, 192)
                steps = tc.get("test_steps", [])
                if isinstance(steps, dict):
                    steps = steps.get("plain_english", [])
                elif isinstance(steps, str):
                    steps = [steps]
                global_expected_result = tc.get("expected_result", "")
                if steps:
                    total_steps = len(steps)
                    for i, step in enumerate(steps, 1):
                        clean_step = re.sub("^\\d+\\.?\\s*", "", str(step).strip())
                        step_para = doc.add_paragraph()
                        step_run = step_para.add_run(f"{i}. {clean_step}:")
                        step_run.bold = True
                        expected_para = doc.add_paragraph()
                        if i < total_steps:
                            step_lower = clean_step.lower()
                            step_expected = f"The system should properly handle the {i}. {step_lower} action."
                            expected_para.add_run(f"Expected Result: {step_expected}")
                        elif global_expected_result:
                            expected_para.add_run(
                                f"Expected Result: {global_expected_result}"
                            )
                        else:
                            step_lower = clean_step.lower()
                            step_expected = f"The {step_lower}."
                            expected_para.add_run(f"Expected Result: {step_expected}")
                        doc.add_paragraph("")
                separator_para = doc.add_paragraph()
                separator_para.add_run("-" * 80)
                doc.add_paragraph("")
        buffer = BytesIO()
        doc.save(buffer)
        buffer.seek(0)
        headers = {"Content-Disposition": 'attachment; filename="test_cases.docx"'}
        return StreamingResponse(
            buffer,
            media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            headers=headers,
        )
    except Exception as e:
        putlog("ReactRoutes").error(f"Error generating DOCX: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Failed to generate Word document: {str(e)}"
        )


@react_compat_router.post("/login")
async def react_compat_login(request: ReactLoginRequest, response: Response):
    return await react_login(request, response)


@react_compat_router.post("/logout")
async def react_compat_logout(request: Request, response: Response):
    return await react_logout(request, response)


@react_compat_router.get("/check-auth")
async def react_compat_check_auth(request: Request):
    return await react_check_auth(request)


@react_compat_router.post("/generate/paste")
async def react_compat_generate_paste(request: ReactGenerateFromPasteRequest, raw_request: Request):
    return await react_generate_from_paste(request, raw_request)


@react_compat_router.post("/generate/jira")
async def react_compat_generate_jira(request: ReactGenerateFromJiraRequest, raw_request: Request):
    return await react_generate_from_jira(request, raw_request)


@react_compat_router.post("/generate/upload")
async def react_compat_generate_upload(
    raw_request: Request,
    file: UploadFile = File(...),
    context: str = Form(""),
    context_file: Optional[UploadFile] = File(None),
    preset: str = Form("basic"),
    testCasesCount: str = Form("5"),
    test_types: str = Form(""),
    sub_types: str = Form(""),
    domain: str = Form(""),
):
    return await react_generate_from_upload(
        raw_request, file, context, context_file, preset, testCasesCount, test_types, sub_types, domain
    )


@react_compat_router.post("/amplify-tests")
async def react_compat_amplify_tests(
    request: ReactAmplifyTestsRequest,
    raw_request: Request,
    index_name: str = Query("test_jira", description="Azure index name"),
):
    return await react_amplify_tests(request, raw_request, index_name)


@react_compat_router.get("/coverage-analysis")
async def react_compat_coverage_analysis(
    user_story_id: str,
    index_name: str = Query("test_jira", description="Azure index name"),
):
    return await react_coverage_analysis(user_story_id, index_name)


@react_compat_router.get("/duplication-analysis")
async def react_compat_duplication_analysis_get(
    index_name: str = Query("test_jira", description="Azure index name"),
    similarity_threshold: float = Query(0.1, description="Similarity threshold (0-1)"),
    max_results: int = Query(50, description="Maximum number of results"),
    debug_mode: bool = Query(False, description="Enable debug mode"),
):
    return await react_duplication_analysis_get(index_name, similarity_threshold, max_results, debug_mode)


@react_compat_router.post("/duplication-analysis")
async def react_compat_duplication_analysis_post(request: dict):
    return await react_duplication_analysis_post(request)


@react_compat_router.post("/export")
async def react_compat_export(request: ReactExportTestCasesRequest):
    return await react_export_test_cases(request)


# class KGRequest(BaseModel):
#     query: str

 