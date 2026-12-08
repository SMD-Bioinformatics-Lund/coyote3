#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Add or repair selected bundled data through a running Coyote4 API; never deploy services."""

from __future__ import annotations

import argparse
import getpass
import os
import sys

import httpx
from coyote_api.contracts.deployment_data import (
    DeploymentDataModule,
    DeploymentDataRequest,
)

# The API package selects the mounted center before Core constants load its vocabulary.
# isort: split
from coyote.config.constants import AUTH_PROVIDER_LDAP, AUTH_PROVIDER_LOCAL

from deploy.installer.transport import (
    api_client,
    authenticate,
    logout,
    maintenance_http_failure,
    response_object,
)


def manage_data(
    *,
    api_url: str,
    modules: list[DeploymentDataModule],
    force: bool = False,
    username: str = "",
    provider: str = AUTH_PROVIDER_LOCAL,
) -> dict[str, str]:
    """Authenticate, complete first-login password setup, and maintain selected bundled modules.

    Args:
        api_url: Running API URL including any proxy prefix; TLS verification remains enabled.
        modules: Explicit identity, application or knowledgebase selections.
        force: Request repair of selected installation-owned records.
        username: Optional login hint; otherwise prompted interactively.
        provider: Explicit local or ldap authentication provider; defaults to local
            for the initial accounts. An email-shaped username does not imply LDAP.

    Returns:
        Per-catalog installation, repair or preservation statuses.

    Raises:
        PermissionError: No terminal is available or login did not issue a session.
        httpx.HTTPError: Login, password change, authorization or installation fails.
        ValueError: Module selection is invalid or password confirmation does not match.
    """
    payload = DeploymentDataRequest(modules=modules, force=force)
    if provider not in {AUTH_PROVIDER_LOCAL, AUTH_PROVIDER_LDAP}:
        raise ValueError("Choose the local or ldap authentication provider.")
    if not sys.stdin.isatty():
        raise PermissionError("Run interactively to sign in to the API.")
    base = api_url.rstrip("/")
    login = username.strip() or input("Administrator username: ").strip()
    password = getpass.getpass("Administrator password: ")
    with api_client(base, timeout=600.0) as client:
        user = authenticate(client, username=login, password=password, provider=provider)
        try:
            if user.get("must_change_password", False):
                print("Complete the required password change before installing data.")
                new_password = getpass.getpass("New password: ")
                confirmation = getpass.getpass("Confirm new password: ")
                if new_password != confirmation:
                    raise ValueError("New password and confirmation must match.")
                client.post(
                    "auth/password/change",
                    json={
                        "current_password": password,
                        "new_password": new_password,
                        "confirm_password": confirmation,
                    },
                ).raise_for_status()
                # Password changes invalidate all previous sessions, including this one.
                authenticate(client, username=login, password=new_password, provider=provider)
            response = response_object(
                client.post(
                    "admin/installation/data",
                    json=payload.model_dump(),
                ),
                operation="Bundled data maintenance",
                recovery="Check the installed catalog statuses before repeating the command.",
            )
            results = response.get("collections")
            if not isinstance(results, dict) or not all(
                isinstance(key, str) and isinstance(value, str) for key, value in results.items()
            ):
                raise ValueError(
                    "The API returned no usable installation statuses. Check the selected catalogs before running data maintenance again."
                )
            return results
        finally:
            try:
                logout(client)
            except httpx.HTTPError as error:
                print(
                    f"Session revocation could not be confirmed. {maintenance_http_failure(error)}",
                    file=sys.stderr,
                )


def main(argv: list[str] | None = None) -> int:
    """Require explicit module selection and report the authenticated maintenance result.

    Returns:
        Zero after success, otherwise one for login, validation or API failures.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--api-url", default=os.getenv("COYOTE4_API_URL"), required=not os.getenv("COYOTE4_API_URL")
    )
    parser.add_argument(
        "--modules",
        nargs="+",
        required=True,
        choices=("identity", "application", "knowledgebase"),
    )
    parser.add_argument("--force", action="store_true", help="Repair selected bundled modules")
    parser.add_argument("--username", default="", help="Optional API login username")
    parser.add_argument(
        "--provider", choices=(AUTH_PROVIDER_LOCAL, AUTH_PROVIDER_LDAP), default=AUTH_PROVIDER_LOCAL
    )
    args = parser.parse_args(argv)
    try:
        results = manage_data(
            api_url=args.api_url,
            modules=args.modules,
            force=args.force,
            username=args.username,
            provider=args.provider,
        )
    except (httpx.HTTPError, PermissionError, ValueError, EOFError, KeyboardInterrupt) as error:
        if isinstance(error, httpx.HTTPError):
            message = maintenance_http_failure(error)
        elif isinstance(error, (PermissionError, ValueError)):
            message = str(error)
        else:
            message = "Interactive data maintenance was interrupted. Check the installed collection statuses before running it again."
        print(message, file=sys.stderr)
        return 1
    for name, status in results.items():
        print(f"[{status}] {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
