from typing import Dict, List, Optional

from pydantic import BaseModel


class TextRequest(BaseModel):
    input_text: str
    context_content: str
    domain: Optional[str] = None
    sub_domain: Optional[str] = None
    test_config: Optional[Dict] = None
    model_type: Optional[str] = "openai"
    model_params: Optional[Dict] = None


class StoryInput(BaseModel):
    formatted_user_story: dict
    uploaded_context: str
    domain: Optional[str] = None
    sub_domain: Optional[str] = None
    test_config: Optional[Dict] = None


class OptimizationRequest(BaseModel):
    user_story_id: str
    title: str
    description: str
    acceptance_criteria: str
    context: str


class TestCaseUpdateRequest(BaseModel):
    user_story_id: str
    missing_testcase: List[Dict]
    additional_testcase: List[Dict]
    uploaded_context: Optional[str] = ""


class UploadResponse(BaseModel):
    user_story: str
    test_case: str
    user_story_json: dict
    test_case_json: dict
    unique_id: str
    user_story_df_rows: List[Dict]
    test_case_df_rows: List[Dict]
    test_case_doc: dict


class DeduplicationRequest(BaseModel):
    index_name: str
    threshold: float


class DeduplicationResponse(BaseModel):
    result_table: list
    message: str


class ContextRequest(BaseModel):
    context_content: Optional[str] = ""
