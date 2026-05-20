"""
Conversational chat API with SSE streaming.
Manages conversations, messages, and RAG-powered responses.
"""
import json
import uuid
from typing import List, Optional

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.database import get_db
from app.models import Conversation, ConversationStatus, Message, MessageRole
from app.pipelines.rag_pipeline import RAGPipeline
from app.schemas import (
    ChatRequest,
    ConversationSummary,
    CreateConversationRequest,
    MessageResponse,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/chat", tags=["Chat"])


@router.post(
    "/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new conversation",
)
async def create_conversation(
    request: CreateConversationRequest,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """Create a new chat conversation, optionally scoped to specific documents."""
    conv = Conversation(
        user_id=user.id,
        title=request.title,
        language=request.language,
        document_ids=[str(did) for did in request.document_ids] if request.document_ids else None,
    )
    db.add(conv)
    await db.flush()
    await db.refresh(conv)

    return ConversationSummary.model_validate(conv)


@router.get(
    "/conversations",
    response_model=List[ConversationSummary],
    summary="List user conversations",
)
async def list_conversations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """List all conversations for the authenticated user."""
    result = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == user.id)
        .where(Conversation.status == ConversationStatus.ACTIVE)
        .order_by(Conversation.updated_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    convs = result.scalars().all()
    return [ConversationSummary.model_validate(c) for c in convs]


@router.get(
    "/conversations/{conversation_id}/messages",
    response_model=List[MessageResponse],
    summary="Get conversation message history",
)
async def get_messages(
    conversation_id: uuid.UUID,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """Return all messages in a conversation."""
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    )
    messages = result.scalars().all()
    return [MessageResponse.model_validate(m) for m in messages]


@router.delete(
    "/conversations/{conversation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Archive/delete a conversation",
)
async def delete_conversation(
    conversation_id: uuid.UUID,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    conv = await db.get(Conversation, conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    conv.status = ConversationStatus.ARCHIVED
    await db.flush()


@router.post(
    "/stream",
    summary="Stream a chat response (SSE)",
    response_class=StreamingResponse,
)
async def stream_chat(
    request: ChatRequest,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Send a message and receive a streaming SSE response.
    
    Response is Server-Sent Events with the following event types:
    - `token`: Individual text token
    - `citations`: Retrieved source documents
    - `done`: Completion with token usage
    - `error`: Error details
    
    Frontend should consume with EventSource or fetch + ReadableStream.
    """
    # Validate conversation ownership
    conv = await db.get(Conversation, request.conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")
    if conv.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Determine document scope
    doc_ids = (
        [str(d) for d in request.document_ids]
        if request.document_ids
        else conv.document_ids
    )

    # Detect language
    language = request.language or conv.language

    # Load conversation history for context
    history_result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at.desc())
        .limit(8)  # Last 8 messages, reversed below for API order
    )
    history_messages = list(reversed(history_result.scalars().all()))

    # Format for OpenAI Chat Completions API
    chat_history = [
        {"role": msg.role.value, "content": msg.content}
        for msg in history_messages
        if msg.role in (MessageRole.USER, MessageRole.ASSISTANT)
    ]

    # Save user message immediately
    user_msg = Message(
        conversation_id=conv.id,
        role=MessageRole.USER,
        content=request.message,
        language=language,
    )
    db.add(user_msg)
    await db.flush()
    await db.commit()

    # Prepare SSE generator
    rag = RAGPipeline()
    collected_content = []
    collected_citations = []
    final_usage: dict = {}

    async def event_stream():
        nonlocal collected_citations, final_usage

        try:
            async for chunk in rag.stream_response(
                query=request.message,
                conversation_history=chat_history,
                language=language,
                document_ids=doc_ids,
                owner_id=str(user.id),
            ):
                event_type = chunk["type"]

                if event_type == "token":
                    collected_content.append(chunk["content"])
                    yield f"data: {json.dumps({'type': 'token', 'content': chunk['content']})}\n\n"

                elif event_type == "citations":
                    collected_citations = chunk["citations"]
                    yield f"data: {json.dumps({'type': 'citations', 'citations': collected_citations}, default=str)}\n\n"

                elif event_type == "done":
                    final_usage = chunk.get("usage", {})
                    yield f"data: {json.dumps({'type': 'done', 'usage': final_usage})}\n\n"

                elif event_type == "error":
                    yield f"data: {json.dumps({'type': 'error', 'message': chunk['message']})}\n\n"

            # Persist assistant message after streaming completes
            full_response = "".join(collected_content)
            if full_response:
                async with db.begin_nested():
                    assistant_msg = Message(
                        conversation_id=conv.id,
                        role=MessageRole.ASSISTANT,
                        content=full_response,
                        language=language,
                        citations=collected_citations,
                        input_tokens=final_usage.get("input_tokens"),
                        output_tokens=final_usage.get("output_tokens"),
                    )
                    db.add(assistant_msg)

                    # Update conversation token totals
                    conv.total_input_tokens += final_usage.get("input_tokens", 0)
                    conv.total_output_tokens += final_usage.get("output_tokens", 0)

                    # Auto-generate title from first message if not set
                    if not conv.title:
                        conv.title = request.message[:80]

                await db.commit()

        except Exception as e:
            logger.error("Stream error", error=str(e))
            yield f"data: {json.dumps({'type': 'error', 'message': 'Stream interrupted'})}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable Nginx buffering
        },
    )
