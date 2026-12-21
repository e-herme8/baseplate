"""Step-type framework — the contract every workflow node implements.

Ported from the Launchpad workpaper engine: a step type declares its ports
(input_schema / output_schema), its config (JSON Schema) and one async
`execute` method. Nothing else. That constraint is what lets the canvas,
the executor and the Excel exporter all work without knowing any concrete step.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Coroutine, Dict, List, Optional
from uuid import UUID

# ── ports ────────────────────────────────────────────────────────────────────


@dataclass
class InputSpec:
    name: str
    description: str = ""
    required: bool = True


@dataclass
class OutputSpec:
    name: str
    description: str = ""
    data_type: str = "table"  # table | scalar | validation | file_ref | workbook


@dataclass
class StepOutput:
    """Materialised result of one step. `data` is a list[dict] for tables."""

    output_key: str
    data_type: str = "table"
    data: Any = None
    row_count: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class StepExecutionContext:
    workpaper_id: UUID
    step_id: UUID
    config: Dict[str, Any]
    inputs: Dict[str, List[StepOutput]]  # input_key -> upstream outputs
    user_id: Optional[int] = None
    files_dir: str = "data/uploads"
    emit: Optional[Callable[[str], Coroutine]] = None

    def table(self, key: str = "default") -> List[Dict[str, Any]]:
        outs = self.inputs.get(key) or []
        if not outs:
            return []
        out = outs[0]
        return out.data if out.data_type == "table" and isinstance(out.data, list) else []

    def first(self, key: str = "default") -> Optional[StepOutput]:
        outs = self.inputs.get(key) or []
        return outs[0] if outs else None

    def columns(self, key: str = "default") -> List[str]:
        rows = self.table(key)
        return list(rows[0].keys()) if rows else []


# ── config validation (jsonschema-free, keeps deps small) ────────────────────


def validate_config(schema: Dict[str, Any], config: Dict[str, Any]) -> List[str]:
    """Minimal JSON-Schema subset: required + type checks. Empty list = valid."""
    errors: List[str] = []
    if not schema:
        return errors
    props = schema.get("properties", {})
    for key in schema.get("required", []):
        if key not in config or config[key] is None or config[key] == "":
            errors.append(f"'{key}' is required")
    for key, spec in props.items():
        if key not in config:
            continue
        value = config[key]
        expected = spec.get("type")
        checks = {
            "string": lambda v: isinstance(v, str),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
            "array": lambda v: isinstance(v, list),
            "object": lambda v: isinstance(v, dict),
        }
        if expected in checks and value is not None and not checks[expected](value):
            errors.append(f"'{key}' must be {expected}")
        enum = spec.get("enum")
        if enum and value not in enum:
            errors.append(f"'{key}' must be one of {enum}")
    return errors


class StepType(ABC):
    type_id: str = ""
    display_name: str = ""
    description: str = ""
    icon: str = "circle"
    category: str = "process"  # input | process | calculate | validate | output
    input_schema: Dict[str, InputSpec] = {}
    output_schema: Dict[str, OutputSpec] = {}
    config_schema: Dict[str, Any] = {}

    @abstractmethod
    async def execute(self, ctx: StepExecutionContext) -> Dict[str, StepOutput]:
        """Return outputs keyed by output_key (must match output_schema)."""

    def validate_config(self, config: Dict[str, Any]) -> List[str]:
        errors = validate_config(self.config_schema, config or {})
        if self.input_schema and not any(v.required for v in self.input_schema.values()):
            return errors
        return errors

    def describe(self, config: Dict[str, Any]) -> str:
        return f"{self.display_name}: {self.description}"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type_id": self.type_id,
            "display_name": self.display_name,
            "description": self.description,
            "icon": self.icon,
            "category": self.category,
            "input_schema": {
                k: {"name": v.name, "description": v.description, "required": v.required}
                for k, v in self.input_schema.items()
            },
            "output_schema": {
                k: {"name": v.name, "description": v.description, "data_type": v.data_type}
                for k, v in self.output_schema.items()
            },
            "config_schema": self.config_schema,
        }
