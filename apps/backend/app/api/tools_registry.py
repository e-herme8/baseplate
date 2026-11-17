"""Tool registry API — what the frontend shell renders navigation from.

The frontend never hard-codes a tool list. It asks this endpoint, and the answer
is already filtered by the caller's permissions.
"""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import recent_events
from app.core.deps import get_current_user
from app.core.registry import ToolRegistry
from app.infrastructure.database import get_db

router = APIRouter()


@router.get("/registry")
async def list_registry(request: Request, user: dict = Depends(get_current_user)):
    registry: ToolRegistry = request.app.state.tool_registry
    tools = registry.get_by_permissions(user["permissions"])
    return {"data": [t.to_public() for t in tools]}


@router.get("/registry/{tool_id}")
async def get_tool(tool_id: str, request: Request, user: dict = Depends(get_current_user)):
    registry: ToolRegistry = request.app.state.tool_registry
    manifest = registry.get_by_id(tool_id)
    if manifest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "tool not found")

    held = set(user["permissions"])
    required = set(manifest.permission_ids)
    if required and "*" not in held and not (held & required):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "no access to this tool")

    return {"data": manifest.to_public()}


@router.get("/permissions")
async def all_permissions(request: Request, user: dict = Depends(get_current_user)):
    registry: ToolRegistry = request.app.state.tool_registry
    return {"data": registry.get_all_permissions()}


@router.get("/audit/events")
async def audit_events(limit: int = 50, user: dict = Depends(get_current_user)):
    """Demo surface for the audit middleware (admin-only in a real deployment)."""
    if "*" not in user["permissions"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin only")
    return {"data": recent_events(limit)}
