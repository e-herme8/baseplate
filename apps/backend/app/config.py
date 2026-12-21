"""Application settings.

One lever — DEPLOYMENT_PROFILE — tightens every safety behaviour at once.
This is the single most valuable idea to carry between jobs: local-demo must be
frictionless, production must fail closed, and the difference must be ONE enum.
"""

from enum import Enum

from pydantic_settings import BaseSettings, SettingsConfigDict


class DeploymentProfile(str, Enum):
    LOCAL_DEMO = "local-demo"
    STAGING = "staging"
    PRODUCTION = "production"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "Baseplate"
    DEPLOYMENT_PROFILE: DeploymentProfile = DeploymentProfile.LOCAL_DEMO

    # Database: SQLite by default so the repo boots with zero infrastructure.
    # Set DATABASE_URL=postgresql+asyncpg://... to exercise schema-per-tool.
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/dev.db"

    SECRET_KEY: str = "dev-only-secret-change-me-in-production-please-0123456789"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    CORS_ORIGINS: list[str] = ["http://localhost:5173", "http://localhost:3000"]

    # Uploaded workbooks and generated exports.
    FILES_DIR: str = "data/uploads"

    # Enforce manifest RBAC even in local-demo (default on: it is the lesson).
    RBAC_STRICT_LOCAL: bool = True
    TOOL_SIGNING_PUBLIC_KEY: str = ""

    @property
    def is_local_demo(self) -> bool:
        return self.DEPLOYMENT_PROFILE == DeploymentProfile.LOCAL_DEMO

    @property
    def is_production(self) -> bool:
        return self.DEPLOYMENT_PROFILE == DeploymentProfile.PRODUCTION

    @property
    def use_postgres(self) -> bool:
        return not self.DATABASE_URL.startswith("sqlite")

    def tool_schema(self, tool_id: str) -> str | None:
        """Schema-per-tool is a Postgres feature; SQLite has none (flat namespace).

        Returning None on SQLite keeps models portable without branching in
        every model — the single place that knows about the tradeoff is here.
        """
        if not self.use_postgres:
            return None
        return tool_id.replace("-", "_")


settings = Settings()
