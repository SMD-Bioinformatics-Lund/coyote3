"""Behavioral tests for immutable versioned VEP annotation evidence."""

from __future__ import annotations

from types import SimpleNamespace

import mongomock
import pytest
from coyote_mongo.repositories.anno_vep import AnnoVepRepository
from mongo_test_support.settings import mongo_runtime


def _repository() -> AnnoVepRepository:
    database = mongomock.MongoClient()["coyote4_test"]
    return AnnoVepRepository(
        SimpleNamespace(app=mongo_runtime(), anno_vep_collection=database.anno_vep)
    )


def test_vep_evidence_is_immutable_per_variant_and_release(
    monkeypatch,
) -> None:
    """A duplicate release is represented by a set-on-insert-only operation."""
    repository = _repository()
    operations = []

    def capture_bulk_write(values, **_kwargs):
        operations.extend(values)
        return SimpleNamespace(upserted_count=2)

    monkeypatch.setattr(repository, "bulk_write_atomic", capture_bulk_write)

    initial = {
        "genome_build": 37,
        "simple_id_hash": "variant-one",
        "vep_version": "103",
        "CSQ": [{"Feature": "NM_000546.6", "SYMBOL": "TP53"}],
    }
    assert repository.upsert_many([initial, {**initial, "genome_build": 38}]) == 2
    assert [operation._filter for operation in operations] == [
        {"genome_build": 37, "simple_id_hash": "variant-one", "vep_version": "103"},
        {"genome_build": 38, "simple_id_hash": "variant-one", "vep_version": "103"},
    ]
    assert all("$setOnInsert" in operation._doc for operation in operations)
    assert all("$set" not in operation._doc for operation in operations)


def test_read_evidence_only_from_requested_build_and_release():
    repository = _repository()
    repository.ensure_indexes()
    identity = {"simple_id_hash": "same-allele", "vep_version": "103"}
    collection = repository.get_collection()
    collection.insert_many(
        [
            {**identity, "CSQ": [{"Feature": "unverified"}]},
            {**identity, "genome_build": 37, "CSQ": [{"Feature": "transcript-37"}]},
            {**identity, "genome_build": 38, "CSQ": [{"Feature": "transcript-38"}]},
        ]
    )
    for build in (37, 38):
        assert repository.get_for_variant(genome_build=build, **identity)["CSQ"] == [
            {"Feature": f"transcript-{build}"}
        ]
    assert (
        repository.get_for_variant(genome_build=38, simple_id_hash="same-allele", vep_version="110")
        is None
    )
    collection.delete_one({**identity, "genome_build": 38})
    assert repository.get_for_variant(genome_build=38, **identity) is None
    with pytest.raises(ValueError, match="genome_build"):
        repository.upsert_many([identity])
