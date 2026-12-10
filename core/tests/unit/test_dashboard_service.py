"""Unit tests for dashboard service calculations and scope behavior."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from coyote.application.dashboard.analytics import DashboardService
from coyote.domain.common.dashboard import (
    format_panel_gene_stats,
    panel_asp_ids,
    summarize_panel_gene_stats,
)


class _DashboardBackendStub:
    def __init__(self) -> None:
        self.user_doc = {
            "role": "analyst",
            "roles": ["analyst"],
            "assays": ["A1"],
            "assay_access": [{"asp_id": "A1", "environments": ["production"]}],
            "assay_groups": ["G1"],
        }

    def count_users(self):
        return 10

    def count_roles(self, is_active=None):  # noqa: ARG002
        return 3

    def count_asps(self, is_active=None):  # noqa: ARG002
        return 4

    def count_aspcs(self, is_active=None):  # noqa: ARG002
        return 5

    def get_dashboard_analysis_type_rollup(self, *, asp_ids):
        if asp_ids != ["A1"]:
            return []
        return [
            {"analysis_type": "SNV", "enabled": 2, "reportable": 2},
            {"analysis_type": "CNV", "enabled": 2, "reportable": 1},
        ]

    def count_isgls(self, is_active=None):  # noqa: ARG002
        return 6

    def get_dashboard_user_rollup(self):
        return {
            "users_total": 12,
            "users_active": 10,
            "role_user_counts": {"admin": 1},
            "profession_role_matrix": {"clinician": {"admin": 1}},
        }

    def get_dashboard_isgl_visibility(self):
        return {
            "public_total": 2,
            "private_total": 3,
            "adhoc_total": 1,
            "public_only": 1,
            "private_only": 2,
            "adhoc_only": 0,
            "public_private": 1,
            "public_adhoc": 0,
            "private_adhoc": 0,
            "public_private_adhoc": 0,
            "overlap_total": 1,
            "extra_visibility_counts": {},
        }

    def get_user_by_id(self, _id):  # noqa: ARG002
        return self.user_doc

    def resolve_active_asp_ids_for_scope(self, asp_ids, groups):  # noqa: ARG002
        return ["A2"]

    def get_dashboard_sample_rollup(self, asp_ids=None, *, assay_access=None):
        if asp_ids is None:
            return {
                "total_samples": 100,
                "analysed_samples": 75,
                "pending_samples": 25,
                "sample_stats": {"all": 100},
            }
        return {"user_samples_stats": {"scoped": len(asp_ids)}}

    def get_dashboard_variant_counts(self, *, assay_access=None):
        return {
            "total_variants": 2000,
            "snv": 2000,
            "small_variants": 2000,
            "total_snps": 1700,
            "fps": 100,
            "by_variant_class": {"SNV": 1700, "INDEL": 300},
        }

    def get_total_cnv_count(self, *, assay_access=None):
        return 40

    def get_total_transloc_count(self, *, assay_access=None):
        return 12

    def get_total_fusion_count(self, *, assay_access=None):
        return 8

    def get_unique_blacklist_count(self):
        return 50

    def get_dashboard_tier_stats(self, *, assay_access=None):
        return {"total": {"tier1": 10, "tier2": 5, "tier3": 3, "tier4": 1}}

    def get_dashboard_classification_stats(self):
        return {"total": {"tier1": 20, "tier2": 7, "tier3": 6, "tier4": 4}}

    def get_dashboard_top_tiered_genes(self, *, limit=15):
        assert limit == 15
        return [
            {
                "gene": "TP53",
                "total": 12,
                "tier1": 3,
                "tier2": 4,
                "tier3": 4,
                "tier4": 1,
                "nomenclatures": ["p", "c"],
            }
        ]

    def get_all_asps_unique_gene_count(self):
        return 1234

    def get_all_asp_gene_counts(self):
        return [
            {
                "asp_id": "A1",
                "display_name": "Assay 1",
                "asp_group": "hematology",
                "asp_family": "panel-dna",
                "accredited": True,
                "covered_genes_count": 42,
                "germline_genes_count": 7,
            },
            {
                "asp_id": "WGS1",
                "display_name": "TumWGS",
                "asp_group": "tumwgs",
                "asp_family": "wgs",
                "covered_genes_count": 1000,
                "germline_genes_count": 500,
            },
        ]

    def get_dashboard_isgl_association(self):
        return {"pairs": [{"isgl": "I1", "asp": "A1"}]}


def _noop_handler(**methods):
    defaults = {
        "count_users": lambda: 0,
        "count_roles": lambda is_active=None: 0,
        "count_asps": lambda is_active=None: 0,
        "count_aspcs": lambda is_active=None: 0,
        "get_dashboard_analysis_type_rollup": lambda asp_ids: [],
        "count_isgls": lambda is_active=None: 0,
        "get_dashboard_user_rollup": lambda: {},
        "get_dashboard_visibility_rollup": lambda: {},
        "user_with_id": lambda _id: {},
        "resolve_active_asp_ids_for_scope": lambda asp_ids=None, groups=None: [],
        "get_dashboard_sample_rollup": lambda asp_ids=None: {},
        "get_dashboard_variant_counts": lambda: {},
        "get_total_cnv_count": lambda: 0,
        "get_total_transloc_count": lambda: 0,
        "get_total_fusion_count": lambda: 0,
        "get_unique_blacklist_count": lambda: 0,
        "get_dashboard_tier_stats": lambda: {},
        "get_dashboard_classification_stats": lambda: {},
        "get_dashboard_top_tiered_genes": lambda limit=15: [],
        "get_all_asps_unique_gene_count": lambda: 0,
        "get_all_asp_gene_counts": lambda: {},
        "get_dashboard_assay_association_rollup": lambda: {},
    }
    defaults.update(methods)
    return SimpleNamespace(**defaults)


class _CacheStub:
    def __init__(self) -> None:
        self.values: dict[str, object] = {}

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value, timeout=0):  # noqa: ARG002
        self.values[key] = value

    def add(self, key, value, timeout=0):  # noqa: ARG002
        if key in self.values:
            return False
        self.values[key] = value
        return True

    def delete(self, key):
        self.values.pop(key, None)


def _dashboard_service(backend=None, cache=None) -> DashboardService:
    backend = backend or _DashboardBackendStub()
    return DashboardService(
        user_repository=_noop_handler(
            count_users=backend.count_users,
            user_with_id=backend.get_user_by_id,
            get_dashboard_user_rollup=backend.get_dashboard_user_rollup,
        ),
        roles_repository=_noop_handler(count_roles=backend.count_roles),
        assay_panel_repository=_noop_handler(
            count_asps=backend.count_asps,
            resolve_active_asp_ids_for_scope=backend.resolve_active_asp_ids_for_scope,
            get_all_asps_unique_gene_count=backend.get_all_asps_unique_gene_count,
            get_all_asp_gene_counts=backend.get_all_asp_gene_counts,
        ),
        assay_configuration_repository=_noop_handler(
            count_aspcs=backend.count_aspcs,
            get_dashboard_analysis_type_rollup=backend.get_dashboard_analysis_type_rollup,
        ),
        gene_list_repository=_noop_handler(
            count_isgls=backend.count_isgls,
            get_dashboard_visibility_rollup=backend.get_dashboard_isgl_visibility,
            get_dashboard_assay_association_rollup=backend.get_dashboard_isgl_association,
        ),
        sample_repository=_noop_handler(
            get_dashboard_sample_rollup=backend.get_dashboard_sample_rollup
        ),
        variant_repository=_noop_handler(
            get_dashboard_variant_counts=backend.get_dashboard_variant_counts,
        ),
        copy_number_variant_repository=_noop_handler(
            get_total_cnv_count=backend.get_total_cnv_count
        ),
        translocation_repository=_noop_handler(
            get_total_transloc_count=backend.get_total_transloc_count
        ),
        fusion_repository=_noop_handler(get_total_fusion_count=backend.get_total_fusion_count),
        blacklist_repository=_noop_handler(
            get_unique_blacklist_count=backend.get_unique_blacklist_count
        ),
        annotation_repository=_noop_handler(
            get_dashboard_classification_stats=backend.get_dashboard_classification_stats,
            get_dashboard_top_tiered_genes=backend.get_dashboard_top_tiered_genes,
        ),
        reported_variant_repository=_noop_handler(
            get_dashboard_tier_stats=backend.get_dashboard_tier_stats
        ),
        cache=cache,
    )


def test_build_isgl_visibility_counts_combinations():
    service = _dashboard_service(backend=_DashboardBackendStub())
    rows = [
        {"is_public": True, "is_private": False, "adhoc": False, "is_research": True},
        {"is_public": False, "is_private": True, "adhoc": False},
        {"is_public": True, "is_private": True, "adhoc": False},
        {"is_public": False, "is_private": False, "adhoc": True},
    ]

    payload = service.build_isgl_visibility(rows)

    assert payload["public_total"] == 2
    assert payload["private_total"] == 2
    assert payload["adhoc_total"] == 1
    assert payload["public_only"] == 1
    assert payload["private_only"] == 1
    assert payload["public_private"] == 1
    assert payload["extra_visibility_counts"]["is_research"] == 1


def test_resolve_scope_assays_admin_returns_none():
    backend = _DashboardBackendStub()
    backend.user_doc = {"role": "admin", "roles": ["superuser"], "assays": [], "assay_groups": []}
    service = _dashboard_service(backend=backend)
    user = SimpleNamespace(id="u1", role="admin", roles=["admin"], asp_ids=[], asp_groups=[])

    assert service.resolve_scope_assays(user=user) is None


def test_resolve_scope_assays_returns_combined_assays():
    service = _dashboard_service(backend=_DashboardBackendStub())
    user = SimpleNamespace(
        id="u1", role="analyst", roles=["analyst"], asp_ids=["A1"], asp_groups=["G1"]
    )

    payload = service.resolve_scope_assays(user=user)

    assert payload == ["A1"]


def test_metric_builders_calculate_dashboard_values(monkeypatch):
    service = _dashboard_service(backend=_DashboardBackendStub())
    user = SimpleNamespace(
        id="u1", role="admin", roles=["superuser"], asp_ids=["A1"], asp_groups=["G1"]
    )
    monkeypatch.setattr(service, "build_admin_insights", lambda: {"counts": {"users_total": 12}})

    payload = {}
    quality_stats = {}
    for metric in (
        "samples",
        "findings",
        "top_tiered_genes",
        "panels",
        "clinical_configuration",
        "resources",
    ):
        metric_payload = service.metric_payload(metric, user=user, force=True)
        quality_stats.update(metric_payload.get("quality_stats", {}))
        payload.update(metric_payload)
    payload["quality_stats"] = quality_stats

    assert payload["total_samples"] == 100
    assert payload["analysed_samples"] == 75
    assert payload["variant_stats"]["blacklisted"] == 50
    assert payload["variant_stats"]["snv"] == 2000
    assert payload["variant_stats"]["cnv"] == 40
    assert payload["variant_stats"]["fusion"] == 8
    assert payload["variant_stats"]["translocation"] == 12
    assert payload["variant_stats"]["reported_findings"] == 19
    assert payload["variant_stats"]["pathogenic"] == 27
    assert payload["variant_stats"]["vus"] == 6
    assert payload["variant_stats"]["tier4"] == 4
    assert payload["variant_stats"]["reported_findings"] == 19
    assert payload["variant_stats"]["by_variant_class"]["INDEL"] == 300
    assert payload["assay_gene_stats_grouped"]["hematology"][0]["covered_genes_count"] == 42
    assert payload["assay_gene_stats_grouped"]["hematology"][0]["germline_genes_count"] == 7
    assert list(payload["panel_gene_stats_grouped"]) == ["hematology"]
    assert payload["panel_portfolio"] == {
        "active_panels": 1,
        "assay_groups": 1,
        "covered_gene_assignments": 42,
        "germline_gene_assignments": 7,
        "accredited_panels": 1,
    }
    assert payload["panel_analysis_capabilities"] == [
        {"analysis_type": "SNV", "enabled": 2, "reportable": 2},
        {"analysis_type": "CNV", "enabled": 2, "reportable": 1},
    ]
    assert payload["top_tiered_genes"][0] == {
        "gene": "TP53",
        "total": 12,
        "tier1": 3,
        "tier2": 4,
        "tier3": 4,
        "tier4": 1,
        "nomenclatures": ["p", "c"],
    }
    assert payload["quality_stats"]["analysed_rate_percent"] == 75.0
    assert payload["quality_stats"]["fp_rate_percent"] == 5.0
    assert payload["admin_insights"]["counts"]["users_total"] == 12
    assert payload["dashboard_meta"]["scope_assays"] == ["A1"]


def test_metric_payload_reads_cached_value_without_running_aggregation(monkeypatch):
    cache = _CacheStub()
    service = _dashboard_service(backend=_DashboardBackendStub(), cache=cache)
    user = SimpleNamespace(id="u1", role="admin", roles=["superuser"], asp_ids=[], asp_groups=[])
    first = service.metric_payload("samples", user=user)
    monkeypatch.setattr(
        service.sample_repository,
        "get_dashboard_sample_rollup",
        lambda **_kwargs: pytest.fail("a fresh metric must be served from Redis"),
    )
    payload = service.metric_payload("samples", user=user)

    assert payload["total_samples"] == first["total_samples"]
    assert payload["metric_meta"]["cache_hit"] is True
    assert payload["metric_meta"]["stale"] is False


def test_sample_rollup_and_cache_key_use_one_grant_read_even_if_assignments_change(monkeypatch):
    backend = _DashboardBackendStub()
    limited = {"assay_access": [{"asp_id": "panel", "environments": ["stage"]}]}
    unrestricted = {"roles": ["superuser"]}
    backend.user_doc = limited
    cache = _CacheStub()
    service = _dashboard_service(backend=backend, cache=cache)
    user = SimpleNamespace(id="reviewer", roles=[], assay_access=limited["assay_access"])
    get_cache = cache.get

    def change_grants_during_lookup(key):
        backend.user_doc = unrestricted
        return get_cache(key)

    monkeypatch.setattr(cache, "get", change_grants_during_lookup)
    reads = []

    def sample_rollup(*, assay_access):
        reads.append(assay_access)
        environments = ["stage", "production"]
        allowed = (
            environments
            if assay_access is None
            else [env for row in assay_access for env in row["environments"]]
        )
        return {
            "total_samples": len(allowed),
            "recent_samples": [{"name": env} for env in allowed],
        }

    monkeypatch.setattr(service.sample_repository, "get_dashboard_sample_rollup", sample_rollup)
    first = service.metric_payload("samples", user=user)
    assert first["total_samples"] == 1
    assert first["user_scope_summary"]["recent_samples"] == [{"name": "stage"}]
    monkeypatch.setattr(cache, "get", get_cache)
    backend.user_doc = limited
    assert service.metric_payload("samples", user=user)["metric_meta"]["cache_hit"] is True
    backend.user_doc = {"assay_access": []}
    revoked = service.metric_payload("samples", user=user)
    assert revoked["total_samples"] == 0 and revoked["user_scope_summary"]["recent_samples"] == []
    assert reads == [limited["assay_access"], []]


def test_dashboard_cache_separates_reviewers_with_oppositely_paired_grants(monkeypatch):
    backend = _DashboardBackendStub()
    assignments = {
        "one": [
            {"asp_id": "panel-a", "environments": ["production"]},
            {"asp_id": "panel-b", "environments": ["testing"]},
        ],
        "two": [
            {"asp_id": "panel-a", "environments": ["testing"]},
            {"asp_id": "panel-b", "environments": ["production"]},
        ],
    }
    backend.get_user_by_id = lambda identity: {"assay_access": assignments[identity]}
    service = _dashboard_service(backend=backend, cache=_CacheStub())

    def sample_rollup(*, assay_access):
        return {
            "recent_samples": [
                {"name": f"{row['asp_id']}-{env}"}
                for row in assay_access
                for env in row["environments"]
            ]
        }

    monkeypatch.setattr(service.sample_repository, "get_dashboard_sample_rollup", sample_rollup)
    expected = {
        "one": ["panel-a-production", "panel-b-testing"],
        "two": ["panel-a-testing", "panel-b-production"],
    }
    for identity, cached in [("one", False), ("two", False), ("two", True), ("one", True)]:
        actor = SimpleNamespace(id=identity, roles=["analyst"], assay_access=assignments[identity])
        payload = service.metric_payload("samples", user=actor)
        assert payload["metric_meta"]["cache_hit"] is cached
        assert (
            sorted(row["name"] for row in payload["user_scope_summary"]["recent_samples"])
            == expected[identity]
        )


def test_metric_invalidation_marks_cached_value_stale_and_force_refreshes():
    cache = _CacheStub()
    user = SimpleNamespace(id="u1", role="admin", roles=["superuser"], asp_ids=[], asp_groups=[])
    service = _dashboard_service(backend=_DashboardBackendStub(), cache=cache)
    first = service.metric_payload("findings", user=user)
    service.metric_cache.invalidate(["findings"])

    stale = service.metric_payload("findings", user=user)
    refreshed = service.metric_payload("findings", user=user, force=True)

    assert first["metric_meta"]["cache_hit"] is False
    assert stale["metric_meta"]["cache_hit"] is True
    assert stale["metric_meta"]["stale"] is True
    assert refreshed["metric_meta"]["cache_hit"] is False
    assert refreshed["metric_meta"]["stale"] is False


def test_panel_gene_stats_exclude_wgs_and_wts_families():
    rows = [
        {
            "asp_id": "dna",
            "asp_group": "solid",
            "asp_family": "panel-dna",
            "covered_genes_count": 500,
        },
        {
            "asp_id": "rna",
            "asp_group": "solid",
            "asp_family": "panel-rna",
            "covered_genes_count": 160,
        },
        {"asp_id": "wgs", "asp_group": "tumwgs", "asp_family": "wgs", "covered_genes_count": 20000},
        {"asp_id": "wts", "asp_group": "wts", "asp_family": "wts", "covered_genes_count": 20000},
    ]

    grouped = format_panel_gene_stats(rows)
    summary = summarize_panel_gene_stats(rows)

    assert [row["asp_id"] for row in grouped["solid"]] == ["dna", "rna"]
    assert "tumwgs" not in grouped
    assert "wts" not in grouped
    assert summary["active_panels"] == 2
    assert summary["covered_gene_assignments"] == 660


def test_panel_asp_ids_exclude_non_panel_families():
    assert panel_asp_ids(
        [
            {"asp_id": "demo-solid_gmsv3", "asp_family": "panel-dna"},
            {"asp_id": "tumwgs_solid", "asp_family": "wgs"},
            {"asp_id": "fusion", "asp_family": "wts"},
        ]
    ) == ["demo-solid_gmsv3"]
