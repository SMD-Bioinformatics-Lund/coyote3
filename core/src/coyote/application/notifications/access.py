# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Current clinical authorization for resource-linked inbox messages."""

from collections.abc import Callable
from typing import Any

from coyote.domain.access import AccessPolicy


class SampleNotificationAccess:
    """Resolve current sample ownership and permissions before exposing clinical text."""

    def __init__(
        self,
        *,
        samples: Any,
        roles: Any,
        permissions: Any,
        policy_factory: Callable[..., AccessPolicy],
    ) -> None:
        """Bind repositories without retaining access decisions across requests.

        Args:
            samples: Repository resolving sample IDs to current ownership/scope records.
            roles: Repository supplying current role grants.
            permissions: Catalog used by the shared clinical permission policy.
            policy_factory: Entry-point supplied enforcement-engine adapter.
        """
        self.samples = samples
        self.roles = roles
        self.permissions = permissions
        self.policy_factory = policy_factory

    @classmethod
    def from_store(
        cls, store: Any, *, policy_factory: Callable[..., AccessPolicy]
    ) -> "SampleNotificationAccess":
        """Bind the repositories used by clinical routes.

        Args:
            store: Initialized store with sample, role and permission repositories.
            policy_factory: Configured authorization engine constructor.

        Returns:
            An access resolver without a cross-request authorization cache.
        """
        return cls(
            samples=store.sample_repository,
            roles=store.roles_repository,
            permissions=store.permissions_repository,
            policy_factory=policy_factory,
        )

    def sample_predicate(self, user: Any) -> Callable[[dict[str, Any]], bool]:
        """Capture current grants for one request or delivery recipient.

        Args:
            user: Authenticated principal or active recipient document represented as an object.

        Returns:
            Predicate applying clinical read permission and sample scope, including superuser access.
        """
        if "superuser" in (getattr(user, "roles", []) or []):
            return lambda sample: bool(sample)
        policy = self.policy_factory(
            user=user, roles_repository=self.roles, permissions_repository=self.permissions
        )
        return lambda sample: (
            bool(sample)
            and bool(sample.get("asp_group"))
            and policy.permission_allowed(user, "sample:view", context=sample)
        )

    def inbox_filter(self, user: Any) -> Callable[[list[dict[str, Any]]], list[dict[str, Any]]]:
        """Filter inbox pages using current sample scopes cached within this request."""
        allowed = self.sample_predicate(user)
        decisions: dict[str, bool] = {}

        def visible(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            resources = [row.get("resource") or {} for row in rows]
            page_ids = {
                str(resource["id"])
                for resource in resources
                if resource.get("type") == "sample" and resource.get("id")
            }
            # Retain shared decisions across adjacent batches without accumulating the
            # identities of every sample in a deep inbox or exact unread count.
            for identity in decisions.keys() - page_ids:
                del decisions[identity]
            ids = page_ids.difference(decisions)
            if ids:
                samples = self.samples.get_notification_samples(list(ids))
                for identity in ids:
                    sample = samples.get(identity)
                    decisions[identity] = bool(sample) and allowed(sample)
            return [
                row
                for row, resource in zip(rows, resources, strict=True)
                if resource.get("type") != "sample" or decisions.get(str(resource.get("id")), False)
            ]

        return visible
