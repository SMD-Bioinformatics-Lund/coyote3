# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Read-only access to installed knowledgebase release metadata."""

from __future__ import annotations

from typing import Any

from coyote.contracts.schemas.reference import total_record_count

from coyote_mongo.repositories.base import BaseRepository


def _recorded_count(value: Any) -> int | None:
    """Read a nonnegative manifest count, including older numeric strings."""
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        value = int(value)
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


class KnowledgebaseVersionRepository(BaseRepository):
    """Expose sanitized active release manifests from the knowledgebase database."""

    def __init__(self, adapter: Any) -> None:
        """Bind installed knowledgebase release metadata.

        Args:
            adapter: Mongo adapter exposing ``knowledgebase_versions_collection``.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.knowledgebase_versions_collection)

    def ensure_indexes(self) -> None:
        """Index source lookups, the active release inventory and the publication cursor."""
        self.get_collection().create_index(
            [("source", 1), ("status", 1)], name="source_status", background=True
        )
        self.get_collection().create_index([("status", 1), ("source", 1)], name="status_source")
        self.get_collection().create_index(
            [("published_at", 1), ("_id", 1)], name="publication_notification_cursor"
        )

    def list_active_releases(self) -> list[dict[str, Any]]:
        """Return active versions and aggregate per-release collection counts."""
        projection = {
            "_id": 0,
            "source": 1,
            "release": 1,
            "status": 1,
            "published_at": 1,
            "collections.name": 1,
            "collections.documents": 1,
        }
        rows = self.get_collection().find({"status": "active"}, projection).sort("source", 1)
        releases = []
        for row in rows:
            manifest = row.get("collections")
            if not isinstance(manifest, list):
                manifest = []
            collections: list[dict[str, Any]] = [
                {
                    "name": str(item.get("name") or ""),
                    "records": _recorded_count(item.get("documents")),
                }
                for item in manifest
                if isinstance(item, dict) and item.get("name")
            ]
            releases.append(
                {
                    "source": str(row.get("source") or ""),
                    "release": str(row.get("release") or "unknown"),
                    "status": "active",
                    "published_at": row.get("published_at"),
                    "records": (
                        total_record_count(item["records"] for item in collections)
                        if collections and len(collections) == len(manifest)
                        else None
                    ),
                    "collections": collections,
                }
            )
        return releases
