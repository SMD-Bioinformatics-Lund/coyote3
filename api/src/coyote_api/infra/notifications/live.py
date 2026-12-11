# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Share committed MongoDB changes among this API process's authenticated inbox streams."""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from threading import Event, Thread
from typing import Any

from coyote.application.notifications.activity import ActivityNotificationService
from pymongo.change_stream import ChangeStream

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class _Listener:
    username: str
    clinical: bool
    wake: asyncio.Event = field(default_factory=asyncio.Event)
    pending: set[str] = field(default_factory=set)


class NotificationFeed:
    """Own one watcher per source, independent of the number of browser tabs."""

    def __init__(self, service_factory: Callable[[], ActivityNotificationService]) -> None:
        self._service_factory = service_factory
        self._listeners: set[_Listener] = set()
        self._clinical_online = False
        self._stop = Event()
        self._threads: list[Thread] = []

    def _signal(self, recipients: set[str] | None = None, kind: str = "changed") -> None:
        """Wake each eligible stream once per signal kind, without exposing event contents."""
        for listener in self._listeners:
            if kind != "changed" and not listener.clinical:
                continue
            if recipients is None or listener.username in recipients:
                listener.pending.add(kind)
                listener.wake.set()

    def _clinical_connection(self, online: bool) -> None:
        if self._clinical_online == online:
            return
        self._clinical_online = online
        self._signal(kind="clinical-status")

    def _watch(
        self,
        source: str,
        open_cursor: Callable[[], ChangeStream[dict[str, Any]]],
        service: ActivityNotificationService,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        """Consume committed changes. Scheduled delivery reconciles gaps after outages."""
        delay = 1
        scheduled = Event()

        def dispatch_clinical() -> None:
            scheduled.clear()
            self._signal(kind="clinical")

        def signal_commit() -> None:
            # A large import can commit thousands of writes at once. Schedule at
            # most one loop callback per batch, including a final trailing change.
            if not scheduled.is_set():
                scheduled.set()
                loop.call_soon_threadsafe(loop.call_later, 0.1, dispatch_clinical)

        while not self._stop.is_set():
            try:
                with open_cursor() as cursor:
                    last_transaction = None
                    if source == "clinical":
                        loop.call_soon_threadsafe(self._clinical_connection, True)
                    elif source == "release":
                        signal_commit()
                    if source == "inbox":
                        loop.call_soon_threadsafe(self._signal, None)
                    while cursor.alive and not self._stop.is_set():
                        change = cursor.try_next()
                        delay = 1
                        if change is None:
                            continue
                        if source == "clinical":
                            # Independent shard changes can share a cluster timestamp.
                            # Only collapse consecutive writes from the same transaction.
                            transaction = (change.get("lsid"), change.get("txnNumber"))
                            if None in transaction or transaction != last_transaction:
                                signal_commit()
                            last_transaction = transaction
                        elif source == "inbox":
                            recipients = (
                                None
                                if change.get("audience") == "all"
                                else set(change.get("recipients") or [])
                            )
                            loop.call_soon_threadsafe(self._signal, recipients)
                        else:
                            document = change["document"]
                            if source == "release":
                                signal_commit()
                                document = service.activity.release_event(document)
                            service.deliver_event(document)
            except Exception as exc:
                logger.warning(
                    "Notification watcher %s interrupted (%s)", source, type(exc).__name__
                )
            if source == "clinical":
                loop.call_soon_threadsafe(self._clinical_connection, False)
            self._stop.wait(delay)
            delay = min(30, delay * 2)

    def start(self) -> None:
        """Subscribe once per API process so committed activity is handled between browser visits."""
        loop = asyncio.get_running_loop()
        if not self._threads:
            service = self._service_factory()
            for name, open_cursor in service.activity.live_sources(service.environment).items():
                thread = Thread(
                    target=self._watch,
                    args=(name, open_cursor, service, loop),
                    name=f"notification-{name}",
                    daemon=True,
                )
                thread.start()
                self._threads.append(thread)

    async def events(self, username: str, *, clinical: bool = False) -> AsyncIterator[str]:
        """Send content-free refresh signals. Reconnect periodically to recheck authentication."""
        self.start()
        loop = asyncio.get_running_loop()
        listener = _Listener(username.strip().lower(), clinical)
        self._listeners.add(listener)
        deadline = loop.time() + 120
        try:
            yield "retry: 1000\nevent: ready\ndata: {}\n\n"
            if clinical:
                listener.pending.add("clinical-status")
                listener.wake.set()
            while (remaining := deadline - loop.time()) > 0 and not self._stop.is_set():
                try:
                    await asyncio.wait_for(listener.wake.wait(), timeout=min(15, remaining))
                except TimeoutError:
                    yield ": heartbeat\n\n"
                else:
                    listener.wake.clear()
                    pending, listener.pending = listener.pending, set()
                    for kind in sorted(pending):
                        if kind == "clinical-status":
                            kind = "clinical-ready" if self._clinical_online else "clinical-offline"
                        yield f"event: {kind}\ndata: {{}}\n\n"
        finally:
            self._listeners.discard(listener)

    async def close(self) -> None:
        """Finish outstanding reads before the runtime closes its MongoDB clients."""
        self._stop.set()
        self._signal(None)
        await asyncio.gather(*(asyncio.to_thread(thread.join) for thread in self._threads))
