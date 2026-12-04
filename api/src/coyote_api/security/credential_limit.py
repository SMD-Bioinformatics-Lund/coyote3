# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Admission control for login and recovery before verification or mail delivery."""

import hmac
import logging
from asyncio import sleep
from collections.abc import AsyncIterator
from time import monotonic

from coyote.contracts.auth import ApiPasswordResetConfirmRequest
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from coyote_api.app.runtime_state import app as runtime_app
from coyote_api.config.factory_defaults import api_default
from coyote_api.contracts.auth import ApiAuthLoginRequest, ApiPasswordResetRequest
from coyote_api.security.audit_events import request_ip

logger = logging.getLogger(__name__)


def _reserve(request: Request, operation: str, identity: str) -> None:
    config = runtime_app.config
    if config.get("TESTING") and not config.get("API_RATE_LIMIT_ENABLED"):
        return
    # Buckets are bounded and deployment-keyed. A collision shares a quota.
    ip = request_ip(request)
    try:
        secret = config.get("SECRET_KEY")
        if not secret:
            raise RuntimeError("Credential throttling requires SECRET_KEY")
        keys = [
            hmac.digest(secret.encode(), value.encode(), "sha256")[:3].hex()
            for value in (ip, identity, ip + "\0" + identity)
        ]

        def setting(key: str) -> int:
            return int(config.get(key, api_default("runtime." + key, int)))

        limits = [
            setting("AUTH_IP_BURST"),
            setting("AUTH_ACCOUNT_BURST"),
            setting("AUTH_PAIR_BURST"),
        ]
        delay, first, epochs = runtime_app.cache.reserve_credentials(
            operation,
            keys,
            limits=limits,
            window=setting("AUTH_WINDOW_SECONDS"),
        )
        if operation == "login" and not delay:
            request.state.login_reservation = (keys, epochs, limits)
    except Exception:
        logger.error("credential_throttle_unavailable", extra={"operation": operation})
        raise HTTPException(
            503, "Authentication temporarily unavailable", headers={"Retry-After": "5"}
        ) from None
    if delay:
        request.state.credential_throttled = True
        if first:
            from coyote_api.security.audit_events import emit_access_event

            emit_access_event(
                status="denied",
                reason="Credential verification throttled",
                request=request,
                extra={"operation": operation},
            )
            logger.warning("credential_throttled", extra={"operation": operation})
        raise HTTPException(429, "Too many requests", headers={"Retry-After": str(delay)})


def complete_login(request: Request) -> None:
    """Credit a successful verification once. Cache failure conservatively retains its charge."""
    reservation = getattr(request.state, "login_reservation", None)
    if reservation is not None:
        del request.state.login_reservation
        try:
            runtime_app.cache.complete_login(*reservation)
        except Exception:
            logger.warning("login_quota_refund_unavailable")


async def login_limit(payload: ApiAuthLoginRequest, request: Request) -> AsyncIterator[None]:
    """Reserve shared budgets and give credential denials a minimum response time."""
    started = monotonic()
    await run_in_threadpool(_reserve, request, "login", payload.username.strip().lower())
    try:
        yield
    except HTTPException as error:
        if error.status_code == 401:
            floor_ms = int(
                runtime_app.config.get(
                    "AUTH_FAILURE_FLOOR_MS", api_default("runtime.AUTH_FAILURE_FLOOR_MS", int)
                )
            )
            remaining = floor_ms / 1000 - (monotonic() - started)
            if remaining > 0:
                await sleep(remaining)
        raise


def password_change_limit(request: Request) -> None:
    """Budget current-password checks against the authenticated session identity."""
    user = getattr(request.state, "authenticated_user", None)
    if user is None:
        raise HTTPException(401, "Login required")
    _reserve(request, "password-change", user.username.strip().lower())


def recovery_limit(payload: ApiPasswordResetRequest, request: Request) -> None:
    _reserve(request, "recovery", payload.username.strip().lower())


def reset_limit(payload: ApiPasswordResetConfirmRequest, request: Request) -> None:
    _reserve(request, "reset", payload.token)
