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
    """List all ingested documents for a workspace."""
    sb = get_supabase()
    result = (
        sb.table("documents")
        .select("id, file_name, document_type, processing_status, embedding_completed, graph_completed, page_count, created_at")
        .eq("workspace_id", workspace_id)
        .order("created_at", desc=True)
        .execute()
    )
    return {"documents": result.data, "count": len(result.data)}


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
