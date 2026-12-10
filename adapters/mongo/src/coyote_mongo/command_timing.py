# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Opt-in timing samples for application database commands."""

import logging
from random import random

from coyote.application.common.execution_context import current_operation_audit, current_task_audit
from pymongo import monitoring

logger = logging.getLogger("coyote.mongo.performance")
_COMMANDS = frozenset(
    {
        "find",
        "getMore",
        "aggregate",
        "count",
        "distinct",
        "insert",
        "update",
        "delete",
        "findAndModify",
        "commitTransaction",
        "abortTransaction",
        "createIndexes",
        "bulkWrite",
    }
)


class CommandTiming(monitoring.CommandListener):
    """Sample completed data commands without reading command bodies, replies or errors."""

    def __init__(self, rate: float):
        self.rate = rate

    def started(self, event: monitoring.CommandStartedEvent) -> None:
        pass

    def succeeded(self, event: monitoring.CommandSucceededEvent) -> None:
        self._record(event, "success")

    def failed(self, event: monitoring.CommandFailedEvent) -> None:
        self._record(event, "failure")

    def _record(self, event, outcome: str) -> None:
        if event.command_name not in _COMMANDS or random() >= self.rate:
            return
        operation = current_operation_audit.get() or {}
        task = current_task_audit.get() or {}
        logger.info(
            "mongo_command command=%s operation=%s task=%s outcome=%s duration_us=%d",
            event.command_name,
            operation.get("operation", "unattributed"),
            task.get("name", "none"),
            outcome,
            event.duration_micros,
        )
