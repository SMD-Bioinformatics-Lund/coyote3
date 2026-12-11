# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""
VariantsRepository module for Coyote4
==================================

This module defines the `VariantsRepository` class used for accessing and managing
variant data in MongoDB.
It is part of the MongoDB infrastructure layer.
"""

# -------------------------------------------------------------------------
# Imports
# -------------------------------------------------------------------------
from collections import OrderedDict
from collections.abc import Callable, Iterable, Iterator, Mapping
from itertools import batched, chain
from threading import Lock
from typing import Any

from bson import BSON
from bson.objectid import ObjectId
from coyote.application.common.assay_config import SAMPLE_CONFIGURATION_FIELDS
from coyote.contracts.operations import OperationResult
from coyote.domain.dna.variant_identity import (
    build_simple_id_hash_from_simple_id,
    ensure_variant_identity_fields,
    normalize_simple_id,
)
from coyote.domain.selection import Selection
from pymongo.errors import OperationFailure

from coyote_mongo.assay_access import (
    restrict_assay_access,
    scoped_finding_rows,
)
from coyote_mongo.connections import supports_snapshot_reads
from coyote_mongo.persistence import require_object_id
from coyote_mongo.records import application_record, storage_record
from coyote_mongo.repositories.base import BaseRepository
from coyote_mongo.repositories.finding_comment_owner import FindingCommentOwnerMixin
from coyote_mongo.results import operation_from_delete, operation_from_update
from coyote_mongo.selection import compile_selection


# -------------------------------------------------------------------------
# Class Definition
# -------------------------------------------------------------------------
class VariantsRepository(FindingCommentOwnerMixin, BaseRepository):
    """
    VariantsRepository is a class for managing variant data in the database.

    This class provides methods to perform CRUD operations, manage comments,
    and handle specific flags (e.g., `interesting`, `false positive`, `irrelevant`) for variants.
    It also includes utility methods for retrieving annotations, counting unique variants,
    and deleting variants associated with a sample.
    """

    finding_type = "small_variant"

    def __init__(self, adapter):
        """
        Initialize the repository with a given adapter and bind the collection.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.variants_collection)
        # Keep only process-local query fingerprints and read strategies, never results.
        self._single_batch_reads: OrderedDict[int, bool] = OrderedDict()
        self._read_strategy_lock = Lock()

    def _remember_single_batch(self, fingerprint: int, fits: bool) -> None:
        """Bound read-strategy hints shared by concurrent requests to this repository."""
        with self._read_strategy_lock:
            self._single_batch_reads[fingerprint] = fits
            self._single_batch_reads.move_to_end(fingerprint)
            if len(self._single_batch_reads) > 256:
                self._single_batch_reads.popitem(last=False)

    @staticmethod
    def _case_af_value(sample_info: Mapping[str, Any]) -> float:
        """Extract case AF for a cross-sample match."""
        for gt in sample_info.get("GT") or []:
            if str(gt.get("type") or "").strip().lower() != "case":
                continue
            try:
                return float(gt.get("AF") or 0.0)
            except (TypeError, ValueError):
                return 0.0
        return 0.0

    def ensure_indexes(self) -> None:
        """
        Create required indexes for variant-heavy read paths.

        Safe to call multiple times; MongoDB keeps existing indexes.
        """
        col = self.get_collection()
        col.create_index(
            [("simple_id_hash", 1), ("simple_id", 1)],
            name="simple_id_hash_1_simple_id_1",
            background=True,
            partialFilterExpression={
                "simple_id_hash": {"$exists": True, "$type": "string"},
                "simple_id": {"$exists": True, "$type": "string"},
            },
        )
        # Non-partial lookup index for Mongo planner reliability on equality predicates.
        col.create_index(
            [("simple_id_hash", 1), ("simple_id", 1)],
            name="ix_simple_id_hash_simple_id_lookup",
            background=True,
        )
        col.create_index(
            [("simple_id_hash", 1), ("simple_id", 1), ("SAMPLE_ID", 1)],
            name="simple_id_hash_1_simple_id_1_sample_id_1",
            background=True,
            partialFilterExpression={
                "simple_id_hash": {"$exists": True, "$type": "string"},
                "simple_id": {"$exists": True, "$type": "string"},
                "SAMPLE_ID": {"$exists": True, "$type": "string"},
            },
        )
        col.create_index(
            [("simple_id_hash", 1), ("simple_id", 1), ("SAMPLE_ID", 1)],
            name="ix_simple_id_hash_simple_id_sample_lookup",
            background=True,
        )
        col.create_index(
            [("SAMPLE_ID", 1)],
            name="sample_id_1",
            background=True,
        )
        col.create_index(
            [("SAMPLE_ID", 1), ("consequence_terms", 1)],
            name="sample_id_1_consequence_terms_1",
            background=True,
        )
        col.create_index(
            [("SAMPLE_ID", 1), ("GT.type", 1), ("GT.AF", -1)],
            name="sample_genotype_role_af",
            background=True,
        )
        col.create_index(
            [("variant_class", 1)],
            name="variant_class_1",
            background=True,
        )
        col.create_index(
            [("fp", 1)],
            name="fp_1",
            background=True,
        )
        col.create_index(
            [("fp", 1), ("simple_id_hash", 1), ("simple_id", 1)],
            name="fp_1_simple_id_hash_1_simple_id_1",
            background=True,
            partialFilterExpression={
                "simple_id_hash": {"$exists": True, "$type": "string"},
                "simple_id": {"$exists": True, "$type": "string"},
            },
        )

    def get_case_variants(self, query: Selection) -> Iterator[dict[str, Any]]:
        """
        Retrieve variants based on a constructed query.

        This method executes a query on the variants collection and returns the matching variants.

        Args:
            query: Immutable clinical selection translated by this storage adapter.

        Returns:
            Matching application records with string identities, consumed lazily.
        """
        cursor = self.get_collection().find(compile_selection(query))
        return (application_record(row) for row in cursor)

    def case_variant_page(
        self,
        query: Selection,
        *,
        select_page: Callable[[Iterable[dict]], tuple[list[dict], dict]],
        af_only: bool,
    ) -> tuple[list[dict], dict]:
        """Rank projected candidates and load full page records at the same MongoDB snapshot.

        The clinical selector owns search, ordering and counts. Standalone servers and
        deployments with different read concerns stream full records in one cursor.
        """
        col = self.get_collection()
        client = col.database.client
        if supports_snapshot_reads(col):
            fields = (
                ("GT.type", "GT.AF", "INFO.selected_CSQ.display_symbol", "INFO.selected_CSQ.SYMBOL")
                if af_only
                else (
                    "GT",
                    "simple_id",
                    "CHROM",
                    "POS",
                    "REF",
                    "ALT",
                    "variant_class",
                    "gnomad_frequency",
                    "FILTER",
                    "INFO.selected_CSQ",
                    "INFO.SVLEN",
                    "INFO.HOTSPOT",
                    "hotspots",
                )
            )
            selector = compile_selection(query)
            fingerprint = hash(BSON.encode(selector))
            with self._read_strategy_lock:
                single_batch = self._single_batch_reads.get(fingerprint)
            try:
                with client.start_session(snapshot=True) as session:
                    if single_batch:
                        with col.find(selector, session=session) as cursor:
                            first = next(cursor, None)
                            if not cursor.cursor_id:
                                rows = chain((first,), cursor) if first is not None else ()
                                return select_page(application_record(row) for row in rows)
                        # The selection grew, or full documents exceeded the batch byte limit.
                        # Rank narrow rows at the same snapshot instead of fetching more full batches.
                        self._remember_single_batch(fingerprint, False)
                    with col.find(selector, dict.fromkeys(fields, 1), session=session) as cursor:
                        selected, meta = select_page(application_record(row) for row in cursor)
                    # The AF/gene projection is used only for unsearched selections.
                    # Fewer than the default 101 documents can close the cursor in its first batch.
                    if single_batch is None and af_only and 0 < meta["total"] < 101:
                        self._remember_single_batch(fingerprint, True)
                    ids = [storage_record(row["_id"]) for row in selected]
                    if not ids:
                        return [], meta
                    with col.find({"_id": {"$in": ids}}, session=session) as cursor:
                        by_id = {row["_id"]: application_record(row) for row in cursor}
                    return [by_id[identity] for identity in ids], meta
            except OperationFailure as exc:
                # Snapshots can be unsupported, temporarily unavailable after election,
                # or too old during a long scan. Discard partial work before the fallback.
                if exc.code not in {20, 72, 115, 246, 286}:
                    raise
        return select_page(self.get_case_variants(query))

    @staticmethod
    def _simple_id_identity_query(simple_id: str) -> dict[str, str]:
        """Build exact identity query using hash prefilter + simple_id verification."""
        normalized = normalize_simple_id(simple_id)
        return {
            "simple_id_hash": build_simple_id_hash_from_simple_id(normalized),
            "simple_id": normalized,
        }

    def get_variant(self, id: str, *, include_comments: bool = True) -> dict[str, Any] | None:
        """
        Retrieve a variant by its unique ID.

        This method fetches a single variant document from the database
        using its unique ObjectId.

        Args:
            id (str): The unique identifier of the variant.
            include_comments: Attach review comments when preparing the full finding.

        Returns:
            Application record with string identities, or None when not found.
        """
        row = self.get_collection().find_one({"_id": require_object_id(id)})
        return application_record(self._hydrate_finding_comments(row) if include_comments else row)

    def update_selected_transcript(
        self,
        *,
        var_id: str,
        selected_csq: dict[str, Any],
        selected_feature: str,
        criteria: str,
    ) -> OperationResult:
        """Replace the UI-selected transcript fields for one variant."""
        operation = operation_from_update(
            self.write(
                self.get_collection(),
                "update_one",
                {"_id": ObjectId(var_id)},
                {
                    "$set": {
                        "INFO.selected_CSQ": dict(selected_csq),
                        "INFO.selected_CSQ_criteria": criteria,
                        "selected_csq_feature": selected_feature,
                    },
                    "$unset": {"INFO.CSQ": ""},
                },
            )
        )
        if operation.matched_count:
            self.invalidate_dashboard_metrics()
        return operation

    def get_variant_in_other_samples(
        self, variant: dict, *, assay_access: list[dict] | None = None
    ) -> list:
        """Return the newest 25 distinct other samples, ordered by collection time_added.

        Scan the variant identity index for sample references. Each bounded sample
        lookup retains the newest 25 from all batches seen so far. Fetch genotype
        and review flags only for those samples, using the earliest finding ID
        when a sample has duplicate records for the same allele.
        """
        if assay_access == []:
            return []
        canonical = ensure_variant_identity_fields(variant)
        identity = {key: canonical[key] for key in ("simple_id_hash", "simple_id")}
        current = str(canonical["SAMPLE_ID"])
        references = self.get_collection().find(identity, {"SAMPLE_ID": 1, "_id": 0})
        projection = dict.fromkeys(
            (
                "name",
                *SAMPLE_CONFIGURATION_FIELDS,
                "time_added",
            ),
            1,
        )
        newest: list[dict] = []
        for batch in batched(references, 1000):
            ids = {
                ObjectId(sid)
                for row in batch
                if ObjectId.is_valid(sid := row.get("SAMPLE_ID")) and str(sid) != current
            }
            if ids:
                ids.update(sample["_id"] for sample in newest)
                newest = list(
                    self.adapter.samples_collection.find(
                        restrict_assay_access({"_id": {"$in": list(ids)}}, assay_access), projection
                    )
                    .sort([("time_added", -1), ("_id", -1)])
                    .limit(25)
                )

        if not newest:
            return []
        links = [key for sample in newest for key in (str(sample["_id"]), sample["_id"])]
        findings = (
            self.get_collection()
            .find(
                {**identity, "SAMPLE_ID": {"$in": links}},
                {"SAMPLE_ID": 1, "GT": 1, "fp": 1, "interesting": 1, "irrelevant": 1},
            )
            .sort("_id", 1)
        )
        by_sample: dict[str, dict] = {}
        for finding in findings:
            by_sample.setdefault(str(finding["SAMPLE_ID"]), finding)

        results = []
        for sample in newest:
            finding = by_sample.get(str(sample["_id"]))
            if finding is None:
                continue
            results.append(
                {
                    "sample_name": sample.get("name", "unknown"),
                    "assay": sample.get("asp_id"),
                    "diagnosis": sample.get("diagnosis_id"),
                    "time_added": sample.get("time_added"),
                    "configuration_sample": sample,
                    "GT": finding.get("GT"),
                    "vaf": self._case_af_value(finding),
                    **{
                        flag: finding.get(flag, False)
                        for flag in ("fp", "interesting", "irrelevant")
                    },
                }
            )
        return results

    def get_variants_by_identity(
        self, *, simple_id: str, sample_id: str | None = None, limit: int | None = None
    ) -> list[dict]:
        """
        Find variants by exact identity using hash prefilter + simple_id verification.
        """
        query: dict[str, Any] = self._simple_id_identity_query(simple_id)
        if sample_id is not None:
            query["SAMPLE_ID"] = sample_id
        cursor = self.get_collection().find(query)
        if limit is not None:
            cursor = cursor.limit(limit)
        return list(cursor)

    def get_variants_by_gene(self, gene: str) -> Any:
        """
        Retrieve variants associated with a specific gene.

        This method queries the database to find all variants that are linked
        to the specified gene.

        Args:
            gene (str): The name of the gene to search for.

        Returns:
            Any: A cursor to the documents that match the query or None if not found.
        """
        return self.get_collection().find({"genes": gene})

    def get_variants_by_gene_plus_variant_list(self, gene: str, variant_list: list) -> Any:
        """
        Retrieve variants for a gene filtered by a list of variant identifiers.

        Matches documents where `genes` contains `gene` and any of the values in
        `variant_list` appear in `HGVSp`, `HGVSc`, or `simple_id`.

        Args:
            gene (str): Gene name to search.
            variant_list (list[str]): List of variant identifiers (HGVSp, HGVSc or simple_id).

        Returns:
            pymongo.cursor.Cursor: Cursor over matching variant documents.
        """
        identity_conditions: list[dict] = []
        for value in variant_list:
            raw = str(value or "").strip()
            if not raw:
                continue
            # simple_id format is CHROM_POS_REF_ALT (ALT may contain underscores).
            if len(raw.split("_", 3)) == 4:
                identity_conditions.append(self._simple_id_identity_query(raw))

        query_or: list[dict] = [
            {"HGVSp": {"$in": variant_list}},
            {"HGVSc": {"$in": variant_list}},
        ]
        query_or.extend(identity_conditions)

        return self.get_collection().find(
            {
                "genes": gene,
                "$or": query_or,
            },
            {
                "_id": 1,
                "CHROM": 1,
                "POS": 1,
                "REF": 1,
                "ALT": 1,
                "SAMPLE_ID": 1,
                "simple_id": 1,
                "HGVSp": 1,
                "HGVSc": 1,
                "genes": 1,
                "fp": 1,
                "interesting": 1,
                "irrelevant": 1,
                "selected_csq_feature": 1,
                "variant_class": 1,
                "gnomad_frequency": 1,
                "gnomad_max": 1,
                "exac_frequency": 1,
                "thousandG_frequency": 1,
                "QUAL": 1,
                "FILTER": 1,
                "GT": 1,
                "INFO.variant_callers": 1,
                "INFO.selected_CSQ": 1,
                "INFO.selected_CSQ_criteria": 1,
            },
        )

    def mark_false_positive_var(self, variant_id: str, fp: bool = True) -> Any:
        """
        Mark the false positive status of a variant.

        This method updates the `fp` (false positive) flag for a specific variant
        in the database.

        Args:
            variant_id (str): The unique identifier of the variant to update.
            fp (bool, optional): The false positive status to set. Defaults to True.

        Returns:
            Any: The result of the update operation.
        """
        operation = operation_from_update(
            self.write(
                self.get_collection(),
                "update_one",
                {"_id": ObjectId(variant_id)},
                {"$set": {"fp": fp}},
            )
        )
        if operation.matched_count:
            self.invalidate_dashboard_metrics()
        return operation

    def unmark_false_positive_var(self, variant_id: str, fp: bool = False) -> Any:
        """
        Unmark the false positive status of a variant.

        This method updates the `fp` (false positive) flag for a specific variant
        in the database to indicate it is no longer marked as a false positive.

        Args:
            variant_id (str): The unique identifier of the variant to update.
            fp (bool, optional): The false positive status to set. Defaults to False.

        Returns:
            Any: The result of the update operation.
        """
        return self.mark_false_positive_var(variant_id, fp)

    def mark_false_positive_var_bulk(self, variant_ids: list[str], fp: bool = True) -> Any:
        """
        Mark multiple variants as false positive.

        Args:
            variant_ids (list[str]): List of variant document IDs.
            fp (bool, optional): The false positive status to set. Defaults to True.

        Returns:
            Any: The result of the bulk update operation.
        """
        operation = self.mark_false_positive_bulk(variant_ids, fp)
        if operation.matched_count:
            self.invalidate_dashboard_metrics()
        return operation

    def unmark_false_positive_var_bulk(self, variant_ids: list[str], fp: bool = False) -> Any:
        """
        Unmark multiple variants as false positive.

        Args:
            variant_ids (list[str]): List of variant document IDs.
            fp (bool, optional): The false positive status to set. Defaults to False.

        Returns:
            Any: The result of the bulk update operation.
        """
        return self.mark_false_positive_var_bulk(variant_ids, fp)

    def mark_interesting_var(self, variant_id: str, interesting: bool = True) -> Any:
        """
        Mark the variant as interesting.

        This method updates the `interesting` flag for a specific variant
        in the database to indicate it is noteworthy.

        Args:
            variant_id (str): The unique identifier of the variant to update.
            interesting (bool, optional): The interesting status to set. Defaults to True.

        Returns:
            Any: The result of the update operation.
        """
        return self.mark_interesting(variant_id, interesting)

    def unmark_interesting_var(self, variant_id: str, interesting: bool = False) -> Any:
        """
        Unmark the variant as not interesting.

        This method updates the `interesting` flag for a specific variant
        in the database to indicate it is no longer considered interesting.

        Args:
            variant_id (str): The unique identifier of the variant to update.
            interesting (bool, optional): The interesting status to set. Defaults to False.

        Returns:
            Any: The result of the update operation.
        """
        return self.mark_interesting(variant_id, interesting)

    def mark_irrelevant_var(self, variant_id: str, irrelevant: bool = True) -> Any:
        """
        Mark the variant as irrelevant.

        This method updates the `irrelevant` flag for a specific variant
        in the database to indicate it is not relevant.

        Args:
            variant_id (str): The unique identifier of the variant to update.
            irrelevant (bool, optional): The irrelevant status to set. Defaults to True.

        Returns:
            Any: The result of the update operation.
        """
        return self.mark_irrelevant(variant_id, irrelevant)

    def unmark_irrelevant_var(self, variant_id: str, irrelevant: bool = False) -> Any:
        """
        Unmark the variant as relevant.

        This method updates the `irrelevant` flag for a specific variant
        in the database to indicate it is now considered relevant.

        Args:
            variant_id (str): The unique identifier of the variant to update.
            irrelevant (bool, optional): The irrelevant status to set. Defaults to False.

        Returns:
            Any: The result of the update operation.
        """
        return self.mark_irrelevant(variant_id, irrelevant)

    def mark_irrelevant_var_bulk(self, variant_ids: list[str], irrelevant: bool = True) -> Any:
        """
        Mark multiple variants as irrelevant.

        Args:
            variant_ids (list[str]): List of variant document IDs.
            irrelevant (bool, optional): The status to set. Defaults to True.
        """
        return self.mark_irrelevant_bulk(variant_ids, irrelevant)

    def unmark_irrelevant_var_bulk(self, variant_ids: list[str], irrelevant: bool = False) -> Any:
        """
        Unmark multiple variants as irrelevant.

        Args:
            variant_ids (list[str]): List of variant document IDs.
            irrelevant (bool, optional): The status to set. Defaults to False.
        """
        return self.mark_irrelevant_bulk(variant_ids, irrelevant)

    def set_override_blacklist(self, variant_id: str, override: bool = True) -> Any:
        """Apply or remove the override-blacklist flag on a variant."""
        return self.write(
            self.get_collection(),
            "update_one",
            {"_id": ObjectId(variant_id)},
            {"$set": {"override_blacklist": override}},
        )

    def hide_var_comment(self, id: str, comment_id: str) -> Any:
        """
        Hide a comment associated with a specific variant.

        This method hides a comment for a given variant by its ID and the comment's ID.

        Args:
            id (str): The unique identifier of the variant.
            comment_id (str): The unique identifier of the comment to hide.

        Returns:
            Any: The result of the hide operation.
        """
        self._set_finding_comment_hidden(id, comment_id, True)

    def unhide_variant_comment(self, id: str, comment_id: str) -> Any:
        """
        Unhide a comment associated with a specific variant.

        This method unhides a comment for a given variant by its ID and the comment's ID.

        Args:
            id (str): The unique identifier of the variant.
            comment_id (str): The unique identifier of the comment to unhide.

        Returns:
            Any: The result of the unhide operation.
        """
        self._set_finding_comment_hidden(id, comment_id, False)

    def add_var_comment(self, id: str, comment: dict) -> Any:
        """
        Add a comment to a specific variant.

        This method updates the database to include a new comment for a given variant.

        Args:
            id (str): The unique identifier of the variant.
            comment (dict): A dictionary containing the comment details.

        Returns:
            Any: The result of the update operation.
        """
        self._add_finding_comment(id, comment)

    def hidden_var_comments(self, id: str) -> bool:
        """
        Check if there are hidden comments for a specific variant.

        This method determines whether a variant has any hidden comments.

        Args:
            id (str): The unique identifier of the variant.

        Returns:
            bool: True if there are hidden comments, False otherwise.
        """
        return self._has_hidden_finding_comments(id)

    def get_total_variant_counts(self) -> int:
        """
        Get the total count of variants in the collection.

        This method queries the database to count all the variant documents
        present in the variants collection.

        Returns:
            int: The total number of variants in the collection.
        """
        return self.get_collection().count_documents({})

    def get_unique_total_variant_counts(self) -> int:
        """
        Get the count of all unique variants in the collection.

        This method uses MongoDB aggregation to group variants by their unique
        chromosome (CHROM), position (POS), reference allele (REF), and alternate allele (ALT).
        It then counts the total number of unique groups.

        Returns:
            int: The total count of unique variants in the collection.
        """
        result = list(
            self.get_collection().aggregate(
                [
                    {
                        "$match": {
                            "simple_id_hash": {"$exists": True, "$type": "string"},
                            "simple_id": {"$exists": True, "$type": "string"},
                        }
                    },
                    {"$group": {"_id": {"hash": "$simple_id_hash", "simple_id": "$simple_id"}}},
                    {"$count": "count"},
                ],
                allowDiskUse=True,
            )
        )
        if not result:
            return 0
        return int(result[0].get("count", 0) or 0)

    def get_total_snp_counts(self) -> int:
        """
        Get the total count of SNP (Single Nucleotide Polymorphism) variants.

        This method retrieves all variant documents where the `variant_class` is "SNV"
        (Single Nucleotide Variant), which typically represents SNPs, and returns their count.

        Returns:
            int: The total number of SNP variants in the collection.
        """
        return self.get_collection().count_documents({"variant_class": "SNV"})

    def get_fp_counts(self):
        """
        Get the total count of false positive variants.

        This method retrieves all variant documents marked as false positive
        in the collection and returns their count.

        Returns:
            int: The total number of false positive variants in the collection.
        """
        return self.get_collection().count_documents({"fp": True})

    def get_dashboard_variant_counts(
        self, *, assay_access: list[dict] | None = None
    ) -> dict[str, Any]:
        """
        Return variant summary counters for dashboard.

        Output keys:
          - total_variants
          - snv / small_variants
          - total_snps
          - fps
          - by_variant_class
        """
        col = self.get_collection()
        by_class_pipeline = [
            {
                "$group": {
                    "_id": {"$ifNull": ["$variant_class", "Unknown"]},
                    "count": {"$sum": 1},
                    "fp_count": {"$sum": {"$cond": [{"$eq": ["$fp", True]}, 1, 0]}},
                }
            },
        ]
        by_variant_class: dict[str, int] = {}
        fps = 0
        for row in scoped_finding_rows(self.adapter, col, assay_access, by_class_pipeline):
            key = str(row["_id"] or "Unknown")
            by_variant_class[key] = by_variant_class.get(key, 0) + row["count"]
            fps += row["fp_count"]
        snp_like_count = sum(
            count for key, count in by_variant_class.items() if str(key).upper() in {"SNV", "SNP"}
        )
        total_variants = sum(by_variant_class.values())
        return {
            "total_variants": total_variants,
            "snv": total_variants,
            "small_variants": total_variants,
            "total_snps": int(snp_like_count or 0),
            "fps": fps,
            "by_variant_class": by_variant_class,
        }

    def get_unique_snp_count(self) -> int:
        """
        Get the count of unique SNP (Single Nucleotide Polymorphism) variants.

        This method retrieves all unique variant `simple_id`s where the `variant_class` is "SNV"
        (Single Nucleotide Variant), which typically represents SNPs, and returns their count.

        Returns:
            int: The number of unique SNP variants in the collection.
        """
        result = list(
            self.get_collection().aggregate(
                [
                    {
                        "$match": {
                            "variant_class": "SNV",
                            "simple_id_hash": {"$exists": True, "$type": "string"},
                            "simple_id": {"$exists": True, "$type": "string"},
                        }
                    },
                    {"$group": {"_id": {"hash": "$simple_id_hash", "simple_id": "$simple_id"}}},
                    {"$count": "count"},
                ],
                allowDiskUse=True,
            )
        )
        if not result:
            return 0
        return int(result[0].get("count", 0) or 0)

    def get_unique_fp_count(self) -> int:
        """
        Get the count of unique false positive variants.

        Returns:
            int: The number of unique variants marked as false positive in the collection.
        """
        result = list(
            self.get_collection().aggregate(
                [
                    {
                        "$match": {
                            "fp": True,
                            "simple_id_hash": {"$exists": True, "$type": "string"},
                            "simple_id": {"$exists": True, "$type": "string"},
                        }
                    },
                    {"$group": {"_id": {"hash": "$simple_id_hash", "simple_id": "$simple_id"}}},
                    {"$count": "count"},
                ],
                allowDiskUse=True,
            )
        )
        if not result:
            return 0
        return int(result[0].get("count", 0) or 0)

    def delete_sample_variants(self, sample_oid: str) -> OperationResult:
        """
        Delete all variants from the variants collection for a given sample OID.

        This method removes all variant documents associated with a specific sample
        from the database.

        Args:
            sample_oid (str): The unique identifier (ObjectId) of the sample whose variants are to be deleted.

        Returns:
            Structured write result for the delete.
        """
        result = self.delete_many_atomic({"SAMPLE_ID": sample_oid})
        operation = operation_from_delete(result)
        if operation.deleted_count:
            self.invalidate_dashboard_metrics()
        return operation

    def get_variant_stats(self, sample_id: str, genes: list | None = None) -> dict:
        """
        Retrieve variant statistics for a specific sample.

        This method aggregates various statistics about the variants associated
        with a given sample, including total counts, counts of false positives,
        interesting variants, irrelevant variants, and counts by variant class.

        Args:
            sample_id (str): The unique identifier of the sample to retrieve statistics for.
            genes (list | None, optional): A list of gene names to filter the variants by.
                If provided, only variants associated with these genes will be considered.
                Defaults to None.
        Returns:
            dict: A dictionary containing various statistics about the variants for the specified sample.
        """

        query = {"SAMPLE_ID": sample_id}
        if genes:
            query["genes"] = {"$in": genes}

        pipeline = [
            {"$match": query},
            {
                "$group": {
                    "_id": "$variant_class",
                    "count": {"$sum": 1},
                    "fp_count": {"$sum": {"$cond": [{"$eq": ["$fp", True]}, 1, 0]}},
                    "interesting_count": {
                        "$sum": {"$cond": [{"$eq": ["$interesting", True]}, 1, 0]}
                    },
                    "irrelevant_count": {"$sum": {"$cond": [{"$eq": ["$irrelevant", True]}, 1, 0]}},
                }
            },
        ]

        results = list(self.get_collection().aggregate(pipeline))

        stats = {
            "variants": 0,
            "false_positives": 0,
            "interesting": 0,
            "irrelevant": 0,
            "by_variant_class": {},
        }

        for result in results:
            variant_class = result["_id"] or "Unknown"
            count = result["count"]
            fp_count = result["fp_count"]
            interesting_count = result["interesting_count"]
            irrelevant_count = result["irrelevant_count"]

            stats["variants"] += count
            stats["false_positives"] += fp_count
            stats["interesting"] += interesting_count
            stats["irrelevant"] += irrelevant_count

            stats["by_variant_class"][variant_class] = count

        return stats
