"""Baseplate — application factory.

Startup order matters and is the whole trick:
  redis/cache -> db -> discover tools -> register -> MOUNT ROUTERS
A tool that is not discovered cannot be reached, and no core file mentions it.
"""

from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth as auth_api
from app.api import health as health_api
from app.api import tools_registry
from app.config import settings
from app.core.audit import AuditMiddleware, RequestIdMiddleware, SecurityHeadersMiddleware
from app.core.discovery import discover_tools
from app.core.rbac import require_tool_permissions
from app.core.registry import ToolRegistry
from app.infrastructure.database import init_db
from app.infrastructure.logging import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("starting up", extra={"profile": settings.DEPLOYMENT_PROFILE.value})

    await init_db()

    # Workflow node catalog must exist before any tool router serves it.
    from app.engine.registry import register_builtin_step_types

    register_builtin_step_types()

    registry = ToolRegistry()
    app.state.tool_registry = registry
    for manifest in await discover_tools():
        registry.register(manifest)
        logger.info("tool registered", extra={"tool_id": manifest.id})

    # ── Mount every tool router the same way. This loop is the platform. ──
    for tool in registry.get_all():
        module = registry.load_tool_module(tool.id)
        if module is None or not hasattr(module, "router"):
            logger.error("tool has no router, skipped", extra={"tool_id": tool.id})
            continue
        app.include_router(
            module.router,
            prefix=f"/api/tools/{tool.id}",
            tags=[tool.name],
            dependencies=[Depends(require_tool_permissions)],
        )
        logger.info("tool routes mounted", extra={"tool_id": tool.id})

    yield

    logger.info("shutting down")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.is_local_demo else None,
        redoc_url=None,
        openapi_url="/openapi.json" if settings.is_local_demo else None,
    )

    # Starlette applies add_middleware in REVERSE: last added = outermost.
    # So add inner -> outer. Keep this comment; it saves a debugging day.
    app.add_middleware(AuditMiddleware)          # innermost: sees final status
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-Id"],
        expose_headers=["X-Request-Id"],
    )
    app.add_middleware(RequestIdMiddleware)      # outermost: everything correlates

    app.include_router(health_api.router, tags=["Health"])
    app.include_router(auth_api.router, prefix="/api/v1/auth", tags=["Auth"])
    app.include_router(tools_registry.router, prefix="/api/v1/tools", tags=["Tools"])
    return app


app = create_app()
