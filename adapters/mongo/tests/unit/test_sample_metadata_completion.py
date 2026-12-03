# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Missing-value updates preserve clinical values and guard the reviewed revision."""

from types import SimpleNamespace
from unittest.mock import Mock

import mongomock
import pytest
from bson import ObjectId
from coyote.contracts.sample_completion import SampleMetadataCompletion
from coyote.domain.exceptions import AppError
from coyote_mongo.repositories import samples
from mongo_test_support.settings import mongo_runtime
from pydantic import ValidationError


@pytest.fixture
def store(monkeypatch):
    client = mongomock.MongoClient()
    collection = client.synthetic.samples
    repo = samples.SampleRepository(
        SimpleNamespace(client=client, samples_collection=collection, app=mongo_runtime())
    )
    sid = collection.insert_one(
        {
            "_id": ObjectId(),
            "version": 1,
            "paired": True,
            "case": {"ffpe": False, "reads": 0},
            "control": None,
        }
    ).inserted_id
    audit = Mock()
    monkeypatch.setattr(samples, "run_transaction", lambda client, persist: persist(None))
    monkeypatch.setattr(samples, "enqueue_audit", audit)
    return repo, collection, sid, audit


def completion(section, field, value, version=1):
    return SampleMetadataCompletion(
        section=section, field=field, value=value, expected_version=version
    )


def test_fill_initializes_absent_specimen_and_writes_linked_id_once(store):
    repo, collection, sid, audit = store
    req = completion("control", "id", "SYNTHETIC_02")
    repo.complete_metadata(str(sid), req)
    row = collection.find_one({"_id": sid})
    assert row["control"]["id"] == row["control_id"] == "SYNTHETIC_02"
    assert row["case"] == {"ffpe": False, "reads": 0}
    assert row["version"] == 2
    assert audit.call_args.kwargs["metadata"]["updated_fields"] == ["control", "control_id"]
    assert audit.call_args.kwargs["resource_id"] == str(sid)
    assert audit.call_args.kwargs["actor"] == row["updated_by"]
    for duplicate in (req, completion("control", "id", "DIFFERENT", version=2)):
        with pytest.raises(AppError) as conflict:
            repo.complete_metadata(str(sid), duplicate)
        assert conflict.value.status_code == 409
    assert audit.call_count == 1
    assert collection.find_one({"_id": sid}) == row


@pytest.mark.parametrize(("field", "replacement"), [("ffpe", True), ("reads", 1)])
def test_false_and_zero_are_recorded_values(store, field, replacement):
    repo, collection, sid, audit = store
    with pytest.raises(AppError) as conflict:
        repo.complete_metadata(str(sid), completion("case", field, replacement))
    assert conflict.value.status_code == 409
    assert collection.find_one({"_id": sid})["version"] == 1
    audit.assert_not_called()


def test_sequencing_completion_uses_platform_capabilities(store):
    repo, collection, sid, audit = store
    with pytest.raises(AppError) as invalid:
        repo.complete_metadata(str(sid), completion("sample", "read_mode", "PE"))
    assert invalid.value.status_code == 422
    repo.complete_metadata(str(sid), completion("sample", "platform", "Illumina"))
    row = collection.find_one({"_id": sid})
    assert (row["platform"], row["read_technology"]) == ("illumina", "short_read")
    assert audit.call_count == 1


def test_unpaired_control_and_existing_top_level_identity_are_protected(store):
    repo, collection, sid, audit = store
    collection.update_one({"_id": sid}, {"$set": {"case_id": "SYNTHETIC", "paired": False}})
    for section in ("control", "case"):
        with pytest.raises(AppError):
            repo.complete_metadata(str(sid), completion(section, "id", "OTHER"))
    audit.assert_not_called()


@pytest.mark.parametrize(
    ("section", "field", "value"),
    [
        ("sample", "genome_build", "38"),
        ("case", "pipeline", "unknown"),
        ("case", "ffpe", "false"),
        ("case", "reads", True),
        ("case", "clarity_id", "  "),
        ("case", "purity", 50),
    ],
)
def test_completion_contract_rejects_unsupported_inputs(section, field, value):
    with pytest.raises(ValidationError):
        completion(section, field, value)
