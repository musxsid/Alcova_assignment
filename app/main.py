"""FastAPI HTTP service exposing the Alcovia assistant tool layer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.errors import ToolError
from app.store import AppStore
from app.tools import dispatch_tool, list_tool_specs

ALLOWED_REQUEST_KEYS = {"caller_id", "role", "args"}


def ok_response(data: dict[str, Any], status_code: int = 200) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"ok": True, "data": data})


def error_response(code: str, message: str, status_code: int) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"ok": False, "error": {"code": code, "message": message}},
    )


def _parse_tool_envelope(raw_body: Any) -> tuple[str, str, dict[str, Any]]:
    if not isinstance(raw_body, dict):
        raise ToolError("invalid_request", "Request body must be a JSON object.")

    extra_keys = set(raw_body) - ALLOWED_REQUEST_KEYS
    if extra_keys:
        names = ", ".join(sorted(extra_keys))
        raise ToolError(
            "invalid_request",
            f"Unexpected top-level field(s): {names}. Expected caller_id, role, and args.",
        )

    caller_id = raw_body.get("caller_id")
    if not isinstance(caller_id, str) or not caller_id.strip():
        raise ToolError("invalid_request", "caller_id must be a non-empty string.")

    role = raw_body.get("role")
    if not isinstance(role, str) or not role.strip():
        raise ToolError(
            "invalid_request",
            "role must be one of: teen, parent, coach.",
        )

    args = raw_body.get("args", {})
    if not isinstance(args, dict):
        raise ToolError("invalid_request", "args must be a JSON object.")

    return caller_id.strip(), role.strip(), args


def create_app(
    data_dir: Path | None = None,
    log_path: Path | None = None,
) -> FastAPI:
    app = FastAPI(title="Alcovia Tool Layer", version="1.0.0")
    app.state.store = AppStore(data_dir=data_dir, log_path=log_path)

    @app.exception_handler(ToolError)
    async def handle_tool_error(_request: Request, exc: ToolError) -> JSONResponse:
        return error_response(exc.code, exc.message, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, _exc: RequestValidationError
    ) -> JSONResponse:
        return error_response(
            "invalid_request",
            "Request body failed validation. Expected caller_id, role, and args.",
            400,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        _request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = "not_found" if exc.status_code == 404 else "invalid_request"
        message = str(exc.detail) if exc.detail else "Request could not be processed."
        return error_response(code, message, exc.status_code)

    @app.get("/tools")
    async def get_tools() -> JSONResponse:
        return ok_response({"tools": list_tool_specs()})

    @app.post("/reset")
    async def reset_state(request: Request) -> JSONResponse:
        request.app.state.store.reset()
        return ok_response({"reset": True})

    @app.post("/tools/{tool_name}")
    async def call_tool(tool_name: str, request: Request) -> JSONResponse:
        try:
            raw_body = await request.json()
        except (json.JSONDecodeError, ValueError) as exc:
            raise ToolError("invalid_request", "Request body must be valid JSON.") from exc

        caller_id, role, args = _parse_tool_envelope(raw_body)
        data = dispatch_tool(
            request.app.state.store,
            tool_name,
            caller_id,
            role,
            args,
        )
        return ok_response(data)

    return app


app = create_app()
