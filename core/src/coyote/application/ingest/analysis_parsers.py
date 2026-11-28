# SPDX-FileCopyrightText: 2026 Ram Nanduri
# SPDX-License-Identifier: GPL-3.0-only

"""DNA and RNA analysis-file parsers for sample ingest."""

from __future__ import annotations

import logging
from typing import Any

from pysam import VariantFile

from coyote.config.constants import primary_analysis_file_key
from coyote.domain.common.biomarkers import BIOMARKER_FIELDS
from coyote.domain.common.parsers import cmdvcf
from coyote.domain.dna.cnv_metrics import normalize_copy_number_ratio
from coyote.domain.dna.transcript_payloads import compact_selected_csq
from coyote.domain.dna.variant_identity import ensure_variant_identity_fields

from .json_resources import read_ingest_json
from .parsers import (
    _build_anno_vep_docs,
    _build_transcript_vault_rows,
    _emulate_perl,
    _infer_cnv_type,
    _normalize_callers_field,
    _normalize_fusion_docs,
    _normalize_nprobes_field,
    _parse_transcripts,
    _pick_af_fields,
    _select_csq,
    require_exists,
    runtime_file_path,
)


def _normalize_pgx_document(payload: Any) -> dict[str, Any]:
    """Preserve one sample-scoped PGX payload regardless of its JSON root shape."""
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, list):
        if not all(isinstance(item, dict) for item in payload):
            raise ValueError("PGX JSON arrays must contain objects")
        return {"records": payload}
    raise ValueError("PGX JSON must decode to an object or an array of objects")


def resolve_vcf_roles(
    names: list[str], case_id: str | None, control_id: str | None
) -> tuple[dict[str, str], list[str]]:
    """Match explicit IDs, inferring only an unambiguous remaining column.

    When neither ID matches, one or two columns use positional roles with a
    warning. Ambiguous multi-sample inputs and identical role IDs are rejected.
    """
    case_id, control_id = str(case_id or ""), str(control_id or "")
    if case_id and case_id == control_id:
        raise ValueError("VCF case_id and control_id must differ")
    if not names or len(set(names)) != len(names):
        raise ValueError("VCF must contain unique sample columns")
    roles = {}
    if case_id in names:
        roles[case_id] = "case"
    if control_id in names:
        roles[control_id] = "control"
    if len(roles) == 2 or (len(names) == 1 and roles.get(names[0]) == "case" and not control_id):
        return roles, []
    if len(names) > 2 or (len(names) == 1 and (control_id or roles)):
        raise ValueError("Cannot unambiguously match VCF columns to case_id and control_id")
    warning = f"VCF sample IDs do not fully match case_id={case_id!r}, control_id={control_id!r}; columns={names}. "
    if not roles:
        roles = {name: "case" if index == 0 else "control" for index, name in enumerate(names)}
        warning += "Using first column as case and second column, if present, as control."
    else:
        remaining_role = "control" if "case" in roles.values() else "case"
        roles[next(name for name in names if name not in roles)] = remaining_role
        warning += (
            "Keeping the matched ID and assigning the remaining column to the unmatched role."
        )
    return roles, [warning]


class DnaIngestParser:
    """Parse DNA ingest payloads by reading VCF, CNV, biomarker, and coverage files."""

    def __init__(
        self,
        *,
        hgnc_by_id: dict[str, dict[str, Any]] | None = None,
        hgnc_by_symbol: dict[str, dict[str, Any]] | None = None,
    ) -> None:
        """Initialise the parser with transcript and HGNC reference metadata.

        Args:
            hgnc_by_id: HGNC metadata keyed by ``HGNC:<id>``.
            hgnc_by_symbol: HGNC metadata keyed by approved, previous, and alias symbols.
        """
        self.hgnc_by_id = hgnc_by_id or {}
        self.hgnc_by_symbol = hgnc_by_symbol or {}
        self.translocation_warnings: list[str] = []

    def parse(self, args: dict[str, Any]) -> dict[str, Any]:
        """Dispatch file-based parsing for all DNA data types present in args.

        Reads VCF (SNVs), CNV JSON, biomarkers JSON, translocation VCF, and
        coverage JSON files according to which keys are populated in args.

        Args:
            args: Validated sample payload dict containing file path keys.

        Returns:
            A preload dict with keys ``snvs``, ``cnvs``, ``biomarkers``,
            ``transloc``, and/or ``cov`` as present in the payload.
        """
        preload: dict[str, Any] = {}
        vcf = runtime_file_path(args, primary_analysis_file_key("dna", "SNV"))
        if vcf:
            require_exists("VCF", vcf)
            warnings: list[str] = []
            snvs = self._parse_snvs_only(
                vcf,
                case_id=args.get("case_id"),
                control_id=args.get("control_id"),
                warnings=warnings,
            )
            if warnings:
                preload["_warnings"] = warnings
            preload["snvs"] = snvs
            anno_vep = _build_anno_vep_docs(
                snvs,
                (args.get("database_versions") or {}).get("vep"),
                genome_build=args.get("genome_build"),
            )
            if anno_vep:
                preload["anno_vep"] = anno_vep
            for variant in snvs:
                (variant.get("INFO") or {}).pop("CSQ", None)

        cnv_path = runtime_file_path(args, primary_analysis_file_key("dna", "CNV"))
        if cnv_path:
            require_exists("CNV JSON", cnv_path)
            cnv_doc = read_ingest_json(cnv_path, "CNV")
            preload["cnvs"] = self._parse_cnvs_only(cnv_doc)

        measurements: dict[str, Any] = {}
        path = runtime_file_path(args, primary_analysis_file_key("dna", "HRD"))
        if path:
            require_exists("Biomarkers JSON", path)
            document = read_ingest_json(path, "Biomarkers")
            if not isinstance(document, dict) or not document.get("name"):
                raise ValueError("Biomarkers JSON requires an object with a name")
            fields = tuple(field for fields in BIOMARKER_FIELDS.values() for field in fields)
            selected = {key: document[key] for key in fields if document.get(key) is not None}
            if not selected:
                raise ValueError(f"Biomarkers JSON requires a measurement: {', '.join(fields)}")
            if any(
                isinstance(measurement, dict)
                and {"clinical_assessment", "assessment_history"}.intersection(measurement)
                for measurement in selected.values()
            ):
                raise ValueError(
                    "Biomarker clinical assessments must be assigned through the review workflow, "
                    "not supplied in an ingest file"
                )
            measurements.update(name=document["name"], **selected)
        if measurements:
            preload["biomarkers"] = measurements

        transloc_path = runtime_file_path(args, primary_analysis_file_key("dna", "TRANSLOCATION"))
        if transloc_path:
            require_exists("DNA translocations VCF", transloc_path)
            preload["transloc"] = self._parse_transloc_only(transloc_path)
            if self.translocation_warnings:
                preload.setdefault("_warnings", []).extend(self.translocation_warnings)

        cov_path = runtime_file_path(args, primary_analysis_file_key("dna", "COVERAGE"))
        if cov_path:
            require_exists("Coverage JSON", cov_path)
            preload["cov"] = read_ingest_json(cov_path, "Coverage")

        pgx_path = runtime_file_path(args, primary_analysis_file_key("dna", "PGX"))
        if pgx_path:
            require_exists("PGX data", pgx_path)
            preload["pgx"] = _normalize_pgx_document(read_ingest_json(pgx_path, "PGX"))

        return preload

    @staticmethod
    def _parse_cnvs_only(cnv_doc: Any) -> list[dict[str, Any]]:
        """Normalize every CNV row without silently dropping malformed entries.

        Args:
            cnv_doc: List of call objects or an object mapping pipeline IDs to calls.

        Returns:
            Rows with normalized callers, probe counts and ratios. Explicit event
            types are preserved; symbolic ratio labels precede numeric inference.

        Raises:
            ValueError: The root or any row is not an accepted object/list shape.
        """
        if isinstance(cnv_doc, list):
            if not all(isinstance(row, dict) for row in cnv_doc):
                raise ValueError("CNV JSON rows must be objects")
            rows = [dict(row) for row in cnv_doc if isinstance(row, dict)]
        elif isinstance(cnv_doc, dict):
            rows = []
            for key, value in cnv_doc.items():
                if not isinstance(value, dict):
                    raise ValueError("CNV JSON rows must be objects")
                row = dict(value)
                row.setdefault("_pipeline_key", key)
                rows.append(row)
        else:
            raise ValueError("CNV JSON must decode to an object or list of objects")

        normalized_rows: list[dict[str, Any]] = []
        for row in rows:
            normalized = dict(row)
            normalized["callers"] = _normalize_callers_field(normalized.get("callers"))
            normalized["nprobes"] = _normalize_nprobes_field(normalized.get("nprobes"))
            normalized["ratio"] = normalize_copy_number_ratio(normalized.get("ratio"))
            if normalized.get("type") in {None, ""}:
                symbolic_type = {
                    "AMP": "AMP",
                    "DEL": "DEL",
                    "LOSS": "DEL",
                    "DUP": "DUP",
                    "GAIN": "DUP",
                }.get(str(row.get("ratio") or "").strip().upper())
                normalized["type"] = symbolic_type or _infer_cnv_type(normalized.get("ratio"))
            normalized_rows.append(normalized)
        return normalized_rows

    def _parse_snvs_only(
        self,
        infile: str,
        *,
        case_id: str | None = None,
        control_id: str | None = None,
        warnings: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Parse a VEP-annotated SNV VCF into a list of variant dicts.

        Applies FAIL filter exclusions, CSQ transcript selection, allele
        frequency extraction, and variant identity field enrichment.

        Args:
            infile: Absolute path to the SNV VCF file.
            case_id: Expected tumor sample column, or None to infer its role.
            control_id: Expected control sample column, or None when unavailable.
            warnings: Optional caller-owned list receiving sample-role warnings.

        Returns:
            A list of variant dicts ready for persistence.

        Raises:
            ValueError: If a variant record lacks required GT fields (AF/VAF, DP, VD).

        Notes:
            The VCF reader is closed on success and on parsing failure.
        """
        filtered: list[dict[str, Any]] = []
        with VariantFile(infile) as vcf_object:
            roles, role_warnings = resolve_vcf_roles(
                list(vcf_object.header.samples), case_id, control_id
            )
            for warning in role_warnings:
                logging.getLogger(__name__).warning("%s File: %s", warning, infile)
            if warnings is not None:
                warnings.extend(role_warnings)
            processed = 0
            for processed, var in enumerate(vcf_object.fetch(), start=1):
                if processed % 1000 == 0:
                    logging.getLogger(__name__).info(
                        "SNV parsing: records read=%s, retained so far=%s", processed, len(filtered)
                    )
                var_dict = cmdvcf.parse_variant(var, vcf_object.header)
                var_csq = var_dict["INFO"]["CSQ"]
                if var_csq:
                    all_features = [c.get("Feature") for c in var_csq]
                    all_x_genes = [
                        c.get("SYMBOL") for c in var_csq if c.get("Feature", "").startswith("X")
                    ]
                else:
                    all_features = []
                    all_x_genes = []

                if (
                    all_features
                    and all([f.startswith("X") for f in all_features])
                    and not any(
                        g in ["HNF1A", "MZT2A", "SNX9", "KLHDC4", "LMTK3", "PTPA"]
                        for g in list(set(all_x_genes))
                    )
                ):
                    continue

                if "SVTYPE" in var_dict["INFO"]:
                    var_dict["INFO"]["TYPE"] = var_dict["INFO"]["SVTYPE"]
                var_dict = _emulate_perl(var_dict)
                var_dict.update(_pick_af_fields(var_dict))
                var_dict["variant_class"] = var_csq[0].get("VARIANT_CLASS") if var_csq else None

                (
                    slim_csq,
                    cosmic_list,
                    dbsnp,
                    pubmed_list,
                    transcripts_list,
                    cdna_list,
                    prot_list,
                    genes_list,
                    hotspots,
                    consequence_terms,
                ) = _parse_transcripts(var_csq)
                vault_csq = _build_transcript_vault_rows(
                    var_csq,
                    slim_csq,
                )

                selected_csq, selected_source = _select_csq(
                    slim_csq,
                    hgnc_by_id=self.hgnc_by_id,
                    hgnc_by_symbol=self.hgnc_by_symbol,
                )
                # Build the immutable VEP vault from the complete transcript set.
                # It is removed from the mutable variant document after staging.
                var_dict["INFO"]["CSQ"] = vault_csq
                # ``Annotation`` is an unstructured pipeline INFO passthrough. It
                # is not part of the DNA finding contract; structured VEP evidence
                # is held by the selected CSQ and immutable annotation vault.
                var_dict["INFO"].pop("Annotation", None)
                var_dict["INFO"]["selected_CSQ"] = compact_selected_csq(selected_csq)
                var_dict["INFO"]["selected_CSQ_criteria"] = selected_source
                var_dict["selected_csq_feature"] = selected_csq["Feature"]
                var_dict["HGVSp"] = prot_list
                var_dict["HGVSc"] = cdna_list
                var_dict["genes"] = genes_list
                var_dict["transcripts"] = transcripts_list
                var_dict["cosmic_ids"] = cosmic_list
                var_dict["dbsnp_id"] = dbsnp
                var_dict["pubmed_ids"] = pubmed_list
                var_dict["hotspots"] = [hotspots]
                var_dict["consequence_terms"] = consequence_terms
                var_dict["simple_id"] = (
                    f"{var_dict['CHROM']}_{var_dict['POS']}_{var_dict['REF']}_{var_dict['ALT']}"
                )
                var_dict["INFO"]["variant_callers"] = var_dict["INFO"]["variant_callers"].split("|")
                var_dict["FILTER"] = var_dict["FILTER"].split(";")

                filters = set(var_dict["FILTER"])
                if "FAIL_NVAF" in filters or "FAIL_LONGDEL" in filters:
                    continue
                if any(f.startswith("FAIL_PON_") for f in filters):
                    continue

                del var_dict["FORMAT"]
                var_dict["GT"] = [
                    sample for sample in var_dict["GT"] if sample["_sample_id"] in roles
                ]
                var_dict["GT"].sort(key=lambda sample: roles[sample["_sample_id"]] != "case")
                for index, sample in enumerate(var_dict["GT"]):
                    required = {"DP", "VD", "GT"}
                    if not required.issubset(sample) or not {"AF", "VAF"}.intersection(sample):
                        raise ValueError(
                            "Invalid VCF: expected AF/VAF, DP, VD and GT in GT entries"
                        )
                    var_dict["GT"][index]["type"] = roles[sample["_sample_id"]]
                    var_dict["GT"][index]["AF"] = sample.get("VAF", sample.get("AF"))
                    var_dict["GT"][index].pop("VAF", None)
                    var_dict["GT"][index]["sample"] = var_dict["GT"][index]["_sample_id"]
                    del var_dict["GT"][index]["_sample_id"]

                filtered.append(ensure_variant_identity_fields(var_dict))

            logging.getLogger(__name__).info(
                "SNV parsing complete: records read=%s, retained=%s", processed, len(filtered)
            )
            return filtered

    def _parse_transloc_only(self, infile: str) -> list[dict[str, Any]]:
        """Parse DNA structural findings using embedded SnpEff and internal HGNC data.

        Args:
            infile: Absolute path to the DNA structural VCF.

        Returns:
            Normalized findings for the translocations collection, with all
            annotations embedded and aggregate exclusions recorded as warnings.

        Raises:
            ValueError: Structural identity, annotation or mate evidence is invalid.
        """
        from .translocations import parse_translocations

        self.translocation_warnings = []
        return parse_translocations(
            infile,
            hgnc_by_id=self.hgnc_by_id,
            hgnc_by_symbol=self.hgnc_by_symbol,
            warnings=self.translocation_warnings,
        )


class RnaIngestParser:
    """Parse RNA ingest payloads by reading fusion, expression, classification, and QC files."""

    @staticmethod
    def parse(args: dict[str, Any]) -> dict[str, Any]:
        """Dispatch file-based parsing for all RNA data types present in args.

        Args:
            args: Validated sample payload dict containing RNA file path keys.

        Returns:
            A preload dict with keys ``fusions``, ``rna_expr``, ``rna_class``,
            and/or ``rna_qc`` as present in the payload.
        """
        preload: dict[str, Any] = {}
        fusions = runtime_file_path(args, primary_analysis_file_key("rna", "FUSION"))
        if fusions:
            require_exists("Fusions JSON", fusions)
            preload["fusions"] = _normalize_fusion_docs(read_ingest_json(fusions, "Fusions"))

        expr_path = runtime_file_path(args, primary_analysis_file_key("rna", "EXPRESSION"))
        if expr_path:
            require_exists("Expression JSON", expr_path)
            preload["rna_expr"] = read_ingest_json(expr_path, "RNA expression")
        class_path = runtime_file_path(args, primary_analysis_file_key("rna", "CLASSIFICATION"))
        if class_path:
            require_exists("Classification JSON", class_path)
            preload["rna_class"] = read_ingest_json(class_path, "RNA classification")
        qc_path = runtime_file_path(args, primary_analysis_file_key("rna", "QC"))
        if qc_path:
            require_exists("QC JSON", qc_path)
            preload["rna_qc"] = read_ingest_json(qc_path, "RNA QC")

        return preload
