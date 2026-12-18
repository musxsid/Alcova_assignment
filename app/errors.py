"""Shared error type and HTTP status mapping for the assignment envelope."""

from __future__ import annotations

ERROR_STATUS_CODES = {
    "forbidden": 403,
    "not_found": 404,
    "invalid_request": 400,
    "needs_clarification": 400,
}


class ToolError(Exception):
    """Domain or validation error serialized using the assignment error envelope."""

    def __init__(self, code: str, message: str) -> None:
        if code not in ERROR_STATUS_CODES:
            raise ValueError(f"Unsupported error code: {code}")
        super().__init__(message)
        self.code = code
        self.message = message

    @property
    def status_code(self) -> int:
        return ERROR_STATUS_CODES[self.code]
