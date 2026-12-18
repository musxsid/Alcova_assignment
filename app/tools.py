"""Tool registry, input validation helpers, and explicit response builders."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.auth import resolve_allowed_student_ids
from app.errors import ToolError
from app.store import AppStore

ToolHandler = Callable[[AppStore, str, str, dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: ToolHandler


def _check_allowed_args(args: dict[str, Any], allowed: set[str]) -> None:
    extra = set(args) - allowed
    if extra:
        names = ", ".join(sorted(extra))
        raise ToolError("invalid_request", f"Unexpected argument(s): {names}.")


def _normalize_text(value: str) -> str:
    return " ".join(value.strip().casefold().split())


def _public_student(student: dict[str, Any]) -> dict[str, Any]:
    return {
        "student_id": student["student_id"],
        "name": student["name"],
        "grade": student["grade"],
        "coach_id": student["coach_id"],
        "status": student["status"],
    }


def _handle_list_students(
    store: AppStore,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    _check_allowed_args(args, {"name"})
    allowed_ids = resolve_allowed_student_ids(store, caller_id, role)

    raw_name = args.get("name")
    if raw_name is not None and not isinstance(raw_name, str):
        raise ToolError("invalid_request", "name must be a string when provided.")
    name_filter = _normalize_text(raw_name) if raw_name is not None else ""

    students: list[dict[str, Any]] = []
    for sid in sorted(allowed_ids):
        student = store.students.get(sid)
        if student is None:
            continue
        if name_filter and name_filter not in _normalize_text(student["name"]):
            continue
        students.append(_public_student(student))
    return {"students": students}


TOOLS: dict[str, ToolSpec] = {
    "list_students": ToolSpec(
        name="list_students",
        description=(
            "List the students this caller is allowed to act for, optionally filtered by "
            "a case-insensitive substring match on the student's name. Call this first when "
            "a parent or coach refers to a student by name or when another tool returns "
            "needs_clarification. Returns an empty list if no authorized student matches. "
            "Errors: invalid_request (bad arguments or role), forbidden (unrecognized caller)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "Optional name or partial name to filter authorized students.",
                }
            },
            "additionalProperties": False,
        },
        handler=_handle_list_students,
    ),
}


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
