# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Execution-scoped actor and correlation context shared by application entry points."""

from __future__ import annotations

from contextvars import ContextVar, Token
from typing import Any

_current_user: ContextVar[Any | None] = ContextVar("api_current_user", default=None)
_current_request_id: ContextVar[str | None] = ContextVar("api_current_request_id", default=None)


def set_current_user(user: Any) -> Token[Any]:
    """Bind the current authenticated user to this execution context."""
    return _current_user.set(user)


def reset_current_user(token: Token[Any]) -> None:
    """Reset the current authenticated user context."""
    try:
        _current_user.reset(token)
    except ValueError:
        _current_user.set(None)


def current_user() -> Any | None:
    """Return the current authenticated user, when one is bound."""
    return _current_user.get()


def current_username(default: str = "api") -> str:
    """Return the current username with a safe fallback."""
    user = current_user()
    username = getattr(user, "username", None) if user is not None else None
    return str(username) if username else default


def current_user_is_superuser() -> bool:
    """Return whether the current user has unrestricted superuser scope."""
    user = current_user()
    is_superuser = getattr(user, "is_superuser", None) if user is not None else None
    return bool(is_superuser)


def set_current_request_id(request_id: str | None) -> Token[str | None]:
    """Bind the current request id to this execution context."""
    return _current_request_id.set(request_id)


def reset_current_request_id(token: Token[str | None]) -> None:
    """Reset the current request id context."""
    try:
        _current_request_id.reset(token)
    except ValueError:
        _current_request_id.set(None)


def current_request_id(default: str = "-") -> str:
    """Return the current request id with a safe fallback."""
    request_id = _current_request_id.get()
    return str(request_id) if request_id else default


# Each worker invocation has its own context, including nested eager tasks.
current_operation_audit: ContextVar[dict[str, str] | None] = ContextVar(
    "audit_operation", default=None
)
current_task_audit: ContextVar[dict[str, str] | None] = ContextVar("audit_task", default=None)


def audit_origin(
    request_id: str | None, provider: Any, *, authenticated: bool
) -> tuple[str, dict[str, Any]]:
    """Describe the executing principal and causal identifiers available at entry."""
    task = current_task_audit.get() or {}
    providers = [provider] if isinstance(provider, str) else provider or []
    if task:
        kind = "worker"
    elif "service_token" in providers or "internal" in providers:
        kind = "service"
    elif authenticated:
        kind = "human"
    else:
        kind = "unknown"
    request_id = request_id or current_request_id("") or None
    return kind, {
        **(current_operation_audit.get() or {}),
        "request_id": request_id,
        "correlation_id": task.get("root_id") or request_id or task.get("id"),
        "causation_id": task.get("parent_id") or request_id,
        **({"task_id": task["id"], "task_name": task["name"]} if task else {}),
    }
