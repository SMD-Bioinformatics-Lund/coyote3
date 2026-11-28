# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Admin assay-panel resource-management workflows."""

from __future__ import annotations

from typing import Any

from coyote.application.accounts.common import (
    admin_list_pagination,
    build_managed_form,
    change_payload,
    current_actor,
    utc_now,
)
from coyote.application.common.protected_records import (
    reject_system_managed_change,
    reject_system_managed_delete,
)
from coyote.application.resources.availability import require_active_group
from coyote.application.resources.helpers import _validated_doc, require_new_identifier
from coyote.config.clinical_vocabulary import CLINICAL_VOCABULARY
from coyote.contracts.authoring.resources import managed_resource_spec
from coyote.domain.common.configuration_transfer import CONFIGURATION_METADATA_FIELDS
from coyote.domain.common.errors import api_error


class AspService:
    """Assay-panel resource workflows."""

    @classmethod
    def from_store(cls, store: Any) -> "AspService":
        """Build the service from the runtime store."""
        return cls(
            assay_panel_repository=store.assay_panel_repository,
        )

    def __init__(
        self,
        *,
        assay_panel_repository: Any,
    ) -> None:
        """Create the service for assay-panel resource workflows."""
        self._spec = managed_resource_spec("asp")
        self.assay_panel_repository = assay_panel_repository

    def versions(self, identifier: str) -> list[dict[str, Any]]:
        """Read retained resource versions only when explicitly requested.

        Args:
            identifier: Exact stable resource identifier; no active version is required.

        Returns:
            Current and retired versions, newest first. Missing identifiers return no rows.
        """
        return [dict(row) for row in self.assay_panel_repository.list_versions(identifier)]

    def list_payload(self, *, q: str = "", page: int = 1, per_page: int = 30) -> dict[str, Any]:
        """Return the admin list payload for assay panels.

        Returns:
            dict[str, Any]: Panel rows and pagination metadata.
        """
        rows, total = self.assay_panel_repository.search_asps(
            q=q, page=page, per_page=per_page, latest_only=True, is_active=None
        )
        panels = [dict(item) for item in rows if isinstance(item, dict)]
        total = int(total or 0)
        return {
            "panels": panels,
            "pagination": admin_list_pagination(q=q, page=page, per_page=per_page, total=total),
        }

    def create_context_payload(self, *, actor_username: str) -> dict[str, Any]:
        """Return form context for creating an assay panel.

        Args:
            actor_username: Username used for default form metadata.

        Returns:
            dict[str, Any]: Form payload for the create view.
        """
        form = build_managed_form(self._spec, actor_username=actor_username)
        form["fields"]["asp_group"]["options"] = self.assay_panel_repository.group_options()
        return {"form": form}

    def context_payload(self, *, panel_id: str) -> dict[str, Any]:
        """Return form context for editing an assay panel.

        Args:
            panel_id: Panel identifier to load.

        Returns:
            dict[str, Any]: Existing panel data and edit form payload.
        """
        panel = self.assay_panel_repository.latest_revision(panel_id)
        if not panel:
            raise api_error(404, "Panel not found")
        form = build_managed_form(self._spec)
        form["fields"]["asp_group"]["options"] = self.assay_panel_repository.group_options()
        if form.get("fields", {}).get("asp_group"):
            form["fields"]["asp_group"]["default"] = panel.get("asp_group", "")
        return {"panel": panel, "form": form}

    def create(
        self, *, payload: dict[str, Any], actor_username: str = "admin-ui"
    ) -> dict[str, Any]:
        """Create a new assay panel from submitted config data.

        Args:
            payload: Submitted config payload.
            actor_username: Authenticated caller used when no current actor is bound.

        Returns:
            Change response identifying the new assay.

        Notes:
            Creation provenance and system ownership are assigned by the server.
            Imported metadata is discarded and the submitted config is stamped in place.
        """
        config = payload.get("config", {})
        if isinstance(config, dict):
            for field in CONFIGURATION_METADATA_FIELDS:
                config.pop(field, None)
        if not config:
            raise api_error(400, "Missing panel config payload")
        family = str(config.get("asp_family") or "").strip().lower()
        if family in CLINICAL_VOCABULARY.assay_family_categories:
            config["asp_category"] = CLINICAL_VOCABULARY.assay_family_categories[family]
        config["is_active"] = True
        config["system_managed"] = False
        config["system_installed"] = False
        config["asp_id"] = config.get("asp_id")
        if not config.get("asp_id"):
            raise api_error(400, "Missing asp_id")
        require_new_identifier(config["asp_id"], label="asp_id")
        existing_panel = self.assay_panel_repository.get_asp(str(config["asp_id"]))
        if isinstance(existing_panel, dict) and (
            existing_panel.get("asp_id") or existing_panel.get("_id")
        ):
            raise api_error(409, "Assay panel already exists")
        actor = current_actor(actor_username)
        now = utc_now()
        config["created_by"] = actor
        config["created_on"] = now
        config["updated_by"] = actor
        config["updated_on"] = now
        config.pop("gene_count", None)
        config["version"] = 1
        config = _validated_doc(self._spec.collection, config)
        if config["asp_group"] not in self.assay_panel_repository.group_options():
            raise api_error(422, "Register the assay group before creating an assay")
        self.assay_panel_repository.create_panel(config)
        result = change_payload(
            resource="asp", resource_id=str(config.get("asp_id", "unknown")), action="create"
        )
        return result

    def update(
        self, *, panel_id: str, payload: dict[str, Any], actor_username: str = "admin-ui"
    ) -> dict[str, Any]:
        """Update an existing assay panel.

        Args:
            panel_id: Panel identifier to update.
            payload: Submitted config payload.

        Returns:
            dict[str, Any]: Normalized change response payload.
        """
        panel = self.assay_panel_repository.get_asp(panel_id)
        if not panel:
            raise api_error(404, "Panel not found")
        if "expected_version" in payload and payload["expected_version"] != panel.get("version", 1):
            raise api_error(409, "The active revision changed. Reload it before saving.")
        reject_system_managed_change(panel, resource="assay panel")
        updated = payload.get("config", {})
        if not updated:
            raise api_error(400, "Missing panel config payload")
        updated_doc = {**panel, **updated}
        family = str(updated_doc.get("asp_family") or "").strip().lower()
        if family in CLINICAL_VOCABULARY.assay_family_categories:
            updated_doc["asp_category"] = CLINICAL_VOCABULARY.assay_family_categories[family]
        updated_doc["asp_id"] = panel.get("asp_id", panel_id)
        updated_doc["system_managed"] = bool(panel.get("system_managed"))
        updated_doc["system_installed"] = bool(panel.get("system_installed"))
        updated_doc.pop("_id", None)
        actor = current_actor(actor_username)
        now = utc_now()
        previous_version = int(panel.get("version") or 1)
        updated_doc["created_by"] = panel.get("created_by")
        updated_doc["created_on"] = panel.get("created_on")
        updated_doc["updated_by"] = actor
        updated_doc["updated_on"] = now
        updated_doc["is_active"] = True
        updated_doc["version"] = previous_version + 1
        updated_doc["supersedes_id"] = panel.get("_id")
        updated_doc.pop("retired_by", None)
        updated_doc.pop("retired_on", None)
        updated_doc.pop("retired_reason", None)
        updated_doc = _validated_doc(self._spec.collection, updated_doc)
        if updated_doc["asp_group"] not in self.assay_panel_repository.group_options():
            raise api_error(422, "Select a registered assay group")
        operation = self.assay_panel_repository.rotate_asp(
            panel_id,
            updated_doc,
            expected_version=previous_version,
            retire_fields={
                "retired_by": actor,
                "retired_on": now,
                "retired_reason": "superseded_by_edit",
            },
        )
        result = change_payload(
            resource="asp", resource_id=panel_id, action="update", operation=operation
        )
        result["meta"]["revision"] = {
            "previous_version": previous_version,
            "new_version": previous_version + 1,
            "previous_document_id": str(panel.get("_id") or ""),
            "new_document_id": operation.inserted_id,
        }
        return result

    def toggle(self, *, panel_id: str) -> dict[str, Any]:
        """Toggle whether an assay panel is active.

        Args:
            panel_id: Panel identifier to toggle.

        Returns:
            dict[str, Any]: Normalized change response payload.
        """
        panel = self.assay_panel_repository.latest_revision(panel_id)
        if not panel:
            raise api_error(404, "Panel not found")
        reject_system_managed_change(panel, resource="assay panel")
        new_status = not bool(panel.get("is_active"))
        if new_status:
            require_active_group(self.assay_panel_repository, panel["asp_group"])
        self.assay_panel_repository.toggle_asp_active(panel_id, new_status)
        payload = change_payload(resource="asp", resource_id=panel_id, action="toggle")
        payload["meta"]["is_active"] = new_status
        return payload

    def delete(self, *, panel_id: str) -> dict[str, Any]:
        """Delete an existing assay panel.

        Args:
            panel_id: Panel identifier to delete.

        Returns:
            dict[str, Any]: Normalized change response payload.
        """
        panel = self.assay_panel_repository.get_asp(panel_id)
        if not panel:
            raise api_error(404, "Panel not found")
        reject_system_managed_delete(panel, resource="assay panel")
        self.assay_panel_repository.delete_panel(panel_id)
        return change_payload(resource="asp", resource_id=panel_id, action="delete")

    def panel_exists(self, *, asp_id: str) -> bool:
        """Return whether an assay panel business key already exists."""
        normalized = str(asp_id or "").strip()
        if not normalized:
            return False
        panel = self.assay_panel_repository.latest_revision(normalized)
        return bool(isinstance(panel, dict) and (panel.get("asp_id") or panel.get("_id")))
