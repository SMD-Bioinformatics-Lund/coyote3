# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Workspace reads and writes use distinct grants and the current sample scope."""

from types import SimpleNamespace
from uuid import uuid4

import mongomock
import pytest
from api_test_support.mongo_settings import mongo_runtime
from api_test_support.writes import repository_writes  # noqa: F401
from coyote.application.editing import DocumentEditing
from coyote.application.operations.editing import DocumentEditors, EditableResource
from coyote.application.operations.samples import Sample
from coyote.domain.exceptions import AppError
from coyote_mongo.repositories.edit_leases import MongoEditLeaseRepository

pytest_plugins = ["api_test_support.sdk_runtime"]


def test_scoped_viewer_reads_workspace_without_gaining_mutation_permissions(sdk):
    sdk.grants.clear()
    sdk.grants.add("sample:view")
    catalog = sdk.services.catalog.return_value
    catalog.edit_context_payload.return_value = {"sample": sdk.sample, "comments": []}
    reference = Sample(sdk.runtime, sdk.services, "demo")
    assert reference.edit_context()["sample"]["name"] == "SYNTHETIC_001"
    with pytest.raises(AppError) as denied:
        reference.apply_genelists({"form_data": {"snvlists": []}})
    assert denied.value.status_code == 403
    assert sdk.services.catalog.call_count == 1


@pytest.mark.parametrize("grants", [set(), {"sample:edit:own"}])
def test_workspace_requires_explicit_read_permission(sdk, grants):
    sdk.grants.clear()
    sdk.grants.update(grants)
    with pytest.raises(AppError) as denied:
        Sample(sdk.runtime, sdk.services, "demo").edit_context()
    assert denied.value.status_code == 403
    sdk.services.catalog.assert_not_called()


def test_viewer_cannot_read_another_sample_environment(sdk):
    sdk.grants.clear()
    sdk.grants.add("sample:view")
    sdk.sample["environment"] = "production"
    with pytest.raises(AppError) as denied:
        Sample(sdk.runtime, sdk.services, "demo").edit_context()
    assert denied.value.status_code == 403
    sdk.services.catalog.assert_not_called()


@pytest.mark.usefixtures("repository_writes")
@pytest.mark.parametrize(
    "operation,args",
    [
        ("apply_genelists", ({"isgl_ids": []},)),
        ("save_adhoc_genes", ({"genes": "TP53"},)),
        ("clear_adhoc_genes", ()),
    ],
)
def test_gene_selection_respects_an_open_filter_editor(sdk, operation, args):
    leases = DocumentEditing(
        MongoEditLeaseRepository(
            SimpleNamespace(app=mongo_runtime(), coyote_db=mongomock.MongoClient().test)
        )
    )
    sdk.runtime.document_editing = leases
    resource = EditableResource("sample:edit:own", sdk.lookup, "_id", sample_scoped=True)
    sdk.runtime.edit_guard = DocumentEditors(
        sdk.runtime, {"sample-filters": resource}
    ).require_owner
    other_editor = uuid4()
    leases.acquire("sample-filters", sdk.sample["_id"], owner="other", editor_id=other_editor)
    sample = Sample(sdk.runtime, sdk.services, "demo")
    action = getattr(sample, operation)
    with pytest.raises(AppError) as denied:
        action(*args, target="snv")
    assert denied.value.status_code == 409
    sdk.services.catalog.assert_not_called()
    leases.release("sample-filters", sdk.sample["_id"], owner="other", editor_id=other_editor)
    getattr(sdk.services.catalog.return_value, operation).return_value = {"status": "ok"}
    assert action(*args, target="snv") == {"status": "ok"}
