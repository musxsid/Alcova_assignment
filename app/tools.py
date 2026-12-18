"""Tool registry, input validation helpers, and explicit response builders."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
import re
from typing import Any

from app.auth import require_student_access, resolve_allowed_student_ids
from app.errors import ToolError
from app.store import AppStore

ToolHandler = Callable[[AppStore, str, str, dict[str, Any]], dict[str, Any]]

STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "could", "did",
    "do", "does", "for", "from", "how", "i", "if", "in", "is", "it", "me",
    "my", "of", "on", "or", "our", "should", "that", "the", "there", "this",
    "to", "was", "we", "were", "what", "when", "where", "why", "will", "with",
    "would", "you", "your",
}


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


def _require_string_arg(args: dict[str, Any], key: str) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolError("invalid_request", f"{key} must be a non-empty string.")
    return value.strip()


def _require_student_id_arg(
    store: AppStore,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> str:
    allowed_ids = resolve_allowed_student_ids(store, caller_id, role)
    raw_sid = args.get("student_id")
    if raw_sid is None:
        if len(allowed_ids) > 1:
            raise ToolError(
                "needs_clarification",
                "Multiple students are accessible for this caller. "
                "Call list_students and ask which student_id to use.",
            )
        raise ToolError("invalid_request", "student_id is required.")
    if not isinstance(raw_sid, str) or not raw_sid.strip():
        raise ToolError("invalid_request", "student_id must be a non-empty string.")
    return raw_sid.strip()


def _parse_iso_date_arg(value: Any, field_name: str) -> date:
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value.strip()):
        raise ToolError(
            "invalid_request",
            f"{field_name} must be a valid date in YYYY-MM-DD format.",
        )
    try:
        return date.fromisoformat(value.strip())
    except ValueError as exc:
        raise ToolError(
            "invalid_request",
            f"{field_name} must be a valid calendar date in YYYY-MM-DD format.",
        ) from exc


def _stem_token(token: str) -> str:
    if len(token) > 4 and token.endswith("ies"):
        return token[:-3] + "y"
    if len(token) > 5 and token.endswith("ing"):
        return token[:-3]
    if len(token) > 4 and token.endswith("ed"):
        return token[:-2]
    if len(token) > 4 and token.endswith("es"):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    if len(token) > 4 and token.endswith("e"):
        return token[:-1]
    return token


def _tokenize(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", text.casefold())
    return {_stem_token(w) for w in words if w not in STOP_WORDS}


def _public_student(student: dict[str, Any]) -> dict[str, Any]:
    return {
        "student_id": student["student_id"],
        "name": student["name"],
        "grade": student["grade"],
        "coach_id": student["coach_id"],
        "status": student["status"],
    }


def _public_roadmap(roadmap: dict[str, Any]) -> dict[str, Any]:
    return {
        "student_id": roadmap["student_id"],
        "updated_at": roadmap["updated_at"],
        "goals": [
            {
                "goal_id": goal["goal_id"],
                "title": goal["title"],
                "milestones": [
                    {
                        "milestone_id": m["milestone_id"],
                        "title": m["title"],
                        "status": m["status"],
                        "due_date": m["due_date"],
                    }
                    for m in goal["milestones"]
                ],
            }
            for goal in roadmap["goals"]
        ],
    }


def _public_session(session: dict[str, Any]) -> dict[str, Any]:
    return {
        "session_id": session["session_id"],
        "student_id": session["student_id"],
        "type": session["type"],
        "mentor_name": session["mentor_name"],
        "start": session["start"],
        "duration_min": session["duration_min"],
        "status": session["status"],
        "summary": session.get("summary_for_family") or None,
    }


def _public_progress_entry(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "log_id": entry["log_id"],
        "student_id": entry["student_id"],
        "date": entry["date"],
        "text": entry["text"],
    }


def _public_faq(faq: dict[str, Any]) -> dict[str, Any]:
    return {
        "faq_id": faq["faq_id"],
        "question": faq["question"],
        "answer": faq["answer"],
        "updated_at": faq["updated_at"],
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


def _handle_get_roadmap(
    store: AppStore,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    _check_allowed_args(args, {"student_id"})
    student_id = _require_student_id_arg(store, caller_id, role, args)
    student = require_student_access(store, caller_id, role, student_id)
    roadmap = store.roadmaps.get(student["student_id"])
    if roadmap is None:
        raise ToolError(
            "not_found",
            f"No roadmap exists yet for student {student['student_id']}.",
        )
    return _public_roadmap(roadmap)


def _handle_list_sessions(
    store: AppStore,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    _check_allowed_args(args, {"student_id", "status"})
    student_id = _require_student_id_arg(store, caller_id, role, args)
    student = require_student_access(store, caller_id, role, student_id)

    status_filter = args.get("status")
    if status_filter is not None and status_filter not in {"upcoming", "past"}:
        raise ToolError(
            "invalid_request",
            "status must be 'upcoming', 'past', or omitted.",
        )

    matched: list[dict[str, Any]] = []
    for session in store.sessions.values():
        if session["student_id"] != student["student_id"]:
            continue
        is_future = session["start_dt"] >= store.now
        if status_filter == "upcoming":
            if not is_future or session["status"] == "cancelled":
                continue
        elif status_filter == "past":
            if is_future:
                continue
        matched.append(session)

    matched.sort(key=lambda s: (s["start_dt"], s["session_id"]))
    return {"sessions": [_public_session(s) for s in matched]}


def _handle_get_progress(
    store: AppStore,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    _check_allowed_args(args, {"student_id", "from", "to"})
    student_id = _require_student_id_arg(store, caller_id, role, args)
    student = require_student_access(store, caller_id, role, student_id)

    from_date = (
        _parse_iso_date_arg(args["from"], "from")
        if args.get("from") is not None
        else None
    )
    to_date = (
        _parse_iso_date_arg(args["to"], "to")
        if args.get("to") is not None
        else None
    )
    if from_date is not None and to_date is not None and from_date > to_date:
        raise ToolError(
            "invalid_request",
            "'from' date cannot be later than 'to' date.",
        )

    entries: list[dict[str, Any]] = []
    for entry in store.progress_logs:
        if entry["student_id"] != student["student_id"]:
            continue
        entry_date = entry["parsed_date"]
        if from_date is not None and entry_date < from_date:
            continue
        if to_date is not None and entry_date > to_date:
            continue
        entries.append(entry)

    entries.sort(key=lambda e: (e["parsed_date"], e["log_id"]))
    return {"entries": [_public_progress_entry(e) for e in entries]}


def _handle_search_faqs(
    store: AppStore,
    caller_id: str,
    role: str,
    args: dict[str, Any],
) -> dict[str, Any]:
    _check_allowed_args(args, {"query"})
    resolve_allowed_student_ids(store, caller_id, role)
    query = _require_string_arg(args, "query")

    allowed_audiences = {"all", "internal"} if role == "coach" else {"all"}
    latest_by_question: dict[str, dict[str, Any]] = {}
    for faq in store.faqs:
        if faq["audience"] not in allowed_audiences:
            continue
        if faq["parsed_updated_at"] > store.today:
            continue
        q_key = _normalize_text(faq["question"])
        existing = latest_by_question.get(q_key)
        if existing is None or (faq["parsed_updated_at"], faq["faq_id"]) > (
            existing["parsed_updated_at"],
            existing["faq_id"],
        ):
            latest_by_question[q_key] = faq

    norm_query = _normalize_text(query)
    query_tokens = _tokenize(query)

    scored: list[tuple[int, int, str, dict[str, Any]]] = []
    for faq in latest_by_question.values():
        norm_q = _normalize_text(faq["question"])
        norm_a = _normalize_text(faq["answer"])
        q_tokens = _tokenize(faq["question"])
        a_tokens = _tokenize(faq["answer"])

        score = 0
        if norm_query in norm_q:
            score += 10
        elif norm_query in norm_a:
            score += 4
        score += 3 * len(query_tokens & q_tokens)
        score += len(query_tokens & a_tokens)

        if score > 0:
            scored.append((score, faq["parsed_updated_at"].toordinal(), faq["faq_id"], faq))

    scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
    return {"results": [_public_faq(item[3]) for item in scored]}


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
    "get_roadmap": ToolSpec(
        name="get_roadmap",
        description=(
            "Fetch a student's goals and milestones with statuses and due dates. "
            "Check updated_at and pair with get_progress if the user asks about very recent "
            "status changes, since roadmaps may lag behind progress logs. "
            "Errors: needs_clarification (caller has multiple students and omitted student_id), "
            "forbidden (student outside caller scope), not_found (student has no roadmap yet), "
            "invalid_request (bad arguments)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID such as 'ST001'.",
                }
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
        handler=_handle_get_roadmap,
    ),
    "list_sessions": ToolSpec(
        name="list_sessions",
        description=(
            "List a student's sessions sorted earliest first, with timestamps normalized to "
            "Asia/Kolkata (+05:30). status='upcoming' returns non-cancelled sessions at or "
            "after the current time; status='past' returns sessions before the current time "
            "(even if a stored status was not yet updated); omitting status returns all sessions "
            "including cancelled ones. Internal mentor notes are never returned. "
            "Errors: needs_clarification, forbidden, invalid_request."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID such as 'ST001'.",
                },
                "status": {
                    "type": "string",
                    "enum": ["upcoming", "past"],
                    "description": "Optional filter: 'upcoming' or 'past'. Omit to include all sessions.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
        handler=_handle_list_sessions,
    ),
    "get_progress": ToolSpec(
        name="get_progress",
        description=(
            "Fetch a student's dated progress log entries sorted earliest first. "
            "Optional 'from' and 'to' bounds are inclusive calendar dates in YYYY-MM-DD format. "
            "Returns an empty list when an authorized student has no matching entries. "
            "Errors: needs_clarification, forbidden, invalid_request (malformed date or from > to)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "student_id": {
                    "type": "string",
                    "description": "Student ID such as 'ST012'.",
                },
                "from": {
                    "type": "string",
                    "description": "Optional inclusive start date in YYYY-MM-DD format.",
                },
                "to": {
                    "type": "string",
                    "description": "Optional inclusive end date in YYYY-MM-DD format.",
                },
            },
            "required": ["student_id"],
            "additionalProperties": False,
        },
        handler=_handle_get_progress,
    ),
    "search_faqs": ToolSpec(
        name="search_faqs",
        description=(
            "Search Alcovia program FAQs using natural-language keywords. Only the most "
            "recently updated version of duplicate policy questions is returned so outdated "
            "rules are not surfaced. Internal FAQs are visible only to coaches, never to teens "
            "or parents. Returns an empty list if no FAQ matches the query. "
            "Errors: forbidden (unrecognized caller), invalid_request (missing or blank query)."
        ),
        input_schema={
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Search question or keywords, e.g. 'how long is a mentor session'.",
                }
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        handler=_handle_search_faqs,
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
