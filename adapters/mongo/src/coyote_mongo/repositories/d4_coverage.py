# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""
D4CoverageRepository module for managing D4 coverage data
=================================================

This module provides the `D4CoverageRepository` class for interacting with
panel-level sample coverage data stored in MongoDB.

It is part of the MongoDB infrastructure layer.
"""

# -------------------------------------------------------------------------
# Imports
# -------------------------------------------------------------------------
from coyote.contracts.operations import OperationResult

from coyote_mongo.repositories.base import BaseRepository
from coyote_mongo.results import operation_from_delete


# -------------------------------------------------------------------------
# Class Definition
# -------------------------------------------------------------------------
class D4CoverageRepository(BaseRepository):
    """
    A repository class for managing sample panel coverage data.

    This class provides methods to interact with the configured panel coverage
    collection in MongoDB, allowing retrieval and deletion by sample identifier.

    It acts as an interface between the application and the database, ensuring proper
    handling of coverage data for downstream analysis and reporting.
    """

    def __init__(self, adapter):
        """
        Initialize the repository with a given adapter and bind the collection.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.d4_coverage_collection)

    def ensure_indexes(self) -> None:
        """Create indexes used by historical coverage lookup/delete paths."""
        col = self.get_collection()
        col.create_index(
            [("SAMPLE_ID", 1)],
            name="SAMPLE_ID_1",
            background=True,
        )
        col.create_index([("sample", 1)], name="sample_1", background=True)

    def get_sample_coverage(self, sample_id: str, genes: set[str] | None = None) -> dict | None:
        """Read the stored document, or project only the requested gene designs.

        An empty scope needs no read. Symbols that cannot be expressed as a Mongo
        field path are matched literally after fetching the gene map.
        """
        if genes is None:
            return self.get_collection().find_one({"SAMPLE_ID": sample_id})
        if not genes:
            return {}
        projection = {"genes": 1, "_id": 0}
        if len(genes) <= 1000 and all(
            gene and "." not in gene and "$" not in gene and "\x00" not in gene for gene in genes
        ):
            projection = {f"genes.{gene}": 1 for gene in genes}
            projection["_id"] = 0
        record = self.get_collection().find_one({"SAMPLE_ID": sample_id}, projection) or {}
        measured = record.get("genes") or {}
        return {"genes": {symbol: value for symbol, value in measured.items() if symbol in genes}}

    def delete_sample_coverage(self, sample_oid: str) -> OperationResult:
        """
        Delete coverage data for a sample.

        This method deletes coverage data for the provided `SAMPLE_ID`.

        Args:
         sample_oid (str): The ID of the sample whose coverage data is to be deleted.

        Returns:
         Structured write result for the delete.
        """
        return operation_from_delete(self.delete_many_atomic({"SAMPLE_ID": sample_oid}))
