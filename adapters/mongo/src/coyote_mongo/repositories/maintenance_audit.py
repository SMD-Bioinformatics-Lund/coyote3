# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Durable intent and outcome receipts for MongoDB operations outside transactions."""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal
from uuid import uuid4

from pymongo.errors import PyMongoError

from coyote_mongo.config.settings import AuditContext
from coyote_mongo.repositories.audit_outbox import enqueue_maintenance_receipt


@contextmanager
def audit_maintenance(
    database: Any, *, context: AuditContext, operation: str, resource: str
) -> Iterator[None]:
    """Journal a namespace operation that MongoDB cannot include in a transaction.

    The intent must commit before the operation starts. The outcome is a separate
    receipt, sharing the operation ID. An intent without an outcome requires
    inspection; it never establishes success or automatic rollback. Exceptions
    record only their type, not potentially sensitive driver diagnostics.
    """
    # A standalone would acknowledge w=majority with just its local journal.
    # Keep the existing deployment requirement even for a single-document receipt.
    topology = database.client.admin.command("hello")
    if not topology.get("setName") and topology.get("msg") != "isdbgrid":
        raise RuntimeError("Maintenance audit requires a MongoDB replica set or sharded cluster")
    operation_id = str(uuid4())

    def receipt(phase: Literal["started", "completed", "failed"], error: str | None = None) -> None:
        try:
            enqueue_maintenance_receipt(
                database,
                context=context,
                operation=operation,
                resource=resource,
                operation_id=operation_id,
                phase=phase,
                error=error,
            )
        except PyMongoError as exc:
            state = {
                "started": "The operation did not start.",
                "completed": "The operation finished. Inspect the target state before retrying.",
                "failed": "The operation raised an error. Inspect the target state before retrying.",
            }[phase]
            exc.add_note(
                f"Audit receipt maintenance.{phase} was not acknowledged for {operation} "
                f"(operation ID {operation_id}). {state}"
            )
            raise

    receipt("started")
    try:
        yield
    except Exception as exc:
        receipt("failed", type(exc).__name__)
        raise
    else:
        receipt("completed")
