from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.errors import ApiError, ERRORS
from app.core.logging import log, request_id_var

logger = logging.getLogger("raven.errors")


def envelope(code: str, message: str, retryable: bool, status: int, headers: dict[str, str] | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, headers=headers,
                        content={"error": {"code": code, "message": message, "request_id": request_id_var.get(), "retryable": retryable}})


_FIELDS = {"email": "email address", "password": "password", "url": "GitHub link", "message": "question", "code": "code", "token": "link", "base": "base reference"}


def friendly_validation(errors: list) -> str:
    """Plain sentences for people; submitted values are never echoed and internal type names are not shown."""
    out: list[str] = []
    for e in errors[:4]:
        loc = [str(p) for p in e.get("loc", ()) if p not in ("body", "query", "path")]
        name = loc[-1] if loc else ""
        label, kind = _FIELDS.get(name, name.replace("_", " ") or "request"), str(e.get("type", ""))
        if kind == "json_invalid":
            msg = "The request body is not valid JSON."
        elif "path" in e.get("loc", ()):
            msg = "That link does not point to anything Raven knows."
        elif kind in ("missing", "string_too_short"):
            msg = f"Enter your {label}." if name in ("email", "password", "code") else f"Enter a {label}."
        elif kind == "string_too_long":
            msg = f"The {label} is too long."
        elif kind == "extra_forbidden":
            msg = f"Unexpected field: {name}."
        else:
            msg = f"Check the {label}: it is not valid."
        if msg not in out:
            out.append(msg)
    return " ".join(out) or "The request was not valid."


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, exc: ApiError) -> JSONResponse:
        return envelope(exc.code, exc.message, exc.retryable, exc.status, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # never echo submitted values
        return envelope("VALIDATION_ERROR", friendly_validation(exc.errors()), False, 422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "NOT_FOUND", 401: "UNAUTHENTICATED", 403: "FORBIDDEN", 405: "VALIDATION_ERROR"}.get(exc.status_code, "INTERNAL_ERROR")
        meta = ERRORS[code]
        return envelope(code, "Not found." if exc.status_code == 404 else meta.message, meta.retryable, exc.status_code)

    @app.exception_handler(DataError)
    async def _data(request: Request, exc: DataError) -> JSONResponse:
        if "NUL" in str(exc.orig):  # PostgreSQL cannot store U+0000; this is bad input, not a server fault
            return envelope("VALIDATION_ERROR", "The request contains a character that is not allowed.", False, 422)
        return await _unhandled(request, exc)

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        # runs outside RequestContextMiddleware, so the request id and basic security headers are set here
        rid = getattr(request.state, "request_id", None)
        log(logger, "unhandled_exception", logging.ERROR, error_type=type(exc).__name__, failed_request_id=rid)
        meta = ERRORS["INTERNAL_ERROR"]
        headers = {"x-content-type-options": "nosniff", "cache-control": "no-store", **({"x-request-id": rid} if rid else {})}
        return JSONResponse(status_code=500, headers=headers, content={"error": {"code": meta.code, "message": meta.message, "request_id": rid, "retryable": meta.retryable}})
