# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Low-level repository dependency getters."""

from __future__ import annotations

from typing import TYPE_CHECKING

from coyote_api.app.container import MongoStore, store

if TYPE_CHECKING:
    from coyote.domain.repository_protocols import SampleRepositoryProtocol
    from coyote_mongo.repositories.assay_panels import ASPRepository
    from coyote_mongo.repositories.gene_lists import ISGLRepository
    from coyote_mongo.repositories.ingest_jobs import IngestJobsRepository
    from coyote_mongo.repositories.notifications import NotificationsRepository
    from coyote_mongo.repositories.permissions import PermissionsRepository
    from coyote_mongo.repositories.roles import RolesRepository
    from coyote_mongo.repositories.users import UsersRepository


def get_store() -> MongoStore:
    """Return the shared application store."""
    return store


def get_user_repository() -> UsersRepository:
    """Return the shared user repository."""
    return store.user_repository


def get_roles_repository() -> RolesRepository:
    """Return the shared roles repository."""
    return store.roles_repository


def get_permissions_repository() -> PermissionsRepository:
    """Return the permissions repository."""
    return store.permissions_repository


def get_notification_repository() -> NotificationsRepository:
    """Return the user-notification repository."""
    return store.notification_repository


def get_assay_panel_repository() -> ASPRepository:
    """Return the assay-panel repository."""
    return store.assay_panel_repository


def get_sample_repository() -> SampleRepositoryProtocol:
    """Return the sample repository."""
    return store.sample_repository


def get_ingest_jobs_repository() -> IngestJobsRepository:
    """Return the durable sample-ingest delivery ledger."""
    return store.ingest_jobs_repository


def get_gene_list_repository() -> ISGLRepository:
    """Return the shared gene-list repository."""
    return store.gene_list_repository
