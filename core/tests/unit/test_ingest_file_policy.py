"""Tests for ASP/ASPC-owned ingest file policy validation."""

from pathlib import Path

import pytest
from coyote.application.ingest.file_policy import (
    assay_file_policy,
    readable_file_payload,
    validate_declared_file_resources,
    validate_payload_file_keys,
)


class FakeCollection:
    def __init__(self, documents: list[dict]):
        self.documents = documents

    def find_one(self, query: dict):
        return next(
            (
                document
                for document in self.documents
                if all(document.get(key) == value for key, value in query.items())
            ),
            None,
        )


def resolver(*, panels: list[dict], configurations: list[dict]):
    collections = {
        "assay_groups": FakeCollection([{"group_id": "demo", "is_active": True}]),
        "assay_specific_panels": FakeCollection(panels),
        "asp_configs": FakeCollection(configurations),
    }
    return lambda name, query: collections[name].find_one(query)


def dna_panel(**overrides):
    return {
        "asp_id": "panel_a",
        "asp_group": "demo",
        "asp_category": "dna",
        "is_active": True,
        "expected_files": ["vcf_files", "cnv"],
        "required_files": ["vcf_files"],
        **overrides,
    }


def active_aspc(**overrides):
    return {
        "aspc_id": "panel_a_base_production",
        "asp_id": "panel_a",
        "diagnosis_id": "base",
        "environment": "production",
        "analysis_types": ["SNV"],
        "is_active": True,
        **overrides,
    }


def test_inactive_group_blocks_ingest_without_modifying_assay():
    panel = dna_panel()
    collections = {
        "assay_specific_panels": FakeCollection([panel]),
        "assay_groups": FakeCollection([{"group_id": "demo", "is_active": False}]),
    }
    with pytest.raises(ValueError, match="Assay group is inactive"):
        assay_file_policy(
            lambda name, query: collections[name].find_one(query),
            assay_name="panel_a",
            asp_category="dna",
        )
    assert panel["is_active"] is True


def test_assay_file_policy_requires_registered_consistent_asp():
    collection = resolver(panels=[], configurations=[])

    with pytest.raises(ValueError, match="assay is required"):
        assay_file_policy(collection, assay_name=None, asp_category="dna")
    with pytest.raises(ValueError, match="No active ASP"):
        assay_file_policy(collection, assay_name="panel_a", asp_category="dna")

    inconsistent = resolver(
        panels=[dna_panel(required_files=["vcf_files", "cov"])], configurations=[]
    )
    with pytest.raises(ValueError, match="required_files outside expected_files"):
        assay_file_policy(inconsistent, assay_name="panel_a", asp_category="dna")


def test_inactive_revision_cannot_allow_removed_cnv_file():
    collection = resolver(
        panels=[dna_panel(is_active=False), dna_panel(expected_files=["vcf_files"])],
        configurations=[active_aspc()],
    )
    with pytest.raises(ValueError, match="cnv"):
        validate_payload_file_keys(
            collection,
            {
                "asp_id": "panel_a",
                "asp_category": "dna",
                "_runtime_files": {"vcf_files": "sample.vcf", "cnv": "sample.json"},
            },
        )
    inactive = resolver(panels=[dna_panel(is_active=False)], configurations=[])
    with pytest.raises(ValueError, match="No active ASP"):
        assay_file_policy(inactive, assay_name="panel_a", asp_category="dna")


def test_payload_rejects_files_outside_asp_contract():
    collection = resolver(panels=[dna_panel()], configurations=[active_aspc()])

    with pytest.raises(ValueError, match="does not accept declared ingest file"):
        validate_payload_file_keys(
            collection,
            {
                "asp_id": "panel_a",
                "asp_category": "dna",
                "files": {"vcf_files": "/data/sample.vcf", "cov": "/data/sample.cov.json"},
            },
        )


def test_declared_resources_use_asp_and_validate_paths(tmp_path: Path):
    vcf = tmp_path / "sample.vcf"
    vcf.write_text("##fileformat=VCFv4.2\n", encoding="utf-8")
    collection = resolver(panels=[dna_panel()], configurations=[active_aspc()])
    payload = {
        "asp_id": "panel_a",
        "diagnosis_id": "not_configured",
        "environment": "production",
        "asp_category": "dna",
        "files": {"vcf_files": str(vcf)},
    }

    assert validate_declared_file_resources(collection, payload) == {"vcf_files"}


def test_declared_resources_reject_missing_and_unreadable_files(tmp_path: Path):
    collection = resolver(panels=[dna_panel()], configurations=[active_aspc()])
    base_payload = {
        "asp_id": "panel_a",
        "diagnosis_id": "base",
        "environment": "production",
        "asp_category": "dna",
        "files": {},
    }

    with pytest.raises(ValueError, match="Missing required ingest file"):
        validate_declared_file_resources(collection, base_payload)

    unreadable = {**base_payload, "files": {"vcf_files": str(tmp_path / "missing.vcf")}}
    with pytest.raises(FileNotFoundError, match="not readable") as failure:
        validate_declared_file_resources(collection, unreadable)
    assert "vcf_files" in str(failure.value)
    assert str(tmp_path) not in str(failure.value)


def test_aspc_analyses_do_not_add_file_requirements(tmp_path):
    vcf = tmp_path / "sample.vcf"
    vcf.write_text("synthetic")
    collection = resolver(
        panels=[dna_panel(expected_files=["vcf_files"])],
        configurations=[active_aspc(analysis_types=["SNV", "CNV", "COVERAGE"])],
    )
    assert validate_declared_file_resources(
        collection, {"asp_id": "panel_a", "asp_category": "dna", "files": {"vcf_files": str(vcf)}}
    ) == {"vcf_files"}


def test_empty_expected_files_do_not_restore_default_requirements():
    collection = resolver(
        panels=[dna_panel(expected_files=[], required_files=[])], configurations=[]
    )
    assert assay_file_policy(collection, assay_name="panel_a", asp_category="dna") == (set(), set())
    assert (
        validate_declared_file_resources(collection, {"asp_id": "panel_a", "asp_category": "dna"})
        == set()
    )


def test_parser_input_excludes_unavailable_paths_without_losing_metadata(tmp_path):
    vcf = tmp_path / "sample.vcf"
    vcf.write_text("synthetic")
    payload = {
        "asp_id": "panel_a",
        "asp_category": "dna",
        "vcf_files": str(vcf),
        "cnv": "/missing/cnv.json",
        "files": {"vcf_files": {"path": str(vcf)}, "cnv": {"path": "/missing/cnv.json"}},
        "_runtime_files": {"vcf_files": str(vcf), "cnv": "/missing/cnv.json"},
    }
    collection = resolver(panels=[dna_panel()], configurations=[])
    available = validate_declared_file_resources(collection, payload)
    assert available == {"vcf_files"}
    parsed = readable_file_payload(payload, available)
    assert "cnv" not in parsed
    assert "cnv" not in parsed["files"]
    assert "cnv" not in parsed["_runtime_files"]
    assert payload["files"]["cnv"]["path"] == "/missing/cnv.json"
    collection = resolver(
        panels=[dna_panel(required_files=["vcf_files", "cnv"])], configurations=[]
    )
    with pytest.raises(FileNotFoundError, match="not readable: cnv") as failure:
        validate_declared_file_resources(collection, payload)
    assert "/missing/cnv.json" not in str(failure.value)
