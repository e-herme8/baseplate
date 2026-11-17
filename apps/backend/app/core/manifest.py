"""The ToolManifest contract.

Everything the platform needs to know about a tool lives here. If a field is not
in this model, the shell cannot see it — which is exactly why adding a tool never
requires touching core code.
"""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

VALID_TAGS = {"finance", "ops", "data", "ai", "demo"}

_TOOL_ID_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def _snake(key: str) -> str:
    """manifest.json uses camelCase; Python wants snake_case."""
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower().replace(" ", "_")


class ToolManifest(BaseModel):
    model_config = ConfigDict(extra="allow", populate_by_name=True)

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    description: str = ""
    version: str = Field(..., min_length=1)
    icon: str = ""
    author: str = ""
    requires_platform: str = "0.1.0"
    database_schema: str = ""
    tags: list[str] = Field(default_factory=list)

    # The authorization table. Undeclared endpoint => denied (in strict profiles).
    permissions: list[dict[str, Any]] = Field(default_factory=list)
    api_endpoints: list[dict[str, Any]] = Field(default_factory=list)
    frontend_pages: list[dict[str, Any]] = Field(default_factory=list)

    # Optional per-tool resource caps (wire them into your LLM/pool layers).
    max_db_connections: int | None = Field(default=None, ge=1)
    max_llm_tokens_per_minute: int | None = Field(default=None, ge=1)

    @field_validator("id")
    @classmethod
    def _validate_id(cls, v: str) -> str:
        if not _TOOL_ID_RE.match(v):
            raise ValueError("tool id must be lowercase alphanumeric with hyphens")
        return v

    @field_validator("api_endpoints")
    @classmethod
    def _validate_endpoints(cls, v: list[dict[str, Any]]) -> list[dict[str, Any]]:
        allowed = {"GET", "POST", "PUT", "PATCH", "DELETE"}
        for ep in v:
            method = (ep.get("method") or "").upper()
            if method not in allowed:
                raise ValueError(f"invalid HTTP method in manifest: {method!r}")
            if not (ep.get("path") or "").startswith("/"):
                raise ValueError(f"endpoint path must start with '/': {ep.get('path')!r}")
            ep["method"] = method
        return v

    @field_validator("tags")
    @classmethod
    def _validate_tags(cls, v: list[str]) -> list[str]:
        for tag in v:
            if tag not in VALID_TAGS:
                raise ValueError(f"unknown tag {tag!r}; known: {sorted(VALID_TAGS)}")
        return v

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "ToolManifest":
        return cls.model_validate({_snake(k): v for k, v in data.items()})

    @property
    def permission_ids(self) -> list[str]:
        return [p.get("id", "") for p in self.permissions if p.get("id")]

    def to_public(self) -> dict[str, Any]:
        """Camel-case shape consumed by the frontend registry hooks."""
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "version": self.version,
            "icon": self.icon,
            "author": self.author,
            "tags": self.tags,
            "permissions": self.permissions,
            "api_endpoints": self.api_endpoints,
            "frontend_pages": self.frontend_pages,
        }
