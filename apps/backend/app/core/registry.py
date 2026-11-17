"""In-memory tool registry — the shell's single source of truth about tools."""

import importlib.util
import sys
from pathlib import Path
from typing import Any

from app.core.manifest import ToolManifest
from app.infrastructure.logging import get_logger

logger = get_logger(__name__)

TOOLS_DIR = Path(__file__).resolve().parent.parent / "tools"


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, ToolManifest] = {}
        self._modules: dict[str, Any] = {}

    # ── lifecycle ────────────────────────────────────────────────────────────
    def register(self, manifest: ToolManifest) -> None:
        if manifest.id in self._tools:
            raise ValueError(f"tool {manifest.id} already registered")
        self._tools[manifest.id] = manifest

    def unregister(self, tool_id: str) -> None:
        self._tools.pop(tool_id, None)
        self._modules.pop(tool_id, None)

    # ── reads ────────────────────────────────────────────────────────────────
    def get_all(self) -> list[ToolManifest]:
        return sorted(self._tools.values(), key=lambda m: m.name)

    def get_by_id(self, tool_id: str) -> ToolManifest | None:
        return self._tools.get(tool_id)

    def get_by_permissions(self, user_permissions: list[str]) -> list[ToolManifest]:
        """A tool is visible if it declares no permissions or the user holds one."""
        held = set(user_permissions)
        out = []
        for tool in self.get_all():
            required = tool.permission_ids
            if not required or held & set(required) or "*" in held:
                out.append(tool)
        return out

    def get_all_permissions(self) -> list[dict[str, Any]]:
        return [
            {**perm, "source": tool.id}
            for tool in self._tools.values()
            for perm in tool.permissions
        ]

    # ── module loading (lazy) ────────────────────────────────────────────────
    def get_tool_dir(self, tool_id: str) -> Path | None:
        for name in (tool_id, tool_id.replace("-", "_")):
            candidate = TOOLS_DIR / name
            if candidate.is_dir():
                return candidate
        return None

    def load_tool_module(self, tool_id: str) -> Any | None:
        """Import <tool>/router.py in isolation and cache the module object."""
        if tool_id in self._modules:
            return self._modules[tool_id]

        tool_dir = self.get_tool_dir(tool_id)
        if not tool_dir:
            return None
        router_path = tool_dir / "router.py"
        if not router_path.exists():
            logger.error("router.py missing", extra={"tool_id": tool_id})
            return None

        module_name = f"app.tools.{tool_id.replace('-', '_')}.router"
        try:
            spec = importlib.util.spec_from_file_location(module_name, router_path)
            if spec is None or spec.loader is None:
                return None
            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            self._modules[tool_id] = module
            return module
        except Exception as exc:  # noqa: BLE001 - one bad tool must not kill the app
            logger.error(
                "failed to load tool module",
                extra={"tool_id": tool_id, "error": str(exc)},
            )
            return None

    def get_pool_limit(self, tool_id: str) -> tuple[int | None, int | None]:
        manifest = self.get_by_id(tool_id)
        if not manifest:
            return None, None
        return manifest.max_db_connections, manifest.max_llm_tokens_per_minute
