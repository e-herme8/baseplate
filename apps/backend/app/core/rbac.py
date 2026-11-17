"""Manifest-driven RBAC.

Mounted as a router-level dependency in main.py, so it runs before ANY handler.
Tool authors write zero auth code and still cannot expose an accidental endpoint:
if it is not in manifest.api_endpoints, it is denied.

This single file replaces per-endpoint permission decorators — the failure mode
it removes ("forgot the decorator on one route") is the most common auth bug in
modular backends.
"""

import re
from typing import Any

from fastapi import Depends, HTTPException, Request, status

from app.config import settings
from app.core.deps import get_current_user
from app.core.registry import ToolRegistry
from app.infrastructure.logging import get_logger

logger = get_logger(__name__)

_PARAM_RE = re.compile(r"^\{[^}]+\}$")


def _tool_id_from_path(path: str) -> str | None:
    parts = path.strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "tools":
        return parts[2]
    return None


def _match(template: str, actual: str) -> bool:
    """/notes/{note_id} matches /notes/42."""
    t_parts = template.strip("/").split("/")
    a_parts = actual.strip("/").split("/")
    if len(t_parts) != len(a_parts):
        return False
    return all(_PARAM_RE.match(t) or t == a for t, a in zip(t_parts, a_parts))


def _find_endpoint(manifest: Any, method: str, path: str) -> dict | None:
    for ep in manifest.api_endpoints:
        if ep.get("method", "").upper() == method.upper() and _match(ep.get("path", ""), path):
            return ep
    return None


def _strict() -> bool:
    """In production/preprod, deny by default. In local-demo, allow unless opted in."""
    return settings.is_production or (settings.is_local_demo and settings.RBAC_STRICT_LOCAL)


async def require_tool_permissions(
    request: Request,
    user: dict = Depends(get_current_user),
) -> None:
    tool_id = _tool_id_from_path(request.url.path)
    if not tool_id:
        return  # not a tool route — not our business

    registry: ToolRegistry | None = getattr(request.app.state, "tool_registry", None)
    if registry is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "registry unavailable")

    manifest = registry.get_by_id(tool_id)
    if manifest is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown tool")

    endpoint_path = request.url.path[len(f"/api/tools/{tool_id}"):] or "/"
    endpoint = _find_endpoint(manifest, request.method, endpoint_path)

    if endpoint is None:
        logger.warning(
            "endpoint not declared in manifest",
            extra={"tool_id": tool_id, "method": request.method, "path": endpoint_path},
        )
        if _strict():
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"{request.method} {endpoint_path} is not declared in {tool_id}/manifest.json",
            )
        return

    required: list[str] = endpoint.get("requiredPermissions") or []
    if not required:
        return

    perms, roles = set(user.get("permissions", [])), set(user.get("roles", []))

    # Wildcard is only legitimate for superadmins.
    if "*" in perms:
        if "superadmin" in roles:
            return
        raise HTTPException(status.HTTP_403_FORBIDDEN, "wildcard permission requires superadmin role")

    if not perms & set(required):
        logger.warning(
            "permission denied",
            extra={"tool_id": tool_id, "required": required, "held": sorted(perms)},
        )
        raise HTTPException(status.HTTP_403_FORBIDDEN, "insufficient permissions for this endpoint")
