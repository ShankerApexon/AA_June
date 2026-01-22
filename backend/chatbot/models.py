from typing import Any, Dict, List, Optional

from pydantic import BaseModel


class ChatRequest(BaseModel):
    query: str
    context_filter: Optional[Dict[str, Any]] = None


class ChatResponse(BaseModel):
    answer: str
    sources: List[str]
    ui_navigation: Optional[List[str]] = None
    related_files: Optional[List[str]] = None


class IngestionStatus(BaseModel):
    status: str
    files_processed: int
    vectors_created: int
