"""
Query API endpoint.

  POST /query — run the full RAG pipeline and return a cited answer
                with diagram highlight coordinates.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.db.supabase import get_supabase
from app.models import QueryRequest, QueryResponse
from app.rag import orchestrator

router = APIRouter()


@router.post("", response_model=QueryResponse)
async def query(body: QueryRequest) -> QueryResponse:
    """
    Process a technician's query through the hybrid RAG pipeline.

    Returns:
    - Cited answer text
    - List of verified citations (source file + page)
    - Highlight coordinates for the P&ID diagram viewer
    - Flagged claims (citations that failed verification)
    - Confidence score
    """
    response = await orchestrator.process_query(
        workspace_id=str(body.workspace_id),
        query=body.query,
        session_id=str(body.session_id) if body.session_id else None,
    )

    # Optionally persist to chat history if session_id provided
    if body.session_id:
        await _save_to_chat_history(body, response)

    return response


async def _save_to_chat_history(
    request: QueryRequest,
    response: QueryResponse,
) -> None:
    """Persist the query and response to chat_messages + citations tables."""
    try:
        sb = get_supabase()

        # Save user message
        user_msg_id = str(uuid.uuid4())
        sb.table("chat_messages").insert({
            "id": user_msg_id,
            "session_id": str(request.session_id),
            "role": "user",
            "message": request.query,
        }).execute()

        # Save assistant message
        assistant_msg_id = str(uuid.uuid4())
        sb.table("chat_messages").insert({
            "id": assistant_msg_id,
            "session_id": str(request.session_id),
            "role": "assistant",
            "message": response.answer,
            "confidence_score": response.confidence,
        }).execute()

        # Save citations linked to the assistant message
        for citation in response.citations:
            # Look up document_id from source_file if not directly available
            doc_result = (
                sb.table("documents")
                .select("id")
                .eq("workspace_id", str(request.workspace_id))
                .eq("file_name", citation.source_file)
                .limit(1)
                .execute()
            )
            doc_id = doc_result.data[0]["id"] if doc_result.data else None
            if doc_id:
                sb.table("citations").insert({
                    "id": str(uuid.uuid4()),
                    "message_id": assistant_msg_id,
                    "document_id": doc_id,
                    "page_number": citation.page_number,
                }).execute()

    except Exception:
        # Chat history save failures should not break the response
        pass
