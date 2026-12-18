"""Single shared access-control module for teen, parent, and coach callers."""

from __future__ import annotations

from typing import Any

from app.errors import ToolError
from app.store import AppStore, normalize_id

VALID_ROLES = {"teen", "parent", "coach"}


def resolve_allowed_student_ids(
    store: AppStore,
    caller_id: str,
    role: str,
) -> set[str]:
    """Validate caller identity and return the student IDs they may access."""
    if role not in VALID_ROLES:
        raise ToolError(
            "invalid_request",
            "role must be one of: teen, parent, coach.",
        )
    cid = normalize_id(caller_id)
    if role == "teen":
        if cid not in store.students:
            raise ToolError("forbidden", "Caller identity is not recognized.")
        return {cid}
    if role == "parent":
        parent = store.parents.get(cid)
        if parent is None:
            raise ToolError("forbidden", "Caller identity is not recognized.")
        return set(parent["student_ids"])
    coach = store.coaches.get(cid)
    if coach is None:
        raise ToolError("forbidden", "Caller identity is not recognized.")
    return set(coach["student_ids"])


def require_student_access(
    store: AppStore,
    caller_id: str,
    role: str,
    student_id: str,
) -> dict[str, Any]:
    """Ensure the caller may access student_id and return the student record."""
    allowed = resolve_allowed_student_ids(store, caller_id, role)
    sid = normalize_id(student_id)
    # Return forbidden for any ID outside scope so callers cannot probe valid IDs.
    if sid not in allowed:
        raise ToolError("forbidden", "You do not have access to this student.")
    student = store.students.get(sid)
    if student is None:
        raise ToolError("not_found", f"Student '{sid}' was not found.")
    return student
