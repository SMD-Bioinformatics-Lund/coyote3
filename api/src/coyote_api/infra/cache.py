# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Unified Redis cache backend for API and UI runtimes."""

from __future__ import annotations

import logging
from typing import Any

import redis
from bson import json_util

from coyote_api.config.factory_defaults import api_default
from coyote_api.config.security import to_bool


class DisabledCacheBackend:
    """No-op cache backend used for an explicitly permitted Redis fallback."""

    def __init__(self, reason: str = "disabled"):
        """Record why caching is unavailable.

        Args:
            reason: Diagnostic label, defaulting to ``disabled``.
        """
        self.reason = reason

    def close(self) -> None:
        """No connections are owned by the disabled backend."""

    def get(self, _key: str) -> Any | None:
        """Return a cache miss without contacting a backend.

        Args:
            _key: Ignored cache key.

        Returns:
            Always ``None``.
        """
        return None

    def set(self, _key: str, _value: Any, timeout: int | None = None) -> bool:  # noqa: ARG002
        """Decline to store a value.

        Args:
            _key: Ignored cache key.
            _value: Ignored payload.
            timeout: Ignored expiration in seconds, including ``None``.

        Returns:
            Always ``False``.
        """
        return False

    def delete(self, _key: str) -> bool:
        """Report that no cached entry was deleted.

        Args:
            _key: Ignored cache key.

        Returns:
            Always ``False``.
        """
        return False

    def add(self, _key: str, _value: Any, timeout: int | None = None) -> bool:  # noqa: ARG002
        """Decline a conditional cache insertion.

        Args:
            _key: Ignored cache key.
            _value: Ignored payload.
            timeout: Ignored expiration in seconds, including ``None``.

        Returns:
            Always ``False``; no lock or entry is acquired.
        """
        return False

    def take_token(self, _key: str, *, capacity: int, window_seconds: int) -> tuple[bool, int]:
        """Reject distributed-counter use when Redis is unavailable."""
        raise RuntimeError("Redis is required for distributed rate limiting")


class RedisCacheBackend:
    """Redis-backed cache with non-executable MongoDB Extended JSON payloads."""

    def __init__(
        self,
        *,
        client: redis.Redis,
        key_prefix: str,
        default_timeout: int,
        logger: logging.Logger,
    ) -> None:
        """Bind a Redis client and namespace without opening a connection.

        Args:
            client: Redis client used for cache operations.
            key_prefix: Namespace with trailing colons removed before use.
            default_timeout: Default entry lifetime in seconds; nonpositive values
                disable expiration for ``set``.
            logger: Destination for cache diagnostics.
        """
        self._client = client
        self._key_prefix = key_prefix.rstrip(":")
        self._default_timeout = int(default_timeout)
        self._logger = logger

    def close(self) -> None:
        """Release this backend's client and connection pool."""
        self._client.close()

    def _key(self, key: str) -> str:
        """Prefix an entry name with the backend namespace.

        Args:
            key: Unqualified entry name.

        Returns:
            Namespace and entry name joined by a colon.
        """
        return f"{self._key_prefix}:{key}"

    def get(self, key: str) -> Any | None:
        """Read and decode a MongoDB Extended JSON cache entry.

        Args:
            key: Entry name within this backend's namespace.

        Returns:
            Decoded value, or ``None`` for a miss, read failure, or invalid payload.

        Notes:
            Read and decoding failures are logged rather than propagated.
        """
        cache_key = self._key(key)
        try:
            raw = self._client.get(cache_key)
        except Exception as exc:
            self._logger.warning("cache_get_error error_type=%s", type(exc).__name__)
            return None

        if raw is None:
            self._logger.debug("cache_get_miss")
            return None

        try:
            value = json_util.loads(raw)
        except Exception as exc:
            self._logger.warning("cache_deserialize_error error_type=%s", type(exc).__name__)
            return None

        self._logger.debug("cache_get_hit")
        return value

    def set(self, key: str, value: Any, timeout: int | None = None) -> bool:
        """Serialize and replace a namespaced cache entry.

        Args:
            key: Entry name within this backend's namespace.
            value: Payload serializable by BSON's Extended JSON encoder.
            timeout: Lifetime in seconds; ``None`` uses the configured default,
                and nonpositive values store without expiration.

        Returns:
            Whether serialization and the Redis write completed without error.

        Notes:
            Serialization and Redis failures are logged and return ``False``.
        """
        cache_key = self._key(key)
        ttl = self._default_timeout if timeout is None else int(timeout)

        try:
            payload = json_util.dumps(value).encode("utf-8")
            if ttl > 0:
                self._client.setex(cache_key, ttl, payload)
            else:
                self._client.set(cache_key, payload)
        except Exception as exc:
            self._logger.warning("cache_set_error error_type=%s", type(exc).__name__)
            return False

        self._logger.debug("cache_set ttl=%s", ttl)
        return True

    def delete(self, key: str) -> bool:
        """Remove a namespaced entry if present.

        Args:
            key: Entry name within this backend's namespace.

        Returns:
            Whether Redis deleted an entry; ``False`` also covers logged failures.
        """
        cache_key = self._key(key)
        try:
            return bool(self._client.delete(cache_key))
        except Exception as exc:
            self._logger.warning("cache_delete_error error_type=%s", type(exc).__name__)
            return False

    def add(self, key: str, value: Any, timeout: int | None = None) -> bool:
        """Store a value only when the key does not already exist."""
        cache_key = self._key(key)
        ttl = self._default_timeout if timeout is None else int(timeout)
        try:
            payload = json_util.dumps(value).encode("utf-8")
            return bool(self._client.set(cache_key, payload, nx=True, ex=max(ttl, 1)))
        except Exception as exc:
            self._logger.warning("cache_add_error error_type=%s", type(exc).__name__)
            return False

    def reserve_credentials(
        self, operation: str, buckets: list[str], *, limits: list[int], window: int
    ) -> tuple[int, bool, list[bytes]]:
        """Reserve verification work atomically across IP, identity and pair budgets.

        Redis time is shared by all workers. Refused requests never extend expiry.
        After a burst, admissions are spaced exponentially up to the window boundary.
        """
        if len(buckets) != 3 or len(limits) != 3 or min(*limits, window) < 1:
            raise ValueError("Invalid credential throttle configuration")
        keys = [self._key(f"{{auth-{operation}}}:{i}:{value}") for i, value in enumerate(buckets)]
        script = """
        local clock = redis.call('TIME')
        local epoch = clock[1] .. ':' .. clock[2]
        local now = tonumber(clock[1]) * 1000 + math.floor(tonumber(clock[2])/1000)
        local epochs = {}
        local window = tonumber(ARGV[4])
        local delay = 0
        local first = 0
        for i,key in ipairs(KEYS) do
            local until_at = tonumber(redis.call('HGET', key, 'next') or '0')
            if until_at > now then
                delay = math.max(delay, math.min(until_at-now, redis.call('PTTL', key)))
                if redis.call('HSETNX', key, 'reported', 1) == 1 then first = 1 end
            end
        end
        if delay > 0 then return {math.ceil(delay/1000), first, {}} end
        for i,key in ipairs(KEYS) do
            local count = redis.call('HINCRBY', key, 'count', 1)
            if count == 1 then
                redis.call('EXPIRE', key, window)
                redis.call('HSET', key, 'epoch', epoch)
            end
            epochs[i] = redis.call('HGET', key, 'epoch')
            local excess = count - tonumber(ARGV[i])
            if excess >= 0 then
                redis.call('HSET', key, 'next', now + 1000 * math.min(window, 2^math.min(30,excess)))
            end
        end
        return {0, 0, epochs}
        """
        delay, first, epochs = self._client.eval(script, 3, *keys, *limits, window)
        return int(delay), bool(first), epochs

    def complete_login(self, buckets: list[str], epochs: list[bytes], limits: list[int]) -> None:
        """Refund only the verified account and pair in their original windows.

        IP admissions always count. A successful concurrent request cannot erase the
        charge for another request or refund a later window after a slow directory bind.
        """
        script = """
        for i,key in ipairs(KEYS) do
            if redis.call('HGET', key, 'epoch') == ARGV[i] then
                local count = redis.call('HINCRBY', key, 'count', -1)
                if count == 0 then redis.call('DEL', key)
                elseif count < tonumber(ARGV[i+2]) then redis.call('HDEL', key, 'next') end
            end
        end
        return 1
        """
        keys = [self._key(f"{{auth-login}}:{i}:{buckets[i]}") for i in (1, 2)]
        self._client.eval(script, 2, *keys, *epochs[1:], *limits[1:])

    def take_token(self, key: str, *, capacity: int, window_seconds: int) -> tuple[bool, int]:
        """Reserve one request using Redis time and the bucket's next arrival time.

        A full bucket permits a burst of capacity requests. Each interval of
        window_seconds / capacity replenishes one slot. Denials never prolong expiry.
        """
        script = """
        local now_parts = redis.call('TIME')
        local now = tonumber(now_parts[1]) * 1000000 + tonumber(now_parts[2])
        local window = tonumber(ARGV[1]) * 1000000
        local interval = math.ceil(window / tonumber(ARGV[2]))
        local previous = tonumber(redis.call('GET', KEYS[1])) or now
        local arrival = math.max(now, previous) + interval
        local wait = arrival - now - interval * tonumber(ARGV[2])
        if wait > 0 then return {0, math.ceil(wait / 1000000)} end
        redis.call('SET', KEYS[1], string.format('%.0f', arrival),
                   'PX', math.max(1, math.ceil((arrival - now) / 1000)))
        return {1, 0}
        """
        allowed, retry = self._client.eval(script, 1, self._key(key), window_seconds, capacity)
        return bool(allowed), int(retry)


def create_cache_backend(
    *,
    config: dict[str, Any],
    logger: logging.Logger,
    namespace: str,
) -> RedisCacheBackend | DisabledCacheBackend:
    """Create a cache backend from runtime config."""
    redis_url = str(config.get("CACHE_REDIS_URL") or "").strip()
    cache_required = to_bool(
        config.get("CACHE_REQUIRED"), default=api_default("runtime.CACHE_REQUIRED", bool)
    )
    if not redis_url:
        msg = f"cache_backend_unavailable namespace={namespace} reason=missing_url"
        if cache_required:
            raise RuntimeError(msg)
        logger.warning("%s", msg)
        return DisabledCacheBackend(reason="missing_url")

    socket_connect_timeout = float(
        config.get(
            "CACHE_REDIS_CONNECT_TIMEOUT", api_default("runtime.CACHE_REDIS_CONNECT_TIMEOUT", float)
        )
    )
    socket_timeout = float(
        config.get(
            "CACHE_REDIS_SOCKET_TIMEOUT", api_default("runtime.CACHE_REDIS_SOCKET_TIMEOUT", float)
        )
    )
    key_prefix = str(config.get("CACHE_KEY_PREFIX", api_default("runtime.CACHE_KEY_PREFIX", str)))
    default_timeout = int(
        config.get("CACHE_DEFAULT_TIMEOUT", api_default("runtime.CACHE_DEFAULT_TIMEOUT", int))
    )
    full_prefix = f"{key_prefix}:{namespace}"

    client = None
    try:
        client = redis.Redis.from_url(
            redis_url,
            decode_responses=False,
            socket_connect_timeout=socket_connect_timeout,
            socket_timeout=socket_timeout,
            health_check_interval=30,
        )
        client.ping()
    except Exception as exc:
        if client is not None:
            client.close()
        if cache_required:
            raise RuntimeError(
                f"cache_backend_unavailable namespace={namespace} reason=connection_failed"
            ) from exc
        logger.warning(
            "cache_backend_unavailable namespace=%s error_type=%s",
            namespace,
            type(exc).__name__,
        )
        return DisabledCacheBackend(reason="unreachable")

    logger.info("cache_backend_ready namespace=%s", namespace)
    return RedisCacheBackend(
        client=client,
        key_prefix=full_prefix,
        default_timeout=default_timeout,
        logger=logger,
    )
