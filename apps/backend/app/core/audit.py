"""Zero-config audit middleware.

Every request is logged (who / what / when / how long / which tool) with no code
in any handler. This is the pattern that makes SOC2-style trails cheap: wrap the
app once, not 200 endpoints.
"""

import time
import uuid
from collections import deque

import jwt
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.config import settings
from app.infrastructure.logging import get_logger

logger = get_logger(__name__)

# In-memory ring buffer so the demo can read the trail back. Swap for a DB table
# (or append-only object storage) in production.
_RECENT: deque[dict] = deque(maxlen=500)


class RequestIdMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        request.state.request_id = request_id
        response: Response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response: Response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response


def _user_from_cookie(request: Request) -> tuple[str, list[str]]:
    """Best-effort decode for attribution only — never used for authorization."""
    token = request.cookies.get("access_token")
    if not token:
        return "anonymous", []
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.JWT_ALGORITHM],
            options={"verify_exp": False},
        )
        return payload.get("username", "unknown"), payload.get("roles", [])
    except jwt.InvalidTokenError:
        return "anonymous", []


def _tool_from_path(path: str) -> str | None:
    parts = path.strip("/").split("/")
    if len(parts) >= 3 and parts[0] == "api" and parts[1] == "tools":
        return parts[2]
    return None


class AuditMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        started = time.perf_counter()
        response: Response = await call_next(request)
        duration_ms = round((time.perf_counter() - started) * 1000, 2)

        username, roles = _user_from_cookie(request)
        event = {
            "request_id": getattr(request.state, "request_id", "-"),
            "user": username,
            "roles": roles,
            "method": request.method,
            "path": request.url.path,
            "status": response.status_code,
            "duration_ms": duration_ms,
            "tool_id": _tool_from_path(request.url.path),
            "client_ip": request.client.host if request.client else None,
        }
        _RECENT.appendleft(event)
        logger.info("request", extra=event)
        return response


def recent_events(limit: int = 50) -> list[dict]:
    return list(_RECENT)[:limit]
