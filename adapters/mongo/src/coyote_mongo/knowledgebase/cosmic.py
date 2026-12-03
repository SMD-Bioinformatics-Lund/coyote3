# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""Bounded read access to the licensed COSMIC knowledgebase collections."""

from __future__ import annotations

import re
import time
from collections import Counter
from typing import Any

from coyote.config.constants import GENOME_BUILD_TO_ASSEMBLY

from coyote_mongo.repositories.base import BaseRepository

_LOCUS_PATTERN = re.compile(r"(?:chr)?([0-9XYM]+)[:_]([0-9]+)", re.IGNORECASE)
_RESULT_LIMIT = 50
_AVAILABILITY_TTL_SECONDS = 30.0
_PRODUCT_COLLECTION_ATTRS = {
    "coding_variants": "cosmic_collection",
    "noncoding_variants": "cosmic_noncoding_collection",
    "actionability": "cosmic_actionability_collection",
    "breakpoints": "cosmic_breakpoints_collection",
    "cancer_gene_census": "cosmic_cgc_collection",
    "census_gene_mutations": "cosmic_mutant_census_collection",
    "cgc_hallmarks": "cosmic_cgc_hallmarks_collection",
    "copy_number": "cosmic_cna_collection",
    "classifications": "cosmic_classification_collection",
    "fusions": "cosmic_fusion_collection",
    "mutation_census": "cosmic_mutation_census_collection",
    "resistance_mutations": "cosmic_resistance_collection",
    "structural_variants": "cosmic_structural_collection",
    "targeted_variants": "cosmic_targeted_collection",
}


def _chromosome_values(value: Any) -> list[str]:
    """Build chromosome spellings with and without a lowercase chr prefix.

    Args:
        value: Chromosome label; leading ``chr`` or ``CHR`` is removed once.

    Returns:
        Deduplicated nonempty spellings. A falsey input produces only ``chr``.
    """
    chromosome = str(value or "").removeprefix("chr").removeprefix("CHR")
    return list(dict.fromkeys(filter(None, (chromosome, f"chr{chromosome}"))))


def _gene_symbols(values: Any) -> list[str]:
    """Extract up to 50 unique uppercase symbols from a list.

    Args:
        values: List of symbols or dictionaries using gene, then name, for the symbol.

    Returns:
        Symbols in first-seen order, skipping falsey entries; non-list input returns
        an empty list. Whitespace is not stripped.
    """
    if not isinstance(values, list):
        return []
    symbols = []
    for value in values:
        symbol = (value.get("gene") or value.get("name")) if isinstance(value, dict) else value
        if symbol:
            symbols.append(str(symbol).upper())
    return list(dict.fromkeys(symbols))[:50]


def _truthy(value: Any) -> bool:
    """Interpret COSMIC boolean flags from numeric or textual values.

    Args:
        value: Boolean, number, or text to interpret.

    Returns:
        The boolean itself, whether a number is nonzero, or whether stripped,
        lowercase text is one of 1, true, yes, or y.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return value != 0
    return str(value or "").strip().lower() in {"1", "true", "yes", "y"}


def _category_values(value: Any) -> list[str]:
    """Split COSMIC category values on semicolons and pipes.

    Args:
        value: Scalar category text or a list, tuple, or set of values to split.

    Returns:
        Stripped nonempty category fragments without deduplication; falsey items
        contribute no fragments.
    """
    values = value if isinstance(value, list | tuple | set) else [value]
    categories: list[str] = []
    for item in values:
        categories.extend(part.strip() for part in re.split(r"[;|]", str(item or "")))
    return [category for category in categories if category]


def _distribution(counter: Counter[str], *, limit: int | None = None) -> list[dict[str, Any]]:
    """Format category counts with optional overflow aggregation.

    Args:
        counter: Category names and their counts.
        limit: Number of leading categories to retain before an Other bucket;
            ``None`` retains every category.

    Returns:
        Name/value rows sorted by descending count and case-insensitive name,
        with overflow summed into Other and nonpositive rows omitted.
    """
    rows = sorted(counter.items(), key=lambda item: (-item[1], item[0].lower()))
    if limit is not None and len(rows) > limit:
        visible = rows[:limit]
        visible.append(("Other", sum(value for _, value in rows[limit:])))
        rows = visible
    return [{"name": name, "value": value} for name, value in rows if value > 0]


def _role_label(value: Any) -> str:
    """Expand recognized cancer-role abbreviations for display.

    Args:
        value: Role text, stripped before case-insensitive matching.

    Returns:
        Display label for tsg or oncogene, other stripped text unchanged, or
        ``Not specified`` for blank or falsey input.
    """
    role = str(value or "").strip()
    if not role:
        return "Not specified"
    labels = {"tsg": "Tumour suppressor", "oncogene": "Oncogene"}
    return labels.get(role.lower(), role)


class CosmicRepository(BaseRepository):
    """Query COSMIC by indexed finding identity without exposing source sample data."""

    def __init__(self, adapter: Any) -> None:
        """Bind genome-screen evidence and initialize product availability caching.

        Args:
            adapter: Mongo adapter exposing ``cosmic_collection`` and optional COSMIC
                product collections and installed-release metadata.
        """
        super().__init__(adapter)
        self.set_collection(self.adapter.cosmic_collection)
        self._availability_cache: dict[str, tuple[float, bool]] = {}
        self._collection_names_cache: tuple[float, set[str]] | None = None

    def ensure_indexes(self) -> None:
        """Maintain finding lookup indexes only for installed COSMIC products."""
        collection = self.get_collection()
        database = self.adapter.knowledgebase_db
        installed = set(database.list_collection_names())
        if collection.name in installed:
            collection.create_index(
                [("chr", 1), ("start", 1), ("ref", 1), ("alt", 1)],
                name="genomic_variant",
                background=True,
            )
        copy_number = self.adapter.cosmic_cna_collection
        if copy_number.name in installed:
            interval = [("chromosome", 1), ("genome_start", 1), ("genome_stop", 1)]
            copy_number.create_index(interval, name="genomic_interval")
            copy_number.create_index([("gene_symbol", 1), *interval], name="gene_genomic_interval")

    @staticmethod
    def _rows(cursor: Any) -> list[dict[str, Any]]:
        """Materialize query rows without their MongoDB document IDs.

        Args:
            cursor: Iterable of result dictionaries.

        Returns:
            Row copies retaining every field except ``_id``.
        """
        return [{key: value for key, value in row.items() if key != "_id"} for row in cursor]

    def _availability(self, products: list[str]) -> dict[str, bool]:
        """Check active release metadata and nonempty collections for known products.

        Args:
            products: Product keys from the repository's collection-attribute mapping.

        Returns:
            Availability by product; all are false when release metadata is unavailable.

        Raises:
            KeyError: If an uncached product has no collection-attribute mapping.

        Notes:
            Results are cached per repository for 30 seconds using monotonic time.
        """
        versions = getattr(self.adapter, "knowledgebase_versions_collection", None)
        if versions is None:
            return {product: False for product in products}
        now = time.monotonic()
        expired = [
            product
            for product in products
            if product not in self._availability_cache
            or now - self._availability_cache[product][0] >= _AVAILABILITY_TTL_SECONDS
        ]
        if not expired:
            return {product: self._availability_cache[product][1] for product in products}
        sources = [f"cosmic_{product}" for product in expired]
        active = {
            str(row["source"])
            for row in versions.find(
                {"source": {"$in": sources}, "status": "active"}, {"_id": 0, "source": 1}
            )
            if row.get("source")
        }
        for product in expired:
            collection_attr = _PRODUCT_COLLECTION_ATTRS[product]
            collection = getattr(self.adapter, collection_attr, None)
            available = (
                f"cosmic_{product}" in active
                and collection is not None
                and collection.estimated_document_count() > 0
            )
            self._availability_cache[product] = (now, available)
        return {product: self._availability_cache[product][1] for product in products}

    def _gene_census(self, genes: list[str]) -> list[dict[str, Any]]:
        """Read a bounded Cancer Gene Census projection for exact gene symbols.

        Args:
            genes: Symbols matched against gene_symbol without further normalization.

        Returns:
            At most 25 gene context records without IDs, or an empty list for no
            symbols or an unconfigured collection; no explicit sort is applied.
        """
        collection = getattr(self.adapter, "cosmic_cgc_collection", None)
        if collection is None or not genes:
            return []
        projection = {
            "_id": 0,
            "gene_symbol": 1,
            "cosmic_gene_id": 1,
            "name": 1,
            "somatic": 1,
            "germline": 1,
            "tumour_types_somatic": 1,
            "tumour_types_germline": 1,
            "cancer_syndrome": 1,
            "molecular_genetics": 1,
            "role_in_cancer": 1,
            "mutation_types": 1,
            "translocation_partner": 1,
            "tier": 1,
        }
        return self._rows(collection.find({"gene_symbol": {"$in": genes}}, projection).limit(25))

    def get_cancer_gene_census_records(self, genes: list[str]) -> dict[str, dict[str, Any]]:
        """Return Cancer Gene Census marker records keyed by requested gene symbol."""
        normalized = list(
            dict.fromkeys(str(gene).strip().upper() for gene in genes if str(gene).strip())
        )
        collection = getattr(self.adapter, "cosmic_cgc_collection", None)
        if collection is None or not normalized:
            return {}
        projection = {
            "_id": 0,
            "gene_symbol": 1,
            "cosmic_gene_id": 1,
            "name": 1,
            "somatic": 1,
            "germline": 1,
            "role_in_cancer": 1,
            "mutation_types": 1,
            "tier": 1,
        }
        records = self._rows(collection.find({"gene_symbol": {"$in": normalized}}, projection))
        return {
            str(record["gene_symbol"]).upper(): record
            for record in records
            if record.get("gene_symbol")
        }

    def get_cancer_gene_census_summary(self) -> dict[str, Any]:
        """Summarize the installed Cancer Gene Census without clinical data."""
        database = getattr(self.adapter, "knowledgebase_db", None)
        collection = getattr(self.adapter, "cosmic_cgc_collection", None)
        empty = {
            "available": False,
            "total_genes": 0,
            "tiers": [],
            "origins": [],
            "roles": [],
            "mutation_types": [],
            "molecular_genetics": [],
            "hallmarks": [],
            "hallmark_records": 0,
        }
        collection_names = set(database.list_collection_names()) if database is not None else set()
        if collection is None or collection.name not in collection_names:
            return empty

        projection = {
            "_id": 0,
            "gene_symbol": 1,
            "tier": 1,
            "somatic": 1,
            "germline": 1,
            "role_in_cancer": 1,
            "mutation_types": 1,
            "molecular_genetics": 1,
        }
        records_by_gene = {
            str(row["gene_symbol"]).strip().upper(): row
            for row in collection.find({}, projection)
            if row.get("gene_symbol")
        }
        if not records_by_gene:
            return empty

        tiers: Counter[str] = Counter()
        origins: Counter[str] = Counter()
        roles: Counter[str] = Counter()
        mutation_types: Counter[str] = Counter()
        molecular_genetics: Counter[str] = Counter()
        for row in records_by_gene.values():
            tier = str(row.get("tier") or "").strip()
            tiers[f"Tier {tier}" if tier else "Not specified"] += 1

            somatic = _truthy(row.get("somatic"))
            germline = _truthy(row.get("germline"))
            if somatic and germline:
                origins["Somatic and germline"] += 1
            elif somatic:
                origins["Somatic only"] += 1
            elif germline:
                origins["Germline only"] += 1
            else:
                origins["Not specified"] += 1

            roles[_role_label(row.get("role_in_cancer"))] += 1
            mutation_types.update(_category_values(row.get("mutation_types")))
            molecular_genetics.update(_category_values(row.get("molecular_genetics")))

        hallmarks: Counter[str] = Counter()
        hallmark_records = 0
        hallmark_collection = getattr(self.adapter, "cosmic_cgc_hallmarks_collection", None)
        if hallmark_collection is not None and hallmark_collection.name in collection_names:
            for row in hallmark_collection.find({}, {"_id": 0, "hallmark": 1, "impact": 1}):
                values = _category_values(row.get("hallmark") or row.get("impact"))
                hallmarks.update(values)
                hallmark_records += 1

        return {
            "available": True,
            "total_genes": len(records_by_gene),
            "tiers": _distribution(tiers),
            "origins": _distribution(origins),
            "roles": _distribution(roles, limit=7),
            "mutation_types": _distribution(mutation_types, limit=8),
            "molecular_genetics": _distribution(molecular_genetics, limit=8),
            "hallmarks": _distribution(hallmarks, limit=8),
            "hallmark_records": hallmark_records,
        }

    def _hallmarks(self, genes: list[str]) -> list[dict[str, Any]]:
        """Read bounded hallmark evidence for exact gene symbols.

        Args:
            genes: Symbols matched against gene_symbol without further normalization.

        Returns:
            At most 25 projected hallmark records without IDs, or an empty list for
            no symbols or an unconfigured collection; no explicit sort is applied.
        """
        collection = getattr(self.adapter, "cosmic_cgc_hallmarks_collection", None)
        if collection is None or not genes:
            return []
        projection = {
            "_id": 0,
            "gene_symbol": 1,
            "cosmic_gene_id": 1,
            "hallmark": 1,
            "impact": 1,
            "description": 1,
            "pubmed_pmid": 1,
        }
        return self._rows(collection.find({"gene_symbol": {"$in": genes}}, projection).limit(25))

    def get_gene_evidence(self, gene: str) -> dict[str, Any]:
        """Return bounded Cancer Gene Census context for one approved gene symbol."""
        genes = _gene_symbols([gene])
        return {
            "gene_census": self._gene_census(genes),
            "hallmarks": self._hallmarks(genes),
            "availability": self._availability(["cancer_gene_census", "cgc_hallmarks"]),
        }

    def _actionability(self, genes: list[str]) -> list[dict[str, Any]]:
        """Read bounded gene-level actionability context.

        Args:
            genes: Exact symbols; one symbol matches directly, while multiple symbols
                require both of the first two to appear in a record's genes field.

        Returns:
            At most 25 projected records without IDs, or an empty list for no genes
            or an unconfigured collection; no explicit sort is applied.
        """
        collection = getattr(self.adapter, "cosmic_actionability_collection", None)
        if collection is None:
            return []
        if not genes:
            return []
        projection = {
            "_id": 0,
            "genes": 1,
            "mutation_remark": 1,
            "mutation_selectivity": 1,
            "disease": 1,
            "actionability_rank": 1,
            "actionability_rank_description": 1,
            "development_status": 1,
            "drug_combination": 1,
            "testing_required": 1,
            "trial_id": 1,
            "trial_status": 1,
            "source_type": 1,
            "source": 1,
            "trial_outcome": 1,
        }
        query = {"genes": {"$all": genes[:2]}} if len(genes) > 1 else {"genes": genes[0]}
        return self._rows(collection.find(query, projection).limit(25))

    def _classifications(self, records: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Resolve bounded phenotype labels referenced by matched COSMIC records."""
        phenotype_ids = list(
            dict.fromkeys(
                str(phenotype_id)
                for record in records
                for phenotype_id in [
                    record.get("cosmic_phenotype_id"),
                    *(record.get("cosmic_phenotype_ids") or []),
                ]
                if phenotype_id
            )
        )[:_RESULT_LIMIT]
        collection = getattr(self.adapter, "cosmic_classification_collection", None)
        if collection is None or not phenotype_ids:
            return []
        return self._rows(
            collection.find(
                {"cosmic_phenotype_id": {"$in": phenotype_ids}},
                {
                    "_id": 0,
                    "cosmic_phenotype_id": 1,
                    "primary_site": 1,
                    "primary_histology": 1,
                    "histology_subtype_1": 1,
                    "histology_subtype_2": 1,
                    "nci_code": 1,
                    "efo": 1,
                },
            ).limit(_RESULT_LIMIT)
        )

    def _resistance(self, mutation_ids: list[str]) -> list[dict[str, Any]]:
        """Read bounded drug-resistance evidence for genomic mutation IDs.

        Args:
            mutation_ids: Exact COSMIC genomic_mutation_id values to match.

        Returns:
            At most 25 projected records without IDs, or an empty list for no IDs
            or an unconfigured collection; no explicit sort is applied.
        """
        collection = getattr(self.adapter, "cosmic_resistance_collection", None)
        if collection is None or not mutation_ids:
            return []
        projection = {
            "_id": 0,
            "genomic_mutation_id": 1,
            "gene_symbol": 1,
            "drug_name": 1,
            "drug_response": 1,
            "mutation_aa": 1,
            "mutation_cds": 1,
            "hgvsp": 1,
            "hgvsc": 1,
            "pubmed_pmid": 1,
        }
        return self._rows(
            collection.find({"genomic_mutation_id": {"$in": mutation_ids}}, projection).limit(25)
        )

    def _product_present(self, product: str) -> bool:
        """Check collection existence, caching names for up to 30 seconds.

        Args:
            product: COSMIC product in the collection-attribute mapping.

        Returns:
            Whether the product collection exists in its configured database.
        """
        collection = getattr(self.adapter, _PRODUCT_COLLECTION_ATTRS[product], None)
        if collection is None:
            return False
        now = time.monotonic()
        if (
            self._collection_names_cache is None
            or now - self._collection_names_cache[0] >= _AVAILABILITY_TTL_SECONDS
        ):
            self._collection_names_cache = (now, set(collection.database.list_collection_names()))
        return collection.name in self._collection_names_cache[1]

    def _assembly_matches(self, product: str, genome_build: int | None) -> bool | None:
        """Return assembly compatibility, or None when the product is not installed."""
        if not self._product_present(product):
            return None
        assembly = GENOME_BUILD_TO_ASSEMBLY.get(genome_build)
        if assembly is None:
            return False
        versions = getattr(self.adapter, "knowledgebase_versions_collection", None)
        if versions is None:
            return False
        release = versions.find_one(
            {"source": f"cosmic_{product}", "status": "active"}, {"assembly": 1}
        )
        return bool(release and str(release.get("assembly") or "").strip().upper() == assembly)

    def get_variant_evidence(
        self, variant: dict[str, Any], *, genome_build: int | None
    ) -> dict[str, Any]:
        """Return exact genomic COSMIC matches and gene-level context for an SNV/indel."""
        info = variant.get("INFO") if isinstance(variant.get("INFO"), dict) else {}
        csq = info.get("selected_CSQ") if isinstance(info.get("selected_CSQ"), dict) else {}
        identifiers = [str(value) for value in variant.get("cosmic_ids") or [] if value]
        clauses: list[dict[str, Any]] = []
        try:
            clauses.append(
                {
                    "chr": {"$in": _chromosome_values(variant.get("CHROM"))},
                    "start": int(variant.get("POS")),
                    "ref": variant.get("REF"),
                    "alt": variant.get("ALT"),
                }
            )
        except (TypeError, ValueError):
            pass
        if identifiers:
            clauses.append({"id": {"$in": identifiers}})
        coordinate_products = [
            "coding_variants",
            "noncoding_variants",
            "targeted_variants",
            "census_gene_mutations",
        ]
        matching = {
            product: self._assembly_matches(product, genome_build)
            for product in coordinate_products
        }

        def product_clauses(product):
            """Keep coordinate clauses only for a product with a matching assembly.

            Args:
                product: Coordinate product key in the enclosing assembly-match map.

            Returns:
                All captured clauses for a matching assembly; otherwise only ID clauses.
            """
            if matching[product] is None:
                return []
            return (
                clauses if matching[product] else [clause for clause in clauses if "id" in clause]
            )

        genome_clauses = product_clauses("coding_variants")
        noncoding_clauses = product_clauses("noncoding_variants")
        targeted_clauses = product_clauses("targeted_variants")
        variant_projection = {
            "_id": 0,
            "id": 1,
            "legacy_id": 1,
            "gene": 1,
            "transcript": 1,
            "hgvsc": 1,
            "hgvsp": 1,
            "hgvsg": 1,
            "so_term": 1,
            "tier": 1,
            "cnt": 1,
        }
        genome = (
            self._rows(
                self.get_collection()
                .find({"$or": genome_clauses}, variant_projection)
                .limit(_RESULT_LIMIT)
            )
            if genome_clauses
            else []
        )
        noncoding_collection = getattr(self.adapter, "cosmic_noncoding_collection", None)
        noncoding = (
            self._rows(
                noncoding_collection.find({"$or": noncoding_clauses}, variant_projection).limit(
                    _RESULT_LIMIT
                )
            )
            if noncoding_collection is not None and noncoding_clauses
            else []
        )
        targeted_collection = getattr(self.adapter, "cosmic_targeted_collection", None)
        targeted = (
            self._rows(
                targeted_collection.find({"$or": targeted_clauses}, variant_projection).limit(
                    _RESULT_LIMIT
                )
            )
            if targeted_collection is not None and targeted_clauses
            else []
        )
        mutant_census_collection = getattr(self.adapter, "cosmic_mutant_census_collection", None)
        mutant_census_clauses: list[dict[str, Any]] = []
        try:
            mutant_census_clauses.append(
                {
                    "chromosome": {"$in": _chromosome_values(variant.get("CHROM"))},
                    "genome_start": int(variant.get("POS")),
                    "genomic_wt_allele": variant.get("REF"),
                    "genomic_mut_allele": variant.get("ALT"),
                }
            )
        except (TypeError, ValueError):
            pass
        if identifiers:
            mutant_census_clauses.append({"genomic_mutation_id": {"$in": identifiers}})
        if not matching["census_gene_mutations"]:
            mutant_census_clauses = [
                clause for clause in mutant_census_clauses if "genomic_mutation_id" in clause
            ]
        mutant_census_projection = {
            "_id": 0,
            "genomic_mutation_id": 1,
            "legacy_mutation_id": 1,
            "gene_symbol": 1,
            "transcript_accession": 1,
            "mutation_cds": 1,
            "mutation_aa": 1,
            "mutation_description": 1,
            "hgvsp": 1,
            "hgvsc": 1,
            "hgvsg": 1,
            "mutation_somatic_status": 1,
            "cosmic_phenotype_id": 1,
            "pubmed_pmid": 1,
        }
        mutant_census = (
            self._rows(
                mutant_census_collection.find(
                    {"$or": mutant_census_clauses}, mutant_census_projection
                ).limit(_RESULT_LIMIT)
            )
            if matching["census_gene_mutations"] is not None and mutant_census_clauses
            else []
        )

        chromosome = _chromosome_values(variant.get("CHROM"))
        position = variant.get("POS")
        ref = variant.get("REF")
        alt = variant.get("ALT")
        cmc_clauses: list[dict[str, Any]] = []
        try:
            cmc_clauses.append(
                {
                    f"chr_grch{genome_build}": {"$in": chromosome},
                    f"start_grch{genome_build}": int(position),
                    "ref": ref,
                    "alt": alt,
                }
            )
        except (TypeError, ValueError):
            pass
        if genome_build not in (37, 38):
            cmc_clauses = []
        if identifiers:
            cmc_clauses.append({"genomic_mutation_id": {"$in": identifiers}})
        cmc_collection = getattr(self.adapter, "cosmic_mutation_census_collection", None)
        cmc_present = self._product_present("mutation_census")
        if not cmc_present:
            cmc_clauses = []
        cmc_projection = {
            "_id": 0,
            "genomic_mutation_id": 1,
            "legacy_mutation_id": 1,
            "gene_name": 1,
            "accession_number": 1,
            "mutation_cds": 1,
            "mutation_aa": 1,
            "mutation_description_aa": 1,
            "cosmic_sample_tested": 1,
            "cosmic_sample_mutated": 1,
            "disease": 1,
            "wgs_disease": 1,
            "clinvar_clnsig": 1,
            "mutation_significance_tier": 1,
        }
        census = (
            self._rows(
                cmc_collection.find({"$or": cmc_clauses}, cmc_projection).limit(_RESULT_LIMIT)
            )
            if cmc_collection is not None and cmc_clauses
            else []
        )
        for row in genome:
            row["source_product"] = "Genome screens"
        for row in noncoding:
            row["source_product"] = "Non-coding variants"
        for row in targeted:
            row["source_product"] = "Targeted screens"
        for row in mutant_census:
            row["source_product"] = "Census gene mutations"
            row["id"] = row.get("genomic_mutation_id")
            row["gene"] = row.get("gene_symbol")
        for row in census:
            row["source_product"] = "Mutation Census"
            row["id"] = row.get("genomic_mutation_id")
            row["gene"] = row.get("gene_name")
            row["hgvsp"] = row.get("mutation_aa")
            row["hgvsc"] = row.get("mutation_cds")
        matched_ids = list(
            dict.fromkeys(
                identifiers
                + [
                    str(row["id"])
                    for row in genome + noncoding + targeted + mutant_census + census
                    if row.get("id")
                ]
            )
        )
        genes = _gene_symbols([csq.get("SYMBOL")])
        return {
            "kind": "small_variant",
            "coordinate_matching": {
                **{product: value for product, value in matching.items() if value is not None},
                **({"mutation_census": genome_build in (37, 38)} if cmc_present else {}),
            },
            "match_count": (
                len(genome) + len(noncoding) + len(targeted) + len(mutant_census) + len(census)
            ),
            "cosmic_ids": matched_ids,
            "records": census + targeted + mutant_census + genome + noncoding,
            "classifications": self._classifications(mutant_census),
            "gene_census": self._gene_census(genes),
            "hallmarks": self._hallmarks(genes),
            "resistance": self._resistance(matched_ids),
            "actionability": self._actionability(genes),
            "availability": self._availability(
                [
                    "mutation_census",
                    "targeted_variants",
                    "census_gene_mutations",
                    "classifications",
                    "cancer_gene_census",
                    "cgc_hallmarks",
                    "resistance_mutations",
                    "actionability",
                ]
            ),
        }

    def get_cnv_evidence(self, cnv: dict[str, Any], *, genome_build: int | None) -> dict[str, Any]:
        """Return bounded COSMIC CNA summaries overlapping the reported interval."""
        genes = _gene_symbols(cnv.get("genes"))
        collection = getattr(self.adapter, "cosmic_cna_collection", None)
        records: list[dict[str, Any]] = []
        chromosome = cnv.get("chr") or cnv.get("CHROM")
        start = cnv.get("start") or cnv.get("POS")
        end = cnv.get("end") or (cnv.get("INFO") or {}).get("END")
        try:
            interval_query: dict[str, Any] | None = {
                "chromosome": {"$in": _chromosome_values(chromosome)},
                "genome_start": {"$lte": int(end)},
                "genome_stop": {"$gte": int(start)},
            }
        except (TypeError, ValueError):
            interval_query = None
        if interval_query is not None and genes:
            interval_query["gene_symbol"] = {"$in": genes}
        assembly_matches = self._assembly_matches("copy_number", genome_build)
        if collection is not None and interval_query is not None and assembly_matches:
            pipeline = [
                {"$match": interval_query},
                {
                    "$group": {
                        "_id": {"gene": "$gene_symbol", "type": "$mut_type"},
                        "observations": {"$sum": 1},
                        "cosmic_ids": {"$addToSet": "$cosmic_cnv_id"},
                        "cosmic_phenotype_ids": {"$addToSet": "$cosmic_phenotype_id"},
                    }
                },
                {"$sort": {"observations": -1}},
                {"$limit": _RESULT_LIMIT},
            ]
            records = [
                {
                    "gene": row.get("_id", {}).get("gene"),
                    "type": row.get("_id", {}).get("type"),
                    "observations": row.get("observations", 0),
                    "cosmic_ids": [value for value in row.get("cosmic_ids", []) if value][:10],
                    "cosmic_phenotype_ids": [
                        value for value in row.get("cosmic_phenotype_ids", []) if value
                    ][:_RESULT_LIMIT],
                }
                for row in collection.aggregate(pipeline, allowDiskUse=False)
            ]
        return {
            "kind": "copy_number",
            "coordinate_matching": {"copy_number": assembly_matches}
            if assembly_matches is not None
            else {},
            "match_count": sum(int(row["observations"]) for row in records),
            "records": records,
            "classifications": self._classifications(records),
            "gene_census": self._gene_census(genes),
            "hallmarks": self._hallmarks(genes),
            "actionability": self._actionability(genes),
            "availability": self._availability(
                ["copy_number", "classifications", "cancer_gene_census", "cgc_hallmarks"]
            ),
        }

    def get_fusion_evidence(self, fusion: dict[str, Any]) -> dict[str, Any]:
        """Return exact COSMIC fusion-partner matches."""
        calls = fusion.get("fusion") if isinstance(fusion.get("fusion"), list) else []
        call = calls[0] if calls else {}
        genes = _gene_symbols(
            [call.get("gene1"), call.get("gene2"), fusion.get("gene1"), fusion.get("gene2")]
        )
        collection = getattr(self.adapter, "cosmic_fusion_collection", None)
        records = []
        if collection is not None and len(genes) >= 2:
            query = {
                "$or": [
                    {"five_prime_gene_symbol": genes[0], "three_prime_gene_symbol": genes[1]},
                    {"five_prime_gene_symbol": genes[1], "three_prime_gene_symbol": genes[0]},
                ]
            }
            projection = {
                "_id": 0,
                "cosmic_fusion_id": 1,
                "five_prime_gene_symbol": 1,
                "three_prime_gene_symbol": 1,
                "mutation_type": 1,
                "primary_histology": 1,
                "pubmed_pmid": 1,
                "cosmic_phenotype_id": 1,
            }
            records = self._rows(collection.find(query, projection).limit(_RESULT_LIMIT))
        ids = list(
            dict.fromkeys(
                str(row["cosmic_fusion_id"]) for row in records if row.get("cosmic_fusion_id")
            )
        )
        return {
            "kind": "fusion",
            "match_count": len(records),
            "cosmic_ids": ids,
            "records": records,
            "classifications": self._classifications(records),
            "gene_census": self._gene_census(genes),
            "hallmarks": self._hallmarks(genes),
            "actionability": self._actionability(genes),
            "availability": self._availability(
                [
                    "fusions",
                    "classifications",
                    "cancer_gene_census",
                    "cgc_hallmarks",
                    "actionability",
                ]
            ),
        }

    def get_translocation_evidence(
        self, translocation: dict[str, Any], *, genome_build: int | None
    ) -> dict[str, Any]:
        """Return COSMIC breakpoint records overlapping the reported breakends."""
        loci: list[tuple[str, int]] = []
        for value in (
            translocation.get("positions"),
            translocation.get("breakpoints"),
            translocation.get("POS"),
        ):
            for match in _LOCUS_PATTERN.finditer(str(value or "")):
                loci.append((match.group(1), int(match.group(2))))
        collection = getattr(self.adapter, "cosmic_breakpoints_collection", None)
        records = []
        assembly_matches = self._assembly_matches("breakpoints", genome_build)
        if collection is not None and loci and assembly_matches:
            clauses = []
            for chromosome, position in loci[:2]:
                chromosomes = _chromosome_values(chromosome)
                clauses.extend(
                    [
                        {
                            "chrom_from": {"$in": chromosomes},
                            "location_from_min": {"$lte": position},
                            "location_from_max": {"$gte": position},
                        },
                        {
                            "chrom_to": {"$in": chromosomes},
                            "location_to_min": {"$lte": position},
                            "location_to_max": {"$gte": position},
                        },
                    ]
                )
            projection = {
                "_id": 0,
                "cosmic_structural_id": 1,
                "mutation_type": 1,
                "chrom_from": 1,
                "location_from_min": 1,
                "chrom_to": 1,
                "location_to_min": 1,
                "pubmed_pmid": 1,
                "cosmic_phenotype_id": 1,
            }
            records = self._rows(collection.find({"$or": clauses}, projection).limit(_RESULT_LIMIT))
        structural_ids = [
            str(row["cosmic_structural_id"]) for row in records if row.get("cosmic_structural_id")
        ]
        structural_collection = getattr(self.adapter, "cosmic_structural_collection", None)
        structural = []
        if structural_collection is not None and structural_ids:
            structural = self._rows(
                structural_collection.find(
                    {"cosmic_structural_id": {"$in": structural_ids}},
                    {
                        "_id": 0,
                        "cosmic_structural_id": 1,
                        "mutation_type": 1,
                        "description": 1,
                        "chromosome_from": 1,
                        "chromosome_to": 1,
                        "location_from_min": 1,
                        "location_to_min": 1,
                        "pubmed_pmid": 1,
                        "cosmic_phenotype_id": 1,
                    },
                ).limit(_RESULT_LIMIT)
            )
        genes = _gene_symbols(translocation.get("genes") or [])
        return {
            "kind": "translocation",
            "coordinate_matching": {"breakpoints": assembly_matches}
            if assembly_matches is not None
            else {},
            "match_count": len(records),
            "cosmic_ids": list(
                dict.fromkeys(
                    str(row["cosmic_structural_id"])
                    for row in records
                    if row.get("cosmic_structural_id")
                )
            ),
            "records": records,
            "structural_variants": structural,
            "classifications": self._classifications(records + structural),
            "gene_census": self._gene_census(genes),
            "hallmarks": self._hallmarks(genes),
            "actionability": self._actionability(genes),
            "availability": self._availability(
                [
                    "breakpoints",
                    "structural_variants",
                    "classifications",
                    "cancer_gene_census",
                    "cgc_hallmarks",
                ]
            ),
        }
