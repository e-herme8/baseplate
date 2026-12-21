"""Step-type registry — populated at startup, read by the catalog API."""

from typing import Dict, List, Optional

from app.engine.base import StepType


class StepTypeRegistry:
    def __init__(self) -> None:
        self._types: Dict[str, StepType] = {}
        self._tool_ids: Dict[str, Optional[str]] = {}

    def register(self, step_type: StepType, tool_id: Optional[str] = None) -> None:
        if step_type.type_id in self._types:
            raise ValueError(f"step type {step_type.type_id} already registered")
        self._types[step_type.type_id] = step_type
        self._tool_ids[step_type.type_id] = tool_id

    def get(self, type_id: str) -> Optional[StepType]:
        return self._types.get(type_id)

    def get_all(self) -> List[StepType]:
        return sorted(self._types.values(), key=lambda s: (s.category, s.display_name))

    def get_for_tool(self, tool_id: str) -> List[StepType]:
        return [
            st
            for tid, st in self._types.items()
            if self._tool_ids.get(tid) is None or self._tool_ids.get(tid) == tool_id
        ]

    def catalog(self) -> List[dict]:
        return [st.to_dict() for st in self.get_all()]


_registry: Optional[StepTypeRegistry] = None


def get_step_registry() -> StepTypeRegistry:
    global _registry
    if _registry is None:
        _registry = StepTypeRegistry()
    return _registry


def register_builtin_step_types() -> None:
    """Import every module in step_types so each registers itself."""
    from app.engine.step_types import compute, load_excel, output, transform  # noqa: F401
