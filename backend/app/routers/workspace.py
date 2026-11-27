"""
Workspace API endpoints — minimal, just enough for the demo.

  POST /workspace          — create a new workspace
  GET  /workspace/{id}/assets — list assets for the diagram viewer
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, HTTPException

from app.db.supabase import get_supabase
from app.models import WorkspaceCreateRequest

router = APIRouter()

@router.get("")
async def list_workspaces():
    """List all workspaces."""
    sb = get_supabase()
    result = (
        sb.table("workspaces")
        .select("id, name, industry_type, created_at")
        .order("created_at", desc=False)
        .execute()
    )
    return {"workspaces": result.data}


@router.post("")
async def create_workspace(body: WorkspaceCreateRequest):
    """Create a new plant workspace."""
    sb = get_supabase()
    workspace_id = str(uuid.uuid4())

    demo_email = "demo@industrybrain.local"
    user_id = None
    try:
        users = sb.auth.admin.list_users()
        user = next((u for u in users if getattr(u, 'email', '') == demo_email), None)
        if user:
            user_id = user.id
        else:
            new_user = sb.auth.admin.create_user({
                "email": demo_email,
                "password": "password123",
                "email_confirm": True
            })
            user_id = new_user.user.id
    except Exception as e:
        print(f"Failed to setup demo user: {e}")

    result = sb.table("workspaces").insert({
        "id": workspace_id,
        "name": body.name,
        "industry_type": body.industry_type,
        "created_by": user_id,
    }).execute()

    return {"workspace_id": workspace_id, "name": body.name}


@router.get("/{workspace_id}/assets")
async def list_assets(workspace_id: str):
    """
    List all detected assets for a workspace.

    Used by the frontend diagram viewer to render highlight overlays.
    """
    sb = get_supabase()
    result = (
        sb.table("assets_registry")
        .select("asset_tag, symbol_class, bbox_x, bbox_y, bbox_width, bbox_height, page_number, image_width, image_height, document_id, confidence")
        .eq("workspace_id", workspace_id)
        .execute()
    )
    return {"assets": result.data, "count": len(result.data)}


@router.get("/{workspace_id}/documents")
async def list_documents(workspace_id: str):
    """List workspace documents plus shared global regulatory documents (e.g., Factories Act)."""
    sb = get_supabase()
    ws_docs = (
        sb.table("documents")
        .select("*")
        .eq("workspace_id", workspace_id)
        .order("created_at", desc=True)
        .execute()
    ).data or []

    global_docs = (
        sb.table("documents")
        .select("*")
        .eq("document_type", "FACTORIES_ACT")
        .eq("processing_status", "completed")
        .order("created_at", desc=True)
        .execute()
    ).data or []

    seen_ids = set()
    merged = []
    for d in ws_docs + global_docs:
        if d["id"] in seen_ids:
            continue
        seen_ids.add(d["id"])
        meta = d.get("metadata") or {}
        if isinstance(meta, str):
            import json
            try:
                meta = json.loads(meta)
            except Exception:
                meta = {}
        is_global = bool(d.get("is_global") or meta.get("is_global") or d.get("document_type") == "FACTORIES_ACT")
        merged.append({
            "id": d["id"],
            "file_name": d.get("file_name"),
            "document_type": d.get("document_type"),
            "processing_status": d.get("processing_status"),
            "embedding_completed": d.get("embedding_completed"),
            "graph_completed": d.get("graph_completed"),
            "page_count": d.get("page_count"),
            "created_at": d.get("created_at"),
            "is_global": is_global,
        })

    return {"documents": merged, "count": len(merged)}


@router.get("/{workspace_id}/chat-sessions")
async def list_chat_sessions(workspace_id: str):
    """List chat sessions for a workspace."""
    sb = get_supabase()
    result = (
        sb.table("chat_sessions")
        .select("id, title, created_at")
        .eq("workspace_id", workspace_id)
        .order("created_at", desc=True)
        .execute()
    )
    return {"sessions": result.data}


@router.post("/{workspace_id}/chat-sessions")
async def create_chat_session(workspace_id: str):
    """Create a new chat session."""
    sb = get_supabase()
    session_id = str(uuid.uuid4())
    sb.table("chat_sessions").insert({
        "id": session_id,
        "workspace_id": workspace_id,
        "title": "New conversation",
    }).execute()
    return {"session_id": session_id}


@router.get("/{workspace_id}/chat-sessions/{session_id}/messages")
async def get_session_messages(workspace_id: str, session_id: str):
    """Load all messages for a chat session.
    
    Verifies the session belongs to the workspace for security.
    """
    sb = get_supabase()

    # Verify session belongs to this workspace (security check)
    session_check = (
        sb.table("chat_sessions")
        .select("id")
        .eq("id", session_id)
        .eq("workspace_id", workspace_id)
        .limit(1)
        .execute()
    )
    if not session_check.data:
        raise HTTPException(status_code=404, detail="Session not found in this workspace")

    result = (
        sb.table("chat_messages")
        .select("id, role, message, confidence_score, metadata, created_at")
        .eq("session_id", session_id)
        .order("created_at", desc=False)
        .execute()
    )

    messages = []
    for row in (result.data or []):
        msg = {
            "id": row["id"],
            "role": row["role"],
            "content": row["message"],
            "timestamp": row.get("created_at"),
            "confidence": row.get("confidence_score"),
        }
        # Parse stored metadata for assistant messages
        if row.get("metadata"):
            import json
            try:
                meta = json.loads(row["metadata"])
                msg.update({
                    "citations": meta.get("citations", []),
                    "highlights": meta.get("highlights", []),
                    "flagged_claims": meta.get("flagged_claims", []),
                    "asset_tags": meta.get("asset_tags", []),
                    "intents": meta.get("intents", []),
                    "pid_image_url": meta.get("pid_image_url"),
                })
            except (json.JSONDecodeError, TypeError):
                pass
        messages.append(msg)

    return {"messages": messages, "count": len(messages)}


@router.patch("/{workspace_id}/chat-sessions/{session_id}")
async def update_chat_session(workspace_id: str, session_id: str, body: dict):
    """Update a chat session (e.g. title)."""
    sb = get_supabase()

    # Verify session belongs to this workspace
    session_check = (
        sb.table("chat_sessions")
        .select("id")
        .eq("id", session_id)
        .eq("workspace_id", workspace_id)
        .limit(1)
        .execute()
    )
    if not session_check.data:
        raise HTTPException(status_code=404, detail="Session not found in this workspace")

    update_data = {}
    if "title" in body:
        update_data["title"] = body["title"]

    if update_data:
        sb.table("chat_sessions").update(update_data).eq("id", session_id).execute()

    return {"status": "updated"}


@router.delete("/{workspace_id}/chat-sessions/{session_id}")
async def delete_chat_session(workspace_id: str, session_id: str):
    """Delete a chat session."""
    sb = get_supabase()

    # Verify session belongs to this workspace
    session_check = (
        sb.table("chat_sessions")
        .select("id")
        .eq("id", session_id)
        .eq("workspace_id", workspace_id)
        .limit(1)
        .execute()
    )
    if not session_check.data:
        raise HTTPException(status_code=404, detail="Session not found in this workspace")

    # Supabase foreign keys with ON DELETE CASCADE usually handle child records, 
    # but we can explicitly delete the session.
    sb.table("chat_sessions").delete().eq("id", session_id).execute()

    return {"status": "deleted"}

