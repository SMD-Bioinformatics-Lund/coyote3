# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Admin genelist resource-management workflows."""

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
from coyote.application.resources.availability import available_panels
from coyote.application.resources.helpers import _validated_doc, require_new_identifier
from coyote.config.constants import DIAGNOSIS_BASE_ID
from coyote.contracts.authoring.resources import managed_resource_spec
from coyote.domain.common.assay_filters import create_assay_group_map
from coyote.domain.common.configuration_transfer import CONFIGURATION_METADATA_FIELDS
from coyote.domain.common.errors import api_error
from coyote.domain.common.resource_names import short_resource_name


class IsglService:
    """Genelist resource workflows."""

    @classmethod
    def from_store(cls, store: Any) -> "IsglService":
        """Build the service from the runtime store."""
        return cls(
            gene_list_repository=store.gene_list_repository,
            assay_panel_repository=store.assay_panel_repository,
            assay_diagnosis_repository=store.assay_diagnosis_repository,
        )

    def __init__(
        self,
        *,
        gene_list_repository: Any,
        assay_panel_repository: Any,
        assay_diagnosis_repository: Any,
    ) -> None:
        """Create the service for genelist resource workflows."""
        self._spec = managed_resource_spec("isgl")
        self.gene_list_repository = gene_list_repository
        self.assay_panel_repository = assay_panel_repository
        self.assay_diagnosis_repository = assay_diagnosis_repository

    def versions(self, identifier: str) -> list[dict[str, Any]]:
        """Read retained resource versions only when explicitly requested.

        Args:
            identifier: Exact stable resource identifier; no active version is required.

        Returns:
            Current and retired versions, newest first. Missing identifiers return no rows.
        """
        return [dict(row) for row in self.gene_list_repository.list_versions(identifier)]

    def list_payload(self, *, q: str = "", page: int = 1, per_page: int = 30) -> dict[str, Any]:
        """Return the admin list payload for genelists.

        Returns:
            dict[str, Any]: Genelist rows and pagination metadata.
        """
        rows, total = self.gene_list_repository.search_isgls(
            q=q, page=page, per_page=per_page, latest_only=True, is_active=None
        )
        genelists = [dict(item) for item in rows if isinstance(item, dict)]
        total = int(total or 0)
        return {
            "genelists": genelists,
            "pagination": admin_list_pagination(q=q, page=page, per_page=per_page, total=total),
        }

    def create_context_payload(self, *, actor_username: str) -> dict[str, Any]:
        """Return form context for creating a genelist.

        Args:
            actor_username: Username used for default form metadata.

        Returns:
            dict[str, Any]: Form payload for the create view.
        """
        form = build_managed_form(self._spec, actor_username=actor_username)
        assay_group_map = self._configure_asp_scope(form)
        return {
            "form": form,
            "assay_group_map": assay_group_map,
        }

    def context_payload(self, *, genelist_id: str) -> dict[str, Any]:
        """Return form context for editing a genelist.

        Args:
            genelist_id: Genelist identifier to load.

        Returns:
            dict[str, Any]: Existing genelist data and edit form payload.
        """
        genelist = self.gene_list_repository.latest_revision(genelist_id)
        if not genelist:
            raise api_error(404, "Genelist not found")
        form = build_managed_form(self._spec)
        assay_group_map = self._configure_asp_scope(form)
        form["fields"]["asp_groups"]["default"] = genelist.get("asp_groups", [])
        form["fields"]["asp_ids"]["default"] = genelist.get("asp_ids", [])
        form["fields"]["diagnosis"]["default"] = genelist.get("diagnosis", [])
        choices = form["fields"]["diagnosis"]["options_by_field"]["values"]
        for asp_id in genelist.get("asp_ids") or []:
            options = choices.setdefault(str(asp_id).lower(), [])
            current = {option["value"] for option in options}
            options.extend(
                {"value": identifier, "label": f"{identifier} (existing)"}
                for identifier in genelist.get("diagnosis") or []
                if identifier not in current
            )
        return {
            "genelist": genelist,
            "form": form,
            "assay_group_map": assay_group_map,
        }

    def _configure_asp_scope(self, form: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
        """Limit ASP choices to the assay groups selected in the ISGL form."""
        form["fields"]["asp_groups"]["options"] = self.assay_panel_repository.group_options()
        assay_group_map = create_assay_group_map(available_panels(self.assay_panel_repository))
        option_map: dict[str, list[dict[str, Any]]] = {}
        for group, panels in assay_group_map.items():
            if not group:
                continue
            option_map[str(group).lower()] = [
                {
                    "value": panel.get("asp_id"),
                    "label": short_resource_name(panel, str(panel["asp_id"])),
                    "category": str(group),
                }
                for panel in panels
                if panel.get("asp_id")
            ]
        form["fields"]["asp_ids"]["options_by_field"] = {
            "field": "asp_groups",
            "values": option_map,
        }
        form["fields"]["diagnosis"]["options_by_field"] = {
            "field": "asp_ids",
            "values": {
                str(panel["asp_id"]).lower(): self._diagnosis_choices(str(panel["asp_id"]))
                for panels in assay_group_map.values()
                for panel in panels
                if panel.get("asp_id")
            },
        }
        return assay_group_map

    def _diagnosis_choices(self, asp_id: str) -> list[dict[str, str]]:
        """Offer Base and active registry scopes associated with one assay."""
        return [{"value": DIAGNOSIS_BASE_ID, "label": "Base"}] + [
            {"value": row["diagnosis_id"], "label": row["display_name"]}
            for row in self.assay_diagnosis_repository.list_for_assay(asp_id, active_only=True)
            if row["diagnosis_id"] != DIAGNOSIS_BASE_ID
        ]

    def _validate_diagnoses(self, config: dict, *, previous: dict | None = None) -> None:
        """Require registered scopes for new assignments; preserve unchanged historical scope."""
        if previous is not None and all(
            config.get(field) == previous.get(field) for field in ("asp_ids", "diagnosis")
        ):
            return
        available = {DIAGNOSIS_BASE_ID}
        for asp_id in config.get("asp_ids") or []:
            available.update(option["value"] for option in self._diagnosis_choices(asp_id))
        if set(config.get("diagnosis") or []) - available:
            raise api_error(422, "Select registered diagnoses associated with the selected assays")

    def _validate_asp_scope(self, config: dict[str, Any], *, creating: bool = False) -> list[str]:
        """Check known assay groups and return unresolved assay IDs during creation."""
        panels = {
            str(panel.get("asp_id") or "").strip().lower(): panel
            for panel in (self.assay_panel_repository.get_all_asps(is_active=True) or [])
            if isinstance(panel, dict) and panel.get("asp_id")
        }
        selected_groups = {str(value).strip().lower() for value in config.get("asp_groups", [])}
        if not creating and selected_groups - set(self.assay_panel_repository.group_options()):
            raise api_error(422, "Select registered assay groups")
        unknown: list[str] = []
        mismatched: list[str] = []
        for asp_id in config.get("asp_ids", []):
            key = str(asp_id).strip().lower()
            panel = panels.get(key)
            if panel is None:
                unknown.append(str(asp_id))
                continue
            panel_group = str(panel.get("asp_group") or "").strip().lower()
            if panel_group not in selected_groups:
                mismatched.append(str(asp_id))
        if unknown and not creating:
            raise api_error(400, "Unknown or inactive ASP IDs: " + ", ".join(sorted(unknown)))
        if mismatched:
            raise api_error(
                400,
                "ASP IDs must belong to the selected assay groups: "
                + ", ".join(sorted(mismatched)),
            )

        return unknown

    def view_context_payload(self, *, genelist_id: str, assay: str | None) -> dict[str, Any]:
        """Return the read-only view payload for a genelist.

        Args:
            genelist_id: Genelist identifier to load.
            assay: Optional assay used to scope visible genes.

        Returns:
            dict[str, Any]: Genelist details and filtered genes.
        """
        genelist = self.gene_list_repository.latest_revision(genelist_id)
        if not genelist:
            raise api_error(404, "Genelist not found")
        all_genes = genelist.get("genes", [])
        asp_ids = genelist.get("asp_ids", [])
        filtered_genes = all_genes
        panel_germline_genes: list[str] = []
        if assay and assay in asp_ids:
            panel = self.assay_panel_repository.get_asp(assay)
            panel_genes = panel.get("covered_genes", []) if panel else []
            panel_germline_genes = panel.get("germline_genes", []) if panel else []
            filtered_genes = sorted(set(all_genes).intersection(panel_genes))
        return {
            "genelist": genelist,
            "selected_assay": assay,
            "filtered_genes": filtered_genes,
            "panel_germline_genes": panel_germline_genes,
        }

    def create(
        self, *, payload: dict[str, Any], actor_username: str = "admin-ui"
    ) -> dict[str, Any]:
        """Create a new genelist from submitted config data.

        Args:
            payload: Submitted config payload.
            actor_username: Authenticated caller used when no current actor is bound.

        Returns:
            Change response identifying the new gene list.

        Notes:
            Creation provenance and system ownership are assigned by the server.
            Imported metadata is discarded and the submitted config is stamped in place.
        """
        config = payload.get("config", {})
        if isinstance(config, dict):
            for field in CONFIGURATION_METADATA_FIELDS:
                config.pop(field, None)
        if not config:
            raise api_error(400, "Missing genelist config payload")
        config["is_active"] = True
        config["system_managed"] = False
        config["system_installed"] = False
        config.pop("diagnosis_id", None)
        config["isgl_id"] = config.get("isgl_id") or config.get("name")
        if not config.get("isgl_id"):
            raise api_error(400, "Missing isgl_id")
        require_new_identifier(config["isgl_id"], label="isgl_id")
        existing_genelist = self.gene_list_repository.get_isgl(str(config["isgl_id"]))
        if isinstance(existing_genelist, dict) and (
            existing_genelist.get("isgl_id") or existing_genelist.get("_id")
        ):
            raise api_error(409, "Genelist already exists")
        actor = current_actor(actor_username)
        now = utc_now()
        config["created_by"] = actor
        config["created_on"] = now
        config["updated_by"] = actor
        config["updated_on"] = now
        config["version"] = 1
        config = _validated_doc(self._spec.collection, config)
        unresolved = self._validate_asp_scope(config, creating=True)
        self.gene_list_repository.create_genelist(config)
        result = change_payload(
            resource="genelist", resource_id=str(config.get("isgl_id", "unknown")), action="create"
        )
        result["meta"]["unresolved_asp_ids"] = unresolved
        return result

    def update(
        self, *, genelist_id: str, payload: dict[str, Any], actor_username: str = "admin-ui"
    ) -> dict[str, Any]:
        """Update an existing genelist.

        Args:
            genelist_id: Genelist identifier to update.
            payload: Submitted config and optional expected_version precondition.
            actor_username: Authenticated editor used for revision attribution.

        Returns:
            dict[str, Any]: Normalized change response payload.
        """
        genelist = self.gene_list_repository.get_isgl(genelist_id)
        if not genelist:
            raise api_error(404, "Genelist not found")
        if "expected_version" in payload and payload["expected_version"] != int(
            genelist.get("version") or 1
        ):
            raise api_error(409, "Gene list changed; refresh it before editing associations")
        updated = payload.get("config", {})
        if not updated:
            raise api_error(400, "Missing genelist config payload")
        updated_doc = {**genelist, **updated}
        updated_doc["isgl_id"] = genelist.get("isgl_id", genelist_id)
        reject_system_managed_change(genelist, resource="gene list")
        updated_doc["system_managed"] = bool(genelist.get("system_managed"))
        updated_doc["system_installed"] = bool(genelist.get("system_installed"))
        updated_doc.pop("_id", None)
        updated_doc.pop("gene_count", None)
        updated_doc.pop("diagnosis_id", None)
        actor = current_actor(actor_username)
        now = utc_now()
        previous_version = int(genelist.get("version") or 1)
        updated_doc["created_by"] = genelist.get("created_by")
        updated_doc["created_on"] = genelist.get("created_on")
        updated_doc["updated_by"] = actor
        updated_doc["updated_on"] = now
        updated_doc["is_active"] = True
        updated_doc["version"] = previous_version + 1
        updated_doc["supersedes_id"] = genelist.get("_id")
        updated_doc.pop("retired_by", None)
        updated_doc.pop("retired_on", None)
        updated_doc.pop("retired_reason", None)
        updated_doc = _validated_doc(self._spec.collection, updated_doc)
        if any(updated_doc.get(key) != genelist.get(key) for key in ("asp_ids", "asp_groups")):
            self._validate_asp_scope(updated_doc)
        self._validate_diagnoses(updated_doc, previous=genelist)
        operation = self.gene_list_repository.rotate_isgl(
            genelist_id,
            updated_doc,
            expected_version=previous_version,
            retire_fields={
                "retired_by": actor,
                "retired_on": now,
                "retired_reason": "superseded_by_edit",
            },
        )
        result = change_payload(
            resource="genelist",
            resource_id=genelist_id,
            action="update",
            operation=operation,
        )
        result["meta"]["revision"] = {
            "previous_version": previous_version,
            "new_version": previous_version + 1,
            "previous_document_id": str(genelist.get("_id") or ""),
            "new_document_id": operation.inserted_id,
        }
        return result

    def toggle(self, *, genelist_id: str) -> dict[str, Any]:
        """Toggle whether a genelist is active.

        Args:
            genelist_id: Genelist identifier to toggle.

        Returns:
            dict[str, Any]: Normalized change response payload.
        """
        genelist = self.gene_list_repository.latest_revision(genelist_id)
        if not genelist:
            raise api_error(404, "Genelist not found")
        reject_system_managed_change(genelist, resource="gene list")
        new_status = not bool(genelist.get("is_active"))
        self.gene_list_repository.toggle_isgl_active(genelist_id, new_status)
        payload = change_payload(resource="genelist", resource_id=genelist_id, action="toggle")
        payload["meta"]["is_active"] = new_status
        return payload

    def delete(self, *, genelist_id: str) -> dict[str, Any]:
        """Delete an existing genelist.

        Args:
            genelist_id: Genelist identifier to delete.

        Returns:
            dict[str, Any]: Normalized change response payload.
        """
        genelist = self.gene_list_repository.get_isgl(genelist_id)
        if not genelist:
            raise api_error(404, "Genelist not found")
        reject_system_managed_delete(genelist, resource="gene list")
        self.gene_list_repository.delete_genelist(genelist_id)
        return change_payload(resource="genelist", resource_id=genelist_id, action="delete")

    def genelist_exists(self, *, isgl_id: str) -> bool:
        """Return whether a genelist business key already exists."""
        normalized = str(isgl_id or "").strip()
        if not normalized:
            return False
        genelist = self.gene_list_repository.latest_revision(normalized)
        return bool(isinstance(genelist, dict) and (genelist.get("isgl_id") or genelist.get("_id")))
