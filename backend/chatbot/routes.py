import os

from fastapi import APIRouter, BackgroundTasks

from .embeddings import embedder
from .models import ChatRequest, ChatResponse, IngestionStatus
from .service import chatbot_service

router = APIRouter(prefix="/api/chatbot", tags=["Chatbot"])


@router.post("/ask", response_model=ChatResponse)
async def ask_chatbot(request: ChatRequest):
    return chatbot_service.process_query(request)


@router.post("/scan", response_model=IngestionStatus)
async def trigger_scan(background_tasks: BackgroundTasks):
    root_dir = os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )
    background_tasks.add_task(embedder.scan_codebase, root_dir)
    return IngestionStatus(
        status="Scan started in background", files_processed=0, vectors_created=0
    )
