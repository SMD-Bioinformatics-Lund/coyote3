# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Finding inventory uses persisted sample identities and exact environment grants."""

from types import SimpleNamespace

import mongomock
from bson import ObjectId
from coyote_mongo.assay_access import finding_scope_queries


def test_scoped_inventory_uses_ids_even_when_a_sample_name_matches_another_id():
    database = mongomock.MongoClient().synthetic_scope
    allowed_id, denied_id = ObjectId(), ObjectId()
    database.samples.insert_many(
        [
            {"_id": allowed_id, "name": str(denied_id), "asp_id": "dna", "environment": "testing"},
            {
                "_id": denied_id,
                "name": "OTHER_SAMPLE",
                "asp_id": "dna",
                "environment": "validation",
            },
        ]
    )
    database.findings.insert_many(
        [
            {"_id": "allowed", "SAMPLE_ID": str(allowed_id)},
            {"_id": "denied", "SAMPLE_ID": str(denied_id)},
        ]
    )
    adapter = SimpleNamespace(samples_collection=database.samples)
    grants = [{"asp_id": "dna", "environments": ["testing"]}]

    rows = [
        row
        for scope in finding_scope_queries(adapter, grants)
        for row in database.findings.find(scope)
    ]
    assert [row["_id"] for row in rows] == ["allowed"]
    assert (
        sum(
            database.findings.count_documents(scope) for scope in finding_scope_queries(adapter, [])
        )
        == 0
    )
    assert (
        sum(
            database.findings.count_documents(scope)
            for scope in finding_scope_queries(adapter, None)
        )
        == 2
    )


def test_reported_finding_scope_still_uses_the_snapshot_sample_name():
    database = mongomock.MongoClient().synthetic_scope
    database.samples.insert_many(
        [
            {"name": "ALLOWED", "asp_id": "dna", "environment": "testing"},
            {"name": "DENIED", "asp_id": "rna", "environment": "testing"},
            {"name": ["DENIED"], "asp_id": "dna", "environment": "testing"},
            {"name": None, "asp_id": "dna", "environment": "testing"},
        ]
    )
    database.reported.insert_many(
        [{"sample_name": "ALLOWED"}, {"sample_name": "DENIED"}, {}, {"sample_name": None}]
    )
    scopes = finding_scope_queries(
        SimpleNamespace(samples_collection=database.samples),
        [{"asp_id": "dna", "environments": ["testing"]}],
        "sample_name",
    )
    assert [row["sample_name"] for scope in scopes for row in database.reported.find(scope)] == [
        "ALLOWED"
    ]


def test_dashboard_totals_across_broad_grants_deduplicate_names_and_exclude_other_environments():
    from coyote_mongo.repositories.reported_variants import ReportedVariantsRepository
    from coyote_mongo.repositories.variants import VariantsRepository

    db = mongomock.MongoClient().synthetic_scope
    rows = [
        {"_id": i, "name": f"case-{i}", "asp_id": "panel", "environment": "testing"}
        for i in range(1001)
    ]
    db.samples.insert_many(
        [
            *rows,
            {"name": "case-85", "asp_id": "panel", "environment": "testing"},
            {"_id": "out", "name": "outside", "asp_id": "panel", "environment": "clinical"},
        ]
    )
    db.variants.insert_many(
        [{"SAMPLE_ID": str(i), "variant_class": "SNV", "fp": i % 2 == 0} for i in range(1001)]
        + [{"SAMPLE_ID": "out", "variant_class": "SNV", "fp": True}]
    )
    db.reported.insert_many(
        [{"sample_name": r["name"], "tier": 2, "assay": "panel"} for r in rows]
        + [
            {"sample_name": "outside", "tier": 2, "assay": "panel"},
            {"sample_name": "case-85", "tier": 4, "assay": "other"},
        ]
    )
    adapter = SimpleNamespace(
        samples_collection=db.samples,
        variants_collection=db.variants,
        reported_variants_collection=db.reported,
    )
    grants = [{"asp_id": "panel", "environments": ["testing"]}]
    rollup = VariantsRepository(adapter).get_dashboard_variant_counts(assay_access=grants)
    assert (rollup["total_variants"], rollup["by_variant_class"], rollup["fps"]) == (
        1001,
        {"SNV": 1001},
        501,
    )
    tiers = ReportedVariantsRepository(adapter).get_dashboard_tier_stats(assay_access=grants)
    assert tiers["total"] == {"tier1": 0, "tier2": 1001, "tier3": 0, "tier4": 1}
    assert tiers["by_assay"]["panel"]["tier2"] == 1001
    assert tiers["by_assay"]["other"]["tier4"] == 1
