# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Immutable VEP transcript annotation vault repository."""

from __future__ import annotations

from typing import Any

from coyote.contracts.database_versions import vep_genome_build
from pymongo import UpdateOne

from coyote_mongo.repositories.base import BaseRepository

VEP_IDENTITY_FIELDS = (("genome_build", 1), ("simple_id_hash", 1), ("vep_version", 1))
VEP_IDENTITY_INDEX = "genome_build_1_simple_id_hash_1_vep_version_1"


class AnnoVepRepository(BaseRepository):
    """Store all VEP transcript consequences keyed by variant identity and VEP version."""

    def __init__(self, adapter):
        """Bind the VEP transcript annotation vault collection.

        Args:
            adapter: Mongo adapter exposing ``anno_vep_collection``.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.anno_vep_collection)

    def ensure_indexes(self) -> None:
        """Create lookup indexes for transcript backfilling."""
        col = self.get_collection()
        col.create_index(
            list(VEP_IDENTITY_FIELDS),
            name=VEP_IDENTITY_INDEX,
            unique=True,
            background=True,
        )
        col.create_index(
            [("CSQ.Feature", 1), ("vep_version", 1)],
            name="csq_feature_1_vep_version_1",
            background=True,
        )

    def upsert_many(self, docs: list[dict[str, Any]], *, session: Any | None = None) -> int:
        """Insert transcript evidence once per assembly, allele and VEP release."""
        if not docs:
            return 0
        operations: list[UpdateOne] = []
        for doc in docs:
            build = vep_genome_build(doc.get("genome_build"))
            if build is None:
                raise ValueError(
                    "VEP transcript evidence requires a verified genome_build (37 or 38)"
                )
            simple_id_hash = str(doc.get("simple_id_hash") or "").strip()
            vep_version = str(doc.get("vep_version") or "").strip()
            if not simple_id_hash or not vep_version:
                continue
            operations.append(
                UpdateOne(
                    {
                        "genome_build": build,
                        "simple_id_hash": simple_id_hash,
                        "vep_version": vep_version,
                    },
                    {"$setOnInsert": {**doc, "genome_build": build}},
                    upsert=True,
                )
            )
        if not operations:
            return 0
        result = self.bulk_write_atomic(operations, session=session)
        return int(result.upserted_count or 0)

    def get_for_variant(
        self, *, genome_build: int, simple_id_hash: str, vep_version: str
    ) -> dict[str, Any] | None:
        """Return evidence from the requested assembly and release only."""
        build = vep_genome_build(genome_build)
        if build is None:
            return None
        return self.get_collection().find_one(
            {
                "genome_build": build,
                "simple_id_hash": str(simple_id_hash),
                "vep_version": str(vep_version),
            }
        )
