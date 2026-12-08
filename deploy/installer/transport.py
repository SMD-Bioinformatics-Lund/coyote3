# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Narrow HTTP session helpers for application administration commands."""

import os
from typing import Any

import httpx
from coyote.application.errors import response_failure
from coyote_api.config.security import get_api_session_cookie_name


def api_client(
    base_url: str, *, timeout: float = 30.0, transport: httpx.BaseTransport | None = None
) -> httpx.Client:
    """Create a TLS-verified transport preserving an optional deployment prefix.

    Args:
        base_url: HTTP(S) application origin and optional mount prefix.
        timeout: Request timeout in seconds.
        transport: Explicit transport for synthetic tests, or the normal HTTP transport.

    Returns:
        Unauthenticated client to close with a context manager.

    Raises:
        ValueError: The URL contains credentials, query, fragment or invalid characters.
    """
    try:
        url = httpx.URL(base_url)
        if (
            not base_url
            or any(character.isspace() or ord(character) < 32 for character in base_url)
            or url.scheme not in {"http", "https"}
            or not url.host
            or url.userinfo
            or url.query
            or url.fragment
        ):
            raise ValueError
    except (ValueError, httpx.InvalidURL):
        raise ValueError(
            "Supply an HTTP(S) API URL without credentials, query or fragment"
        ) from None
    return httpx.Client(
        base_url=base_url.rstrip("/") + "/api/v1/",
        timeout=timeout,
        transport=transport,
        follow_redirects=False,
    )


def response_object(response: httpx.Response, *, operation: str, recovery: str) -> dict[str, Any]:
    """Reject HTTP errors and non-object responses without reflecting response bodies."""
    response.raise_for_status()
    try:
        result = response.json()
    except ValueError:
        raise ValueError(
            f"{operation}: the API returned an invalid JSON response. {recovery}"
        ) from None
    if not isinstance(result, dict):
        raise ValueError(f"{operation}: the API response must be an object. {recovery}")
    return result


def authenticate(
    client: httpx.Client, *, username: str, password: str, provider: str
) -> dict[str, Any]:
    """Create a session and use only the configured session cookie as its bearer token.

    Args:
        client: Application administration transport.
        username: Explicit account identity.
        password: Current password, retained only for this request.
        provider: Explicit configured authentication provider.

    Returns:
        Authenticated user fields from the session response.

    Raises:
        httpx.HTTPError: Authentication fails.
        ValueError: The response lacks its user or configured session cookie.
    """
    client.headers.pop("Authorization", None)
    client.cookies.clear()
    try:
        response = client.post(
            "auth/sessions", json={"username": username, "password": password, "provider": provider}
        )
        payload = response_object(
            response,
            operation="Administrator sign-in",
            recovery="Check the configured API URL and deployment prefix.",
        )
        user = payload.get("user")
        if not isinstance(user, dict):
            raise ValueError("API login response is missing the user record")
        cookie_name = get_api_session_cookie_name(os.environ)
        token = response.cookies.get(cookie_name)
        if not token:
            raise ValueError(
                f"API login response is missing the expected session cookie {cookie_name!r}. "
                "Set API_SESSION_COOKIE_NAME to the name configured on the target API."
            )
        client.headers["Authorization"] = f"Bearer {token}"
        return user
    finally:
        # Mutations use the bearer header, never incidental authentication cookies.
        client.cookies.clear()


def logout(client: httpx.Client) -> None:
    """Revoke the command's session and discard local authentication on any outcome."""
    try:
        if "Authorization" in client.headers:
            client.delete("auth/sessions/current").raise_for_status()
    finally:
        client.headers.pop("Authorization", None)
        client.cookies.clear()


def maintenance_http_failure(error: httpx.HTTPError) -> str:
    """Explain which administration request failed without printing its URL or raw response."""
    try:
        path = error.request.url.path
    except RuntimeError:
        path = ""
    if path.endswith("/auth/sessions/current"):
        action = "Administrator sign-out"
    elif path.endswith("/auth/sessions"):
        action = "Administrator sign-in"
    elif path.endswith("/auth/password/change"):
        action = "Password change"
    else:
        action = "Bundled data maintenance"
    if isinstance(error, httpx.HTTPStatusError):
        response = error.response
        return response_failure(
            action,
            response.status_code,
            response.text,
            content_type=response.headers.get("Content-Type", ""),
            authentication=action
            in {"Administrator sign-in", "Administrator sign-out", "Password change"},
            reference=response.headers.get("X-Request-ID", ""),
            retry_after=response.headers.get("Retry-After", ""),
        )
    if isinstance(error, (httpx.ConnectError, httpx.ConnectTimeout, httpx.PoolTimeout)):
        return f"{action}: could not establish a connection. Check the API URL, TLS configuration and service availability."
    return f"{action}: no complete response was received. Check the operation status before resubmitting."
