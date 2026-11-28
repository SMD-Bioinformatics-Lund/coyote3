# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Capture and validate assay resources owned by an operational configuration revision."""

from copy import deepcopy
from typing import Any

from coyote.contracts.resource_integrity import resource_content_hash
from coyote.domain.common.errors import setup_error


def capture_assay_resource(panel: dict[str, Any]) -> dict[str, Any]:
    """Capture assay eligibility and identity without retaining a mutable resource reference.

    Args:
        panel: Validated assay revision selected by the configuration compiler.

    Returns:
        Independent resource content and a deterministic integrity digest.

    """
    content = deepcopy(panel)
    return {"content": content, "content_hash": resource_content_hash(content)}


def assay_resource(configuration: dict[str, Any]) -> dict[str, Any]:
    """Load the exact assay content captured by a configuration release.

    Args:
        configuration: Exact persisted configuration revision.

    Returns:
        A copy of the captured assay definition, including its eligibility genes.

    Raises:
        AppError: Content is absent, corrupt or belongs to a different assay or group.
    """
    release = configuration.get("assay_resource_release") or {}
    content = release.get("content")
    if not isinstance(content, dict) or release.get("content_hash") != resource_content_hash(
        content
    ):
        raise setup_error("Configuration assay resource is missing or has an invalid hash")
    if any(content.get(key) != configuration.get(key) for key in ("asp_id", "asp_group")):
        raise setup_error("Configuration assay resource does not match its assay and group")
    return deepcopy(content)


def capture_gene_lists(documents: list[dict[str, Any]]) -> dict[str, Any]:
    """Capture selectable gene-list revisions with an integrity digest.

    Args:
        documents: Eligible list revisions selected during release compilation.

    Returns:
        Independent documents keyed by registered list identity and their digest.

    Raises:
        AppError: Multiple revisions share a selectable identity.
    """
    content = {}
    for document in documents:
        identity = str(document["isgl_id"])
        if identity in content:
            raise setup_error(f"Multiple selectable revisions for gene list '{identity}'")
        content[identity] = deepcopy(document)
    return {"content": content, "content_hash": resource_content_hash(content)}


def gene_list_resources(
    configuration: dict[str, Any], selected_ids: list[str] | None = None
) -> dict[str, Any]:
    """Load gene lists from the exact configuration revision.

    Args:
        configuration: Applied operational configuration revision.
        selected_ids: Selected identities; null returns all eligible lists while an empty
            list returns no selections.

    Returns:
        Independent list documents keyed by identity.

    Raises:
        AppError: Content is absent, corrupt or a selection is outside the release.
    """
    release = configuration.get("gene_list_release") or {}
    content = release.get("content")
    if not isinstance(content, dict) or release.get("content_hash") != resource_content_hash(
        content
    ):
        raise setup_error("Configuration gene lists are missing or have an invalid hash")
    if selected_ids is None:
        return deepcopy(content)
    return deepcopy(select_gene_lists(content, selected_ids))


def select_gene_lists(content: dict[str, Any], selected_ids: list[str]) -> dict[str, Any]:
    """Select identities from an already verified release, rejecting missing selections."""
    missing = set(selected_ids) - content.keys()
    if missing:
        raise setup_error(
            "Gene lists are not available in the applied configuration: "
            + ", ".join(sorted(missing))
        )
    return {identity: content[identity] for identity in selected_ids}


def gene_list_changes(before: dict, after: dict, identifiers: set[str]) -> list[dict]:
    """Report gene edits only for lists whose membership both configuration revisions record."""
    changes = []
    for key in sorted(identifiers & before.keys() & after.keys()):
        old, new = before[key], after[key]
        if not isinstance(old.get("genes"), list) or not isinstance(new.get("genes"), list):
            continue
        old_genes, new_genes = set(old["genes"]), set(new["genes"])
        if old_genes != new_genes:
            changes.append(
                {
                    "isgl_id": key,
                    "previous_version": old.get("version"),
                    "version": new.get("version"),
                    "added_genes": sorted(new_genes - old_genes),
                    "removed_genes": sorted(old_genes - new_genes),
                }
            )
    return changes
