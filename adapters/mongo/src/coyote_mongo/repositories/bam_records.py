# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""
BamServiceRepository module for Coyote4
====================================

This module defines the `BamServiceRepository` class used for accessing and managing
BAM service data in MongoDB.

It is part of the MongoDB infrastructure layer.
"""

# -------------------------------------------------------------------------
# Imports
# -------------------------------------------------------------------------
from collections.abc import Mapping
from itertools import batched

from coyote_mongo.repositories.base import BaseRepository


# -------------------------------------------------------------------------
# Class Definition
# -------------------------------------------------------------------------
class BamServiceRepository(BaseRepository):
    """
    Handler for managing BAM service data from the configured BAM database’s `samples` collection.

    This class provides methods to interact with BAM sample data stored in MongoDB,
    including retrieving BAM file paths for specific sample IDs.
    """

    def __init__(self, adapter):
        """
        Initialize the repository with a given adapter and bind the collection.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.bam_samples)

    def ensure_indexes(self) -> None:
        """Create index used by BAM id lookup."""
        self.get_collection().create_index(
            [("id", 1)],
            name="id_1",
            background=True,
        )

    def get_bams(self, sample_ids: Mapping[str, str]) -> dict[str, list[str]]:
        """Return paths by sample ID, retaining path multiplicity and omitting missing IDs."""
        requested = [value for value in sample_ids.values() if isinstance(value, str)]
        by_id: dict[str, list[str]] = {}
        for batch in batched(dict.fromkeys(requested), 128):
            cursor = self.get_collection().find(
                {"id": {"$in": list(batch)}}, {"_id": 0, "id": 1, "bam_path": 1}
            )
            for record in cursor:
                # MongoDB can also match a legacy array containing the requested ID.
                if isinstance(record["id"], str):
                    by_id.setdefault(record["id"], []).append(record["bam_path"])
        paths: dict[str, list[str]] = {}
        for identity in requested:
            if identity in by_id:
                paths.setdefault(identity, []).extend(by_id[identity])
        return paths
