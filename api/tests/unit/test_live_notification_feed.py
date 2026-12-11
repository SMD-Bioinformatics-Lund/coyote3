"""Exercise browser fan-out and watcher shutdown with a synthetic change cursor."""

import asyncio
from contextlib import contextmanager
from queue import Empty, Queue
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from coyote_api.infra.notifications.live import NotificationFeed


@pytest.mark.asyncio
async def test_selected_and_broadcast_changes_wake_only_their_addressed_browsers():
    changes = Queue()
    connected = Event()
    closed = Event()

    class Cursor:
        alive = True

        def try_next(self):
            try:
                return changes.get(timeout=0.05)
            except Empty:
                return None

    @contextmanager
    def watch():
        assert connected.wait(2)
        try:
            yield Cursor()
        finally:
            closed.set()

    factory = Mock(
        return_value=SimpleNamespace(
            environment="staging",
            activity=Mock(live_sources=Mock(return_value={"inbox": watch})),
        )
    )
    feed = NotificationFeed(factory)
    feed.start()
    factory.assert_called_once()
    alice = feed.events("Alice")
    bob = feed.events("bob")

    async def receive(stream):
        return await asyncio.wait_for(anext(stream), 2)

    try:
        assert "event: ready" in await receive(alice)
        assert "event: ready" in await receive(bob)
        factory.assert_called_once()
        connected.set()
        await asyncio.gather(receive(alice), receive(bob))  # Watch subscription catch-up.
        waiting_bob = asyncio.create_task(receive(bob))
        changes.put({"audience": "selected", "recipients": ["alice"], "title": "Private text"})
        assert await receive(alice) == "event: changed\ndata: {}\n\n"
        assert not waiting_bob.done()
        changes.put({"audience": "all"})
        assert await waiting_bob == "event: changed\ndata: {}\n\n"
        assert "changed" in await receive(alice)
    finally:
        await feed.close()
        await alice.aclose()
        await bob.aclose()
    assert closed.is_set()


@pytest.mark.asyncio
async def test_clinical_commits_wake_only_clinical_readers_and_reconnect_catches_up():
    changes = Queue()
    available = Event()
    failed = object()

    class Cursor:
        alive = True

        def try_next(self):
            try:
                change = changes.get(timeout=0.05)
            except Empty:
                return None
            if change is failed:
                raise ConnectionError("synthetic disconnect")
            return change

    @contextmanager
    def watch():
        assert available.wait(2)
        yield Cursor()

    service = SimpleNamespace(
        environment="test", activity=Mock(live_sources=lambda _: {"clinical": watch})
    )
    feed = NotificationFeed(lambda: service)
    reader = feed.events("reader", clinical=True)
    inbox = feed.events("inbox")

    async def receive(stream):
        return await asyncio.wait_for(anext(stream), 3)

    try:
        assert "event: ready" in await receive(reader)
        assert "event: ready" in await receive(inbox)
        assert await receive(reader) == "event: clinical-offline\ndata: {}\n\n"
        available.set()
        assert await receive(reader) == "event: clinical-ready\ndata: {}\n\n"
        inbox_event = asyncio.create_task(receive(inbox))
        for _ in range(10):
            changes.put(
                {"lsid": {"id": "test"}, "txnNumber": 1, "fullDocument": {"private": "synthetic"}}
            )
        assert await receive(reader) == "event: clinical\ndata: {}\n\n"
        # A separate transaction must still wake the reader, even at the same clock time.
        changes.put({"lsid": {"id": "another"}, "txnNumber": 1})
        assert await receive(reader) == "event: clinical\ndata: {}\n\n"
        changes.put(failed)
        assert await receive(reader) == "event: clinical-offline\ndata: {}\n\n"
        assert await receive(reader) == "event: clinical-ready\ndata: {}\n\n"
        feed._signal({"inbox"})
        assert await inbox_event == "event: changed\ndata: {}\n\n"
    finally:
        available.set()
        await feed.close()
        await reader.aclose()
        await inbox.aclose()
