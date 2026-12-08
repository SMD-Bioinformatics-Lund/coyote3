# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Stream one synchronous ingest operation's logs and terminal response."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterator
from contextvars import copy_context
from datetime import datetime, timezone
from queue import Empty, Full, Queue
from threading import Event, Thread
from typing import Any
from uuid import uuid4

from coyote.application.common.request_context import current_request_context
from coyote.application.errors import diagnostic_line, error_payload, public_http_error
from coyote.domain.common.diagnostics import redact_diagnostics
from coyote.domain.exceptions import AppError
from fastapi import HTTPException
from fastapi.responses import JSONResponse, StreamingResponse


def stream_ingest(operation: Callable[[], Any]) -> StreamingResponse:
    """Send request-local log events followed by exactly one result or error.

    Only ingest loggers on the operation's thread are captured. Disconnecting
    stops log delivery, not database work; clients must not assume rollback.
    The bounded buffer drops excess log lines rather than blocking ingestion.
    Errors after response headers use an error event with the original status.
    """

    request_context = current_request_context()
    reference = request_context.request_id if request_context else uuid4().hex

    def events() -> Iterator[str]:
        """Run the operation while yielding newline-delimited JSON events."""
        queue: Queue[dict[str, Any]] = Queue(maxsize=256)
        disconnected = Event()

        class RequestLogs(logging.Handler):
            """Capture only messages emitted by this ingest thread."""

            def emit(self, record: logging.LogRecord) -> None:
                """Offer a formatted log without stalling database processing."""
                if record.thread != worker.ident or disconnected.is_set():
                    return
                try:
                    queue.put_nowait(
                        {
                            "event": "log",
                            "timestamp": datetime.fromtimestamp(
                                record.created, timezone.utc
                            ).isoformat(),
                            "level": record.levelname,
                            "logger": record.name,
                            "message": diagnostic_line(record.getMessage(), 1000),
                        }
                    )
                except Full:
                    pass

        def run() -> None:
            """Keep logging and response capture scoped to this invocation."""
            handler = RequestLogs()
            loggers = [
                logging.getLogger("coyote.application.ingest"),
                logging.getLogger("coyote_relay.api.routes"),
            ]
            for logger in loggers:
                logger.addHandler(handler)
            try:
                result = operation()
                if isinstance(result, JSONResponse):
                    body = json.loads(result.body)
                    if result.status_code >= 400:
                        body = body if isinstance(body, dict) else {}
                        identity = (
                            reference if request_context else body.get("request_id") or reference
                        )
                        if result.status_code >= 500:
                            body = error_payload(
                                result.status_code,
                                identity,
                                details=body.get("details"),
                                category=body.get("category"),
                            )
                        else:
                            body = {**redact_diagnostics(body), "request_id": identity}
                    terminal = {
                        "event": "error" if result.status_code >= 400 else "result",
                        "status_code": result.status_code,
                        "data": body,
                    }
                else:
                    terminal = {"event": "result", "data": result}
            except (HTTPException, AppError) as exc:
                failure = (
                    public_http_error(exc.status_code, exc.detail)
                    if isinstance(exc, HTTPException)
                    else exc
                )
                body = error_payload(
                    exc.status_code,
                    reference,
                    error=failure.message,
                    details=failure.details,
                    category=failure.category,
                    hint=failure.hint,
                )
                if exc.status_code < 500:
                    # Preserve the NDJSON detail field consumed by existing Relay clients.
                    body["detail"] = (
                        {
                            field: body[field]
                            for field in ("status", "error", "details", "category", "hint")
                        }
                        if isinstance(exc.detail, dict)
                        else body["details"] or body["error"]
                    )
                terminal = {
                    "event": "error",
                    "status_code": exc.status_code,
                    "data": body,
                }
            except Exception:
                logging.getLogger("coyote.application.ingest").exception(
                    "Ingest stream failed request_id=%s", reference
                )
                terminal = {
                    "event": "error",
                    "status_code": 500,
                    "data": error_payload(500, reference),
                }
            finally:
                for logger in loggers:
                    logger.removeHandler(handler)
                handler.close()
            while not disconnected.is_set():
                try:
                    queue.put(terminal, timeout=0.5)
                    break
                except Full:
                    continue

        context = copy_context()
        worker = Thread(target=lambda: context.run(run), name="ingest-stream", daemon=True)
        worker.start()
        try:
            while True:
                try:
                    event = queue.get(timeout=10)
                except Empty:
                    event = {"event": "heartbeat"}
                yield json.dumps(event) + "\n"
                if event["event"] in {"result", "error"}:
                    break
        finally:
            disconnected.set()

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
