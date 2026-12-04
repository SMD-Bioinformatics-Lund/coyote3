# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Fixed audience policy for verified synchronous sample ingestion credentials."""

from typing import Any

from coyote_api.security.policy import AccessContext, PrincipalScope


class SampleIngestPolicy:
    """Grant the existing synchronous sample-ingestion capability to a verified machine."""

    def __init__(
        self, principal_type: type[object], *, scoped_principal_type: type[object] | None = None
    ) -> None:
        """Bind the trusted credential adapter's identity type without importing its runtime.

        Args:
            principal_type: Host-owned marker class produced only after credential verification.
                This capability is never taken from request or manifest input.
            scoped_principal_type: Managed credential marker requiring explicit assay/environment
                assignments; None retains the existing fixed-audience machine behavior.
        """
        self._principal_type = principal_type
        self._scoped_principal_type = scoped_principal_type

    def permission_allowed(
        self, user: Any, permission_id: str, *, context: dict[str, Any] | None = None
    ) -> bool:
        """Reject unverified identities and permissions outside synchronous sample ingestion."""
        managed = self._scoped_principal_type is not None and isinstance(
            user, self._scoped_principal_type
        )
        if managed:
            return (
                permission_id in {"internal.ingest:manage", "sample:edit:own", "internal.task:view"}
                and permission_id in user.permissions
                and self.scope_allowed(user, context)
                and (
                    not user.personal_token
                    or bool(
                        user.personal_permission_check
                        and user.personal_permission_check(permission_id, context)
                    )
                )
            )
        return (
            isinstance(user, self._principal_type)
            and permission_id in user.permissions
            and self.scope_allowed(user, context)
            and permission_id
            in {
                "internal.ingest:manage",
                "sample:edit:own",
            }
        )

    def scope_allowed(self, user: Any, context: dict[str, Any] | None) -> bool:
        """Check the verified principal against its assigned assays and environments.

        Args:
            user: Verified fixed-audience machine or managed service-token principal.
            context: Authoritative manifest assay/environment; None performs a preflight check.

        Returns:
            True when the requested scope is within the verified credential grants.
            Destination deployment verification is separate from clinical environment selection.
        """
        if self._scoped_principal_type is not None and isinstance(
            user, self._scoped_principal_type
        ):
            required = AccessContext.from_mapping(context)
            granted = PrincipalScope.from_user(user)
            return granted.allows(required.asp_id, required.environment) and (
                not user.personal_token
                or bool(
                    user.personal_permission_check and user.personal_permission_check(None, context)
                )
            )
        if not isinstance(user, self._principal_type):
            return False
        if context is None:
            return True
        required = AccessContext.from_mapping(context)
        return bool(required.asp_id and required.environment) and PrincipalScope.from_user(
            user
        ).allows(required.asp_id, required.environment)
