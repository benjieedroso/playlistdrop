"""API exception helpers shared by the downloader app."""

from __future__ import annotations

from typing import Any

from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler


class ApiError(APIException):
    """An error with a human-friendly message and a stable machine code."""

    status_code = 400
    default_detail = "Something went wrong."
    default_code = "api_error"

    def __init__(
        self,
        detail: str | None = None,
        code: str | None = None,
        status_code: int | None = None,
    ) -> None:
        self.error_code = code or self.default_code
        if status_code is not None:
            self.status_code = status_code
        super().__init__(detail=detail or self.default_detail, code=self.error_code)


class PlaylistError(Exception):
    """Raised by the Spotify service; translated into an ApiError by views."""

    def __init__(self, message: str, code: str = "playlist_error", status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code


def _first_error(value: Any) -> str | None:
    if isinstance(value, dict):
        for item in value.values():
            found = _first_error(item)
            if found:
                return found
        return None
    if isinstance(value, (list, tuple)):
        for item in value:
            found = _first_error(item)
            if found:
                return found
        return None
    if value is None:
        return None
    return str(value)


def api_exception_handler(exc, context):
    """Return consistent ``{detail, code}`` payloads for every API error."""

    response = exception_handler(exc, context)
    if response is None:
        return None

    if isinstance(exc, ApiError):
        response.data = {
            "detail": str(exc.detail),
            "code": exc.error_code,
        }
        return response

    if isinstance(response.data, dict) and "detail" not in response.data:
        detail = _first_error(response.data) or "The request was invalid."
        response.data = {
            "detail": detail,
            "code": getattr(exc, "default_code", "invalid_request"),
            "errors": response.data,
        }
    return response
