# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Required MongoDB transaction boundaries for related document mutations."""

from collections.abc import Callable
from contextvars import ContextVar
from typing import Any, TypeVar
from uuid import uuid4

from pymongo.client_session import ClientSession
from pymongo.mongo_client import MongoClient
from pymongo.read_concern import ReadConcern
from pymongo.read_preferences import ReadPreference
from pymongo.write_concern import WriteConcern

T = TypeVar("T")
transaction_reference: ContextVar[str | None] = ContextVar(
    "mongo_transaction_reference", default=None
)


def run_transaction(
    client: MongoClient[dict[str, Any]], operation: Callable[[ClientSession], T]
) -> T:
    """Commit a retryable database-only operation without falling back to plain writes.

    The driver may invoke the callback more than once. File, network, notification,
    and cache side effects must run after this function returns successfully.

    Args:
        client: Driver client owning every collection used by the callback.
        operation: Database-only callback receiving the transaction's active session.

    Returns:
        The callback result after a successful majority-acknowledged commit.
    """
    reference = uuid4().hex

    def execute(session: ClientSession) -> T:
        token = transaction_reference.set(reference)
        try:
            return operation(session)
        finally:
            transaction_reference.reset(token)

    with client.start_session() as session:
        return session.with_transaction(
            execute,
            read_concern=ReadConcern("snapshot"),
            write_concern=WriteConcern("majority", j=True),
            read_preference=ReadPreference.PRIMARY,
        )
