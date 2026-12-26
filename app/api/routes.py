"""HTTP API：对话（SSE 流式）、知识库管理、健康检查。"""
import asyncio
import json
import logging
from typing import AsyncIterator

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app import config
from app.agent.tools import TOOL_DEFINITIONS, TOOL_NAMES
from app.services import chat_service
from app.services.kb_service import kb_service

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api")

MAX_UPLOAD_BYTES = 20 * 1024 * 1024


class ChatRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=4000)
    web_search: bool = False


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
async def chat(request: ChatRequest) -> StreamingResponse:
    async def generate() -> AsyncIterator[str]:
        async for item in chat_service.stream_chat(
            request.session_id, request.message, request.web_search
        ):
            yield _sse(item["event"], item["data"])

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/health")
async def health() -> dict:
    stats = await asyncio.to_thread(kb_service.stats)
    return {
        "status": "ok",
        "model": config.settings.ark_model,
        "ark_key_configured": bool(config.settings.ark_api_key),
        "embed_model": config.settings.embed_model,
        "documents": stats["documents"],
        "chunks": stats["chunks"],
        "faiss": stats["faiss"],
        "top_k": config.settings.top_k,
        "tools": [tool["name"] for tool in TOOL_DEFINITIONS],
    }


@router.get("/tools")
async def list_tools() -> dict:
    return {
        "tools": [
            {
                "name": tool["name"],
                "label": TOOL_NAMES.get(tool["name"], tool["name"]),
                "description": tool["description"],
            }
            for tool in TOOL_DEFINITIONS
        ]
    }


@router.get("/documents")
async def list_documents() -> dict:
    documents = await asyncio.to_thread(kb_service.list_documents)
    stats = await asyncio.to_thread(kb_service.stats)
    return {"documents": documents, "stats": stats}


@router.post("/documents/upload")
async def upload_document(file: UploadFile = File(...)) -> dict:
    data = await file.read()
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="文件超过 20MB 限制")
    try:
        return await asyncio.to_thread(
            kb_service.add_upload, file.filename or "upload.txt", data
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.delete("/documents/{doc_id}")
async def delete_document(doc_id: str) -> dict:
    try:
        stats = await asyncio.to_thread(kb_service.delete_document, doc_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="文档不存在") from exc
    return {"deleted": doc_id, "stats": stats}


@router.post("/documents/rebuild")
async def rebuild_documents() -> dict:
    stats = await asyncio.to_thread(kb_service.rebuild_all)
    return {"stats": stats}


@router.post("/sessions/{session_id}/reset")
async def reset_session(session_id: str) -> dict:
    chat_service.sessions.reset(session_id)
    return {"session_id": session_id, "reset": True}
