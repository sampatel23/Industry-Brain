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
    - Session ID (auto-created if not provided)
    """
    # Auto-create a chat session if none provided
    session_id = str(body.session_id) if body.session_id else None
    if not session_id:
        session_id = await _create_chat_session(
            str(body.workspace_id), body.query
        )

    response = await orchestrator.process_query(
        workspace_id=str(body.workspace_id),
        query=body.query,
        session_id=session_id,
    )

    # Inject session_id into response
    response.session_id = session_id

    # Always persist to chat history
    await _save_to_chat_history(body, response, session_id)

    return response


async def _create_chat_session(workspace_id: str, first_query: str) -> str:
    """Create a new chat session and set its title from the first query."""
    try:
        sb = get_supabase()
        session_id = str(uuid.uuid4())
        # Truncate query to make a clean title
        title = first_query[:80] + ("..." if len(first_query) > 80 else "")
        sb.table("chat_sessions").insert({
            "id": session_id,
            "workspace_id": workspace_id,
            "title": title,
        }).execute()
        return session_id
    except Exception:
        # If session creation fails, return a UUID anyway so the query doesn't break
        return str(uuid.uuid4())


async def _save_to_chat_history(
    request: QueryRequest,
    response: QueryResponse,
    session_id: str,
) -> None:
    """Persist the query and response to chat_messages table."""
    try:
        sb = get_supabase()

        # Save user message
        user_msg_id = str(uuid.uuid4())
        sb.table("chat_messages").insert({
            "id": user_msg_id,
            "session_id": session_id,
            "role": "user",
            "message": request.query,
        }).execute()

        # Save assistant message with metadata
        assistant_msg_id = str(uuid.uuid4())
        import json
        metadata = {
            "citations": [c.model_dump() for c in response.citations] if response.citations else [],
            "highlights": [h.model_dump() for h in response.highlights] if response.highlights else [],
            "flagged_claims": [f.model_dump() for f in response.flagged_claims] if response.flagged_claims else [],
            "confidence": response.confidence,
            "asset_tags": response.asset_tags,
            "intents": response.intents,
            "pid_image_url": response.pid_image_url,
        }
        sb.table("chat_messages").insert({
            "id": assistant_msg_id,
            "session_id": session_id,
            "role": "assistant",
            "message": response.answer,
            "confidence_score": response.confidence,
            "metadata": json.dumps(metadata),
        }).execute()

        # Save citations linked to the assistant message
        for citation in response.citations:
            # Look up document_id from workspace or shared global FACTORIES_ACT
            doc_result = (
                sb.table("documents")
                .select("id")
                .eq("workspace_id", str(request.workspace_id))
                .eq("file_name", citation.source_file)
                .limit(1)
                .execute()
            )
            if not doc_result.data:
                doc_result = (
                    sb.table("documents")
                    .select("id")
                    .eq("document_type", "FACTORIES_ACT")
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
