"""Tool registry, input validation helpers, and explicit response builders."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.errors import ToolError
from app.store import AppStore

ToolHandler = Callable[[AppStore, str, str, dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: ToolHandler


TOOLS: dict[str, ToolSpec] = {}


def list_tool_specs() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "input_schema": spec.input_schema,
        }
        for spec in TOOLS.values()
    ]


def dispatch_tool(
    store: AppStore,
    tool_name: str,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    spec = TOOLS.get(tool_name)
    if spec is None:
        raise ToolError(
            "not_found",
            f"Unknown tool '{tool_name}'. Call GET /tools to see available tools.",
        )
    return spec.handler(store, caller_id, role, args)
