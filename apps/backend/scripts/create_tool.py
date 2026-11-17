#!/usr/bin/env python3
"""Scaffold a new tool — the only "build step" a team needs.

    uv run python scripts/create_tool.py --id time-off --name "Time Off" --category ops

Creates app/tools/<id>/{manifest.json,router.py,models.py} with the platform
utilities already wired, then the app picks it up on next start. No core file
is edited. That is the whole promise of the platform.
"""

import argparse
import json
import re
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent.parent / "app" / "tools"

MANIFEST = {
    "id": "{id}",
    "name": "{name}",
    "description": "TODO: what this tool does.",
    "version": "1.0.0",
    "icon": "wrench",
    "author": "TODO",
    "requiresPlatform": "0.1.0",
    "databaseSchema": "{schema}",
    "tags": ["{category}"],
    "permissions": [
        {"id": "{id}:read", "name": "View {name}", "description": "Read access"},
        {"id": "{id}:write", "name": "Edit {name}", "description": "Create/update access"},
    ],
    "apiEndpoints": [
        {
            "id": "list",
            "method": "GET",
            "path": "/items",
            "description": "List items",
            "requiredPermissions": ["{id}:read"],
        },
        {
            "id": "create",
            "method": "POST",
            "path": "/items",
            "description": "Create an item",
            "requiredPermissions": ["{id}:write"],
        },
    ],
    "frontendPages": [
        {
            "id": "home",
            "route": "/",
            "label": "{name}",
            "icon": "wrench",
            "showInNav": True,
            "requiredPermissions": ["{id}:read"],
        }
    ],
}

ROUTER = '''"""{name} tool.

Phase 1: in-memory store (iterate on the shape of the data first).
Phase 2: swap `_ITEMS` for a SQLAlchemy model in models.py + Depends(get_db).

The platform already gives this router auth, RBAC, audit and the
/api/tools/{id} prefix. Do not add any of those here.
"""

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

router = APIRouter()

_ITEMS: list[dict] = []


class ItemIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)


class Item(BaseModel):
    id: int
    name: str


@router.get("/items")
async def list_items():
    return {{"data": _ITEMS}}


@router.post("/items", status_code=status.HTTP_201_CREATED)
async def create_item(body: ItemIn):
    item = {{"id": len(_ITEMS) + 1, "name": body.name}}
    _ITEMS.append(item)
    return {{"data": item}}


@router.get("/items/{{item_id}}")
async def get_item(item_id: int):
    for item in _ITEMS:
        if item["id"] == item_id:
            return {{"data": item}}
    raise HTTPException(status.HTTP_404_NOT_FOUND, "item not found")
'''

MODELS = '''"""Models for {name}.

Tables live in schema "{schema}" on Postgres, flat on SQLite (dev default).
Every model inherits id / created_at / updated_at / deleted_at from TimestampMixin.
"""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column

from app.config import settings
from app.infrastructure.database import Base, TimestampMixin


class Item(TimestampMixin, Base):
    __tablename__ = "items"
    __table_args__ = (
        {{"schema": settings.tool_schema("{schema}")}} if settings.use_postgres else {{}}
    )

    name: Mapped[str] = mapped_column(String(200))
'''


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--id", required=True, help="kebab-case tool id, e.g. time-off")
    parser.add_argument("--name", required=True)
    parser.add_argument("--category", default="ops", choices=["finance", "ops", "data", "ai", "demo"])
    args = parser.parse_args()

    if not re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", args.id):
        raise SystemExit("tool id must be kebab-case: [a-z0-9-]")

    module_dir = TOOLS_DIR / args.id.replace("-", "_")
    if module_dir.exists():
        raise SystemExit(f"{module_dir} already exists")

    module_dir.mkdir(parents=True)
    (module_dir / "__init__.py").write_text("")

    schema = args.id.replace("-", "_")
    fmt = {"id": args.id, "name": args.name, "category": args.category, "schema": schema}

    manifest_text = json.dumps(MANIFEST, indent=2)
    for key, value in fmt.items():
        manifest_text = manifest_text.replace("{" + key + "}", value)
    (module_dir / "manifest.json").write_text(manifest_text + "\n")
    (module_dir / "router.py").write_text(ROUTER.format(**fmt))
    (module_dir / "models.py").write_text(MODELS.format(**fmt))

    rel = module_dir.relative_to(TOOLS_DIR.parent.parent.parent)
    print(f"created {rel}/")
    print("next: restart the backend, then grant the permissions to a role/user")


if __name__ == "__main__":
    main()
