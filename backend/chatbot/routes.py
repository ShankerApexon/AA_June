import os
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, BackgroundTasks
from pydantic import BaseModel

from .embeddings import embedder
from .models import ChatRequest, ChatResponse, IngestionStatus
from .service import chatbot_service

router = APIRouter(prefix="/api/chatbot", tags=["Chatbot"])


class QueryRequest(BaseModel):
    query: str
    conversation_history: Optional[List[Dict[str, Any]]] = None
    context_filter: Optional[Dict[str, Any]] = None


@router.post("/ask", response_model=ChatResponse)
async def ask_chatbot(request: ChatRequest):
    return chatbot_service.process_query(request)


@router.post("/query", response_model=ChatResponse)
async def query_chatbot(request: QueryRequest):
    chat_request = ChatRequest(
        query=request.query,
        context_filter=request.context_filter
    )
    return chatbot_service.process_query(chat_request)


@router.post("/scan", response_model=IngestionStatus)
async def trigger_scan(background_tasks: BackgroundTasks):
    root_dir = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )
    background_tasks.add_task(embedder.scan_codebase, root_dir)
    return IngestionStatus(
        status="Scan started in background", files_processed=0, vectors_created=0
    )


@router.get("/status")
async def get_chatbot_status():
    return {
        "status": "active",
        "vectors_count": len(embedder.vectors),
        "initialized": embedder.client is not None
    }
