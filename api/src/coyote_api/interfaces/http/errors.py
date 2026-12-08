# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Consistent public errors without exposing infrastructure exception details."""

from collections.abc import Mapping
from uuid import uuid4

from coyote.application.operations import error_payload, public_http_error
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException


def error_response(
    request: Request,
    status: int,
    error: str | None = None,
    *,
    details: object = None,
    category: str | None = None,
    hint: str | None = None,
    headers: Mapping[str, str] | None = None,
    module: str | None = None,
) -> JSONResponse:
    """Build an error with safe diagnostics, a stable status code and support reference.

    Args:
        request: Request carrying the correlation ID and authenticated context.
        status: HTTP error status; this helper does not select endpoint semantics.
        error: Safe client-facing explanation for 4xx responses.
        details: Field issues or business-rule detail for 4xx responses.
        category: Optional existing application category.
        hint: Optional recovery action for 4xx responses.
        headers: Protocol headers to preserve, such as Allow or Retry-After.
        module: Optional disabled application-module identifier.

    Returns:
        JSON response with no-store caching and filtered public diagnostics.
    """
    identity = getattr(request.state, "request_id", None) or str(uuid4())
    request.state.request_id = identity
    payload = error_payload(
        status,
        identity,
        error=error,
        details=details,
        category=category,
        hint=hint,
        read_only=request.scope.get("method") in {"GET", "HEAD", "OPTIONS"},
    )
    route = request.scope.get("route")
    if route and getattr(route, "name", None):
        # Both values come from the registered handler, never the incoming URL.
        payload["operation"] = (
            getattr(route, "summary", None) or route.name.replace("_", " ").capitalize()
        )
    if module is not None:
        payload["module"] = module
    response_headers = dict(headers or {})
    if status == 401 and not any(key.lower() == "www-authenticate" for key in response_headers):
        response_headers["WWW-Authenticate"] = "Bearer"
    response_headers.update({"X-Request-ID": identity, "Cache-Control": "no-store"})
    return JSONResponse(status_code=status, content=payload, headers=response_headers)


async def http_exception_handler(request: Request, exc: HTTPException) -> JSONResponse:
    """Preserve intentional HTTP errors and protocol headers, including undefined statuses."""
    failure = public_http_error(exc.status_code, exc.detail)
    return error_response(
        request,
        exc.status_code,
        failure.message,
        details=failure.details,
        category=failure.category,
        hint=failure.hint,
        headers=exc.headers,
        module=exc.detail.get("module") if isinstance(exc.detail, dict) else None,
    )
