"""Bound the bytes delivered to FastAPI parsers, including native ASGI clients."""

from fastapi import HTTPException, Request
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from coyote_api.app.middleware import _application_path
from coyote_api.interfaces.http.errors import error_response

_INGEST_PATHS = frozenset(
    f"/api/v1/internal/ingest/{suffix}"
    for suffix in (
        "sample-bundle",
        "sample-bundle/upload",
        "sample-bundle/async",
        "sample-bundle/upload/async",
        "collection",
        "collection/async",
        "collection/upload",
        "collection/bulk",
        "collection/bulk/async",
    )
)


class RequestBodyLimit:
    """Reject oversized requests before parsing and bound reads when length is unknown."""

    def __init__(self, app: ASGIApp, *, ordinary: int, ingest: int) -> None:
        self.app = app
        self.ordinary = ordinary
        self.ingest = ingest

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        request = Request(scope)
        limit = self.ingest if _application_path(request) in _INGEST_PATHS else self.ordinary
        declared = request.headers.getlist("content-length")
        if declared:
            try:
                if len(declared) != 1 or not declared[0].isascii() or not declared[0].isdigit():
                    raise ValueError
                length = int(declared[0])
            except ValueError:
                await error_response(request, 400, "Invalid Content-Length")(scope, receive, send)
                return
            if length > limit:
                await error_response(request, 413, "Request body exceeds the configured limit")(
                    scope, receive, send
                )
                return
        consumed = 0

        async def limited_receive() -> Message:
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                if consumed > limit:
                    raise HTTPException(413, "Request body exceeds the configured limit")
            return message

        await self.app(scope, limited_receive, send)
