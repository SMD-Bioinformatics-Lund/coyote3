# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Distributed token-bucket rate limiting backed by the runtime Redis service."""

from __future__ import annotations

from typing import Protocol


class QuotaBackend(Protocol):
    """Atomically admit a request or report the delay until another token is available."""

    def take_token(self, key: str, *, capacity: int, window_seconds: int) -> tuple[bool, int]: ...


class RedisRateLimiter:
    """Apply one token-bucket quota consistently across all API workers."""

    def __init__(self, *, backend: QuotaBackend, limit: int, window_seconds: int) -> None:
        """Configure a counter backend and token-bucket quota.

        Args:
            backend: Backend implementing atomic ``take_token`` calls.
            limit: Allowed requests per window, clamped to at least one.
            window_seconds: Window duration in seconds, clamped to at least one.
        """
        self.backend = backend
        self.limit = max(int(limit), 1)
        self.window_seconds = max(int(window_seconds), 1)

    def check(self, key: str, *, limit: int | None = None) -> tuple[bool, int]:
        """Reserve one request and report the retry delay in whole seconds."""
        return self.backend.take_token(
            f"rate-limit:v2:{key}",
            capacity=self.limit if limit is None else max(1, limit),
            window_seconds=self.window_seconds,
        )
