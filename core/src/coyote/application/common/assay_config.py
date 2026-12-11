# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Assay configuration resolution for application services."""

from __future__ import annotations

from copy import deepcopy

from coyote.application.common.assay_context import build_assay_context
from coyote.application.common.release_resources import assay_resource
from coyote.config.constants import (
    DEFAULT_ENVIRONMENT,
    DIAGNOSIS_BASE_ID,
    normalize_clinical_identifier,
)
from coyote.domain.common.errors import setup_error, validation_error
from coyote.domain.common.sample_filters import normalize_sample_filters
from coyote.domain.exceptions import AppError

# Sample fields used when resolving and validating a captured assay configuration.
SAMPLE_CONFIGURATION_FIELDS = (
    "current_aspc_id",
    "asp_id",
    "diagnosis_id",
    "environment",
    "asp_category",
    "asp_family",
    "genome_build",
    "analysis_intents",
)


def sample_configuration_key(sample: dict) -> tuple:
    """Group identical configuration inputs within a single authorized read."""
    values = (sample.get(field) for field in SAMPLE_CONFIGURATION_FIELDS)
    return tuple(tuple(value) if isinstance(value, list) else value for value in values)


def get_formatted_assay_config(
    sample: dict,
    *,
    assay_panel_repository,
    assay_configuration_repository,
    use_sample_revision: bool = True,
    allow_missing_active: bool = False,
) -> dict:
    """Resolve and format the assay configuration for a sample document.

    A sample with a stored ASPC revision always uses that exact revision.
    Active ASPC lookup is reserved for ingestion, samples that have not yet been
    assigned a revision, and an explicit request to apply the latest configuration.
    Query and clinical-rule captures from historical revisions are excluded;
    their services resolve current published rules from the sample scope.
    """
    sample_name = str(sample.get("name") or sample.get("_id") or "unknown_sample").strip()
    raw_asp_id = sample.get("asp_id")
    if not str(raw_asp_id or "").strip():
        raise validation_error(
            "Sample is missing assay metadata",
            f"Sample '{sample_name}' does not define an ASP identifier.",
            hint="Populate sample.asp_id before opening analysis or report views.",
        )
    assay_name = normalize_clinical_identifier(raw_asp_id, label="asp_id")
    environment = (
        str(sample.get("environment", DEFAULT_ENVIRONMENT) or DEFAULT_ENVIRONMENT).strip()
        or DEFAULT_ENVIRONMENT
    )
    requested_diagnosis_id = normalize_clinical_identifier(
        sample.get("diagnosis_id") or DIAGNOSIS_BASE_ID,
        label="diagnosis_id",
    )

    assay_config = None
    resolved_from_sample_revision = False
    if use_sample_revision and sample.get("current_aspc_id") is not None:
        assay_config = assay_configuration_repository.get_aspc_revision_no_meta(
            sample.get("current_aspc_id")
        )
        if not assay_config:
            raise setup_error(
                "Stored ASPC revision is unavailable",
                (
                    f"Sample '{sample_name}' is linked to ASPC revision "
                    f"'{sample.get('current_aspc_id')}', but that revision no longer exists."
                ),
                hint="Restore the referenced ASPC revision before opening the sample, or explicitly apply a current ASPC.",
            )
        resolved_from_sample_revision = True

    if not assay_config:
        assay_config = assay_configuration_repository.get_aspc_no_meta(
            assay_name,
            environment,
            requested_diagnosis_id,
        )
    used_base_configuration = False
    if not assay_config and requested_diagnosis_id != DIAGNOSIS_BASE_ID:
        assay_config = assay_configuration_repository.get_aspc_no_meta(
            assay_name,
            environment,
            DIAGNOSIS_BASE_ID,
        )
        used_base_configuration = bool(assay_config)
    if not assay_config and allow_missing_active:
        return {}
    if not assay_config:
        raise setup_error(
            (
                f"ASPC not registered for assay '{assay_name}', "
                f"diagnosis '{requested_diagnosis_id}', environment '{environment}'"
            ),
            (
                f"Sample '{sample_name}' belongs to environment '{environment}', "
                f"but no active ASPC exists for assay '{assay_name}' and diagnosis "
                f"'{requested_diagnosis_id}', and no active base ASPC is available."
            ),
            hint="Create and activate the ASPC for this assay/diagnosis/environment combination or its base configuration.",
        )
    assay_panel = assay_resource(assay_config)
    try:
        context = build_assay_context(sample, assay_panel, assay_config)
    except AppError:
        if allow_missing_active and not use_sample_revision:
            return {}
        raise
    settings = deepcopy(assay_config)
    for key in ("query_policy_release", "clinical_rule_release", "clinical_rule_base"):
        settings.pop(key, None)
    try:
        settings["filters"] = normalize_sample_filters(
            settings.get("filters"),
            asp_category=assay_panel["asp_category"],
            analysis_intents=settings.get("analysis_intents"),
            canonical=True,
        )
    except ValueError as exc:
        raise validation_error(
            "ASPC filters do not satisfy the current contract", str(exc)
        ) from exc
    formatted = settings
    resolved_diagnosis_id = formatted.get("diagnosis_id") or DIAGNOSIS_BASE_ID
    used_base_configuration = requested_diagnosis_id != resolved_diagnosis_id
    formatted["aspc_resolution"] = {
        "context": context,
        "requested_diagnosis_id": requested_diagnosis_id,
        "resolved_diagnosis_id": resolved_diagnosis_id,
        "used_base_configuration": used_base_configuration,
        "resolved_from_sample_revision": resolved_from_sample_revision,
        "warning": (
            "No diagnosis-specific ASPC is active; base configuration is in use."
            if used_base_configuration
            else None
        ),
    }
    return formatted
