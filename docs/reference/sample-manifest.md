# Sample YAML manifest

This page describes the pipeline YAML contract used when ingesting a DNA or RNA
sample bundle through the internal ingest APIs and watched-manifest workflow.

For the exact persisted `samples` collection contract, see [Collection Contracts](mongodb-collections.md).
For endpoint usage, see [Ingestion API](../api/sample-ingestion.md).
For the raw VCF and JSON file shapes referenced by the YAML, see [Sample Input Files](ingest-files/README.md#file-contracts).

## Purpose

The sample YAML is the top-level pipeline manifest. It tells Coyote4:

- which sample is being ingested
- which assay/profile the sample belongs to
- whether the bundle is DNA or RNA
- which data files belong to the sample
- which curated database versions should be used for consequence translation and filtering

The ingest boundary first converts supported pipeline field names into the
canonical sample contract. Validation, ASP/ASPC resolution, parsing, and storage
then use only canonical names. The original declared source paths are retained
in `samples.files.<key>.path` for traceability to the pipeline output.

For DNA, the VCF header is the normal source of curated annotation/database
versions. A manifest may include `database_versions` only to explicitly
override or supplement a value that the pipeline did not place in the VCF
header.

## Processing Protocol

1. The watcher finds a manifest in the configured ingest watch directory, or an
   operator submits one through the internal ingest API.
2. The YAML parser normalizes `null`, `"null"`, and other empty placeholders.
3. The pipeline field adapter maps supported external names to canonical sample
   names.
4. ASP and active ASPC are resolved from the canonical clinical scope.
5. The service validates every required resource and every optional resource
   declared by the manifest.
6. DNA or RNA parsers load the declared resources. A parsing or persistence
   failure prevents the sample from becoming ready.
7. The service persists the sample, linked analysis documents, ASPC lineage,
   and the ASPC-owned initial filter profiles.
8. The watcher appends `.done` after success or `.failed` after failure. Failed
   manifests are not retried until an operator corrects and restores them to the
   configured manifest filename.
9. Optional public knowledgebase enrichment is queued after `.done` and runs
   independently from the required clinical ingest transaction.

## Filesystem and Symlink Contract

`COYOTE4_DATA_HOST_ROOT` selects a host directory mounted at `/data` inside the
API, worker and beat containers. The base Compose file does **not** also mount
that directory at its original absolute host path. A manifest path is read by
the ingest process, so it must resolve in that process's filesystem.

For example, a host file `/srv/coyote4-data/incoming/case.vcf` is visible as
`/data/incoming/case.vcf` when the data root is `/srv/coyote4-data`:

```yaml
vcf_files: /data/incoming/case.vcf
```

If the pipeline must preserve `/srv/coyote4-data/incoming/case.vcf` as its declared
path, explicitly add a read-only mount at `/srv/coyote4-data`. See
[Compose storage overrides](../configuration/compose-files.md#private-input-mount-example).
Ingest retains the declared source path; temporary ZIP extraction paths are not
substituted into the stored provenance.

### External symlink targets

A symlink works only when its resolved target is visible and readable inside the
container. Mount external input roots read-only at the target's absolute path.
Do not create empty input directories to conceal a missing pipeline mount.

| Situation | Result | Required action |
| --- | --- | --- |
| Regular host file below the data root | Visible below `/data` | Use its container path, or explicitly configure an identical-path mount. |
| Relative symlink remaining inside the mounted tree | Resolves if its target exists and is readable | Verify the target in the consuming container. |
| Absolute symlink or target outside the mounted tree | May be broken even when readable on the host | Mount its target root at the expected absolute path. |
| Missing or unreadable target | Required evidence fails ingest; optional expected evidence is recorded as missing | Correct access or record the evidence as unavailable; never fabricate a measurement. |

## Sample filter initialization

`samples.filters` is the runtime source of truth once a sample exists.

- If a sample is created without a `filters` document, ingest initializes `samples.filters` from the resolved ASPC defaults.
- If a user resets filters in the UI, the current ASPC defaults are written back into `samples.filters`.
- Otherwise, findings and reporting workflows use the stored `samples.filters` document exactly as saved.
- Empty lists inside `samples.filters` are treated as intentional values, not as a signal to fall back to ASPC defaults.

## General rules

- The YAML must decode to a single object.
- `asp_category` controls which file keys are allowed.
- `DNA` samples must only use DNA file keys.
- `RNA` samples must only use RNA file keys.
- File paths must be readable from the API runtime environment.
- `profile`/`environment` must be one of `production`, `development`, `testing`, or `validation`.
- When a DNA VCF supplies `database_versions.vep`, it must match a
  `vep_metadata.vep_id` document already seeded in Mongo for DNA filtering and
  reporting to work.
- ASP controls which sample file keys are expected through `assay_specific_panels.expected_files`.
- Direct canonical payload ingestion rejects file keys outside the ASP's `expected_files`. YAML bundle upload warns and ignores unexpected file declarations before parsing.
- Required files listed in `assay_specific_panels.required_files` must be present and readable.
- Missing or unreadable optional expected files are skipped and recorded in `missing_expected_files`.
- Readable evidence files must parse and validate even when optional. A sample is marked `ready` only after its clinical transaction commits.
- Pipeline-authored `filters` and `analysis_intents` are not used. Ingest derives
  both from the resolved active ASPC.

## Pipeline Field Mapping

Pipelines may continue to emit their established names. The adapter maps them
once, before ASP/ASPC lookup and before the sample schema is evaluated.

| Pipeline field | Canonical stored field | Applies to | Rule |
| --- | --- | --- | --- |
| `assay` | `asp_id` | DNA, RNA | Required clinical identity. Both names may be supplied only with the same value. |
| `diagnosis` | `diagnosis_id` | DNA, RNA | Optional clinical identity. Omit for the configured `base` diagnosis. |
| `profile` | `environment` | DNA, RNA | Required clinical workflow profile; independent of the application deployment. |
| `sequencing_technology` | `platform` | DNA, RNA | Sequencing platform, such as `illumina`; read technology is derived from platform configuration. |

Pipeline-authored YAML must use the left-hand names consistently. The
right-hand names describe only the canonical internal representation after
ingest normalization. After normalization, no stored sample, ASPC lookup, or
downstream service uses `assay`, `diagnosis`, `profile`, or
`sequencing_technology`.

The sample's clinical environment selects its ASPC and access scope. The
deployment setting `ENV_NAME` does not assign or rename this value. `validation`
is a sample profile; `stage` and `staging` are deployment names and are not accepted
as sample profiles.

## Shared top-level fields

These keys are common to DNA and RNA sample bundles.

| Key | Required | Applies to | Meaning |
| --- | --- | --- | --- |
| `name` | Yes | DNA, RNA | Unique sample name shown in the UI and stored in `samples.name`. |
| `assay` | Yes | DNA, RNA | Pipeline ASP identifier. Ingest normalizes it to internal `asp_id`, which resolves the active physical assay definition and its allowed, expected, and required file keys. |
| `diagnosis` | No | DNA, RNA | Pipeline diagnosis identifier. Ingest normalizes it to `diagnosis_id`; omitting it resolves the configured `base` diagnosis. |
| `profile` | Yes | DNA, RNA | Clinical workflow profile, mapped to internal `environment`. Allowed values are `production`, `development`, `testing`, and `validation`; deployment aliases are not accepted. |
| `case_id` | Yes | DNA, RNA | Case/sample identifier from the upstream pipeline or LIMS. |
| `control_id` | Paired only | DNA, RNA | Control sample identifier. Omit for single-sample ingest. |
| `sample_no` | Yes | DNA, RNA | `1` for single-sample ingest, `2` for paired case/control ingest. |
| `paired` | Yes | DNA, RNA | `true` when `control_id` is present, otherwise `false`. |
| `genome_build` | Recommended | DNA, RNA | Integer reference genome build, normally `38`. |
| `database_versions.vep` | No | DNA only | VEP metadata version. Normally extracted from the DNA VCF `##VEP=` header. RNA fusion inputs do not use VEP and must not declare a VEP version. |
| `asp_family` | Yes | DNA, RNA | Registered technical assay family, such as `panel-dna`, `panel-rna`, `wgs`, or `wts`; must match the selected release. |
| `asp_category` | Yes | DNA, RNA | `dna` or `rna` (case-insensitive input). This controls which file keys are legal. |
| `sex` | No | DNA, RNA | Sample-level biological sex used for cohort summaries when available. Allowed values are `female`, `male`, and `unknown`. For paired case/control analysis, both specimens belong to the same individual, so the value is declared once at the top level and is not repeated as `case_sex` or `control_sex`. Omit the key when the source has no reliable value; ingest does not infer it. |
| `sequencing_technology` | Recommended | DNA, RNA | Pipeline platform label, for example `Illumina`, `Nanopore`, or `PacBio`. Ingest normalizes it to internal `platform`; the ASP platform compatibility check then applies. |
| `read_mode` | Conditional | DNA, RNA | Platform-supported read mode, such as `PE` or `SE`; omit when the selected platform does not use read mode. |
| `pipeline` | Yes | DNA, RNA | Upstream pipeline name. |
| `pipeline_version` | No | DNA, RNA | Upstream pipeline version. Store a known version as a string. Omit the key when the version is unknown; placeholder values such as `not provided` are normalized to an absent value and are not stored in the sample document. |
| `database_versions` | No | DNA, RNA | Optional canonical version override/supplement. For DNA VCF ingest, recognised values are extracted from the VCF header first; supplied manifest values then replace only matching extracted keys. |
| `<file_key>` | Supported | DNA, RNA | Flat pipeline file declaration, for example `vcf_files: /srv/coyote4-data/coyote4/incoming/case.vcf`. Each key must be valid for the selected omics layer and allowed by the ASP. Ingest stores it in canonical sample file metadata. |
| `filters` | Ignored | DNA, RNA | Pipelines must not author clinical filters. Ingest replaces this with the resolved ASPC filter profile. |
| `analysis_intents` | Ignored | DNA, RNA | Pipelines must not author somatic/germline scope. Ingest obtains it from the resolved ASPC. |

Pipeline manifests keep case and control metadata flat. Every metadata key is
prefixed with `case_` or `control_`; Clarity fields retain the established
pipeline spelling `clarity_case_*` and `clarity_control_*`. Ingestion groups
these values into `samples.case` and `samples.control`. The nested database
shape is not an accepted model for authoring a raw pipeline manifest.

| Raw manifest key | Required | Applies to | Stored field | Meaning |
| --- | --- | --- | --- | --- |
| `case_bam` | No | DNA, RNA | `samples.case.bam` | BAM filename within the ASP IGV folder; empty string when omitted. |
| `case_bai` | No | DNA, RNA | `samples.case.bai` | BAM index filename in the same folder; empty string when omitted. |
| `control_bam` | No, paired only | DNA, RNA | `samples.control.bam` | Control BAM filename; empty string when omitted. |
| `control_bai` | No, paired only | DNA, RNA | `samples.control.bai` | Control index filename; empty string when omitted. |
| `clarity_case_id` | Recommended | DNA, RNA | `samples.case.clarity_id` | Clarity/LIMS identifier for the case. |
| `clarity_control_id` | Paired only | DNA, RNA | `samples.control.clarity_id` | Clarity/LIMS identifier for the control. |
| `clarity_case_pool_id` | Recommended | DNA, RNA | `samples.case.clarity_pool_id` | Clarity/LIMS pool identifier for the case. |
| `clarity_control_pool_id` | Paired only | DNA, RNA | `samples.control.clarity_pool_id` | Clarity/LIMS pool identifier for the control. |
| `case_ffpe` | Recommended | DNA, RNA | `samples.case.ffpe` | Whether the case material is FFPE. Omitted or null means unknown. |
| `control_ffpe` | Paired only | DNA, RNA | `samples.control.ffpe` | Whether the control material is FFPE. Omitted or null means unknown. |
| `case_sequencing_run` | Recommended | DNA, RNA | `samples.case.sequencing_run` | Sequencing run identifier for the case. |
| `control_sequencing_run` | Paired only | DNA, RNA | `samples.control.sequencing_run` | Sequencing run identifier for the control. |
| `case_reads` | Recommended | DNA, RNA | `samples.case.reads` | Read count for the case. |
| `control_reads` | Paired only | DNA, RNA | `samples.control.reads` | Read count for the control. |
| `case_purity` | No | DNA | `samples.case.purity` | Optional tumor purity estimate. |
| `control_purity` | No | DNA | `samples.control.purity` | Optional control purity value when supplied by the pipeline. |

### Alignment references for IGV

```yaml
case_bam: synthetic_case.bam
case_bai: synthetic_case.bai
control_bam: synthetic_control.bam
control_bai: ""
```

Ingest stores these strings; it does not parse, copy, or require local access to
the BAM/BAI files. They are not analysis file keys in `expected_files` and are not
remapped to temporary ZIP extraction paths. Supply filenames. If a producer sends
a full path, only its basename is used to construct the IGV resource path; its
directory does not override the configured folder. Omitted, null, and blank references become `""`.
For an unpaired sample, omit control metadata; `samples.control` remains null.
Metadata updates preserve existing references when the keys are omitted. Explicit
null/empty values clear them. Replacing a BAM without supplying a new BAI clears
the previous index reference so it cannot be applied to a different alignment.

Configure the assay in **Admin > Assay Panels**, under **Alignment viewer**.
The existing ASP edit permissions and versioned save workflow apply. The editor
provides separate folder fields, live path validation, and a constructed-path
preview; no JSON editing is required. The corresponding ASP document is:

```json
{
  "igv": {
    "base_folder": "gmshem",
    "bam_subfolder": "bam",
    "design_bed": "BED/design.bed"
  }
}
```

| ASP field | Meaning |
| --- | --- |
| `igv.base_folder` | Required when `igv` is configured; assay folder relative to the workstation root. |
| `igv.bam_subfolder` | BAM/BAI folder relative to `base_folder`; empty uses the base folder itself. |
| `igv.design_bed` | BED file relative to `base_folder`; empty means no design BED, including for WGS assays that do not have one. |

Paths must be relative and cannot contain drive letters, URLs, traversal (`..`),
backslashes, or URL/command delimiters. Set `igv` to null, or clear all editor
fields, to disable ASP path configuration. No assay names or folder names are
inferred automatically. Existing ASP documents without `igv` remain valid.

For each case/control independently, a configured ASP folder and non-empty `bam`
resolve directly, without querying the BAM-service database. Missing filenames
retain the existing catalog path lookup. If the ASP has no IGV settings, catalog
directories remain the fallback, with explicit filenames replacing only their
basename. Without either source of directory information, no BAM link is invented.

The frontend prefixes resolved paths with workstation-visible `IGV_DATA_ROOT`,
not the API's filesystem mount. The example ASP, `case_bam: synthetic_case.bam`,
and `IGV_DATA_ROOT=/R:` produce `/R:gmshem/bam/synthetic_case.bam` and
`/R:gmshem/BED/design.bed`. A POSIX root such as `/mnt/alignments` instead produces
`/mnt/alignments/gmshem/bam/synthetic_case.bam`.

Finding responses expose `bam_id` (sample ID to resolved path list), `bai_id`
(BAM path to resolved index path), and `design_bed_paths`. Changes to ASP settings
take effect when finding data is refreshed, without rebuilding the frontend.
Changing deployment `IGV_URI` or `IGV_DATA_ROOT` requires a frontend rebuild or
Vite dev-server restart. BED configuration belongs only to ASP, not environment variables.

IGV links are separate per alignment, use `merge=true`, and pass `index` only when
an index is supplied. This keeps automatic index discovery for the other alignment.
If a BAI is supplied without a BAM, it is applied only when the fallback resolves
exactly one BAM for that role; multiple fallback matches cannot safely share an
unidentified index. Existing filename lookup remains supported for samples
without explicit BAM filenames.

See [IGV external control](https://igv.org/doc/desktop/UserGuide/advanced/external_control/)
and its [HTTP command implementation](https://github.com/igvteam/igv/blob/main/src/main/java/org/igv/batch/CommandListener.java).

## Pipeline file declaration format

The concrete keys below are the current center profile from
`api/src/coyote_api/config/examples/center/clinical_vocabulary.toml`. A deployment may use different names;
the authoritative configured DNA/RNA keys, family requirements, and
analysis-to-file bindings are documented in
[Center Vocabulary Configuration](../administration/clinical-vocabulary.md).

Pipeline YAML manifests always declare each source file as a flat top-level key.
The external pipeline contract therefore uses `vcf_files`, `cnv`, `cov`, and
the other configured names directly; it does not use a `files:` wrapper. Ingest
normalizes those paths into the stored `samples.files.<key>` structure.

```yaml
vcf_files: /srv/coyote4-data/coyote4/incoming/case_control.vcf
cov: /srv/coyote4-data/coyote4/incoming/case_coverage.json
```

| Field | Required | Meaning |
| --- | --- | --- |
| `<file_key>` | When required by the ASP | A source path readable from API and worker containers. It may be manifest-relative or under the identically mounted `COYOTE4_DATA_HOST_ROOT`. |
| `uploaded_file_checksums` | No | Optional mapping of file key to checksum, persisted with sample file metadata. |

> **Info: Declared optional files**
>
>
> Optional expected files may be omitted or unavailable. Ingest records their keys
> in `missing_expected_files` and proceeds when required files pass. A readable
> optional file is parsed and validated; malformed content still fails the bundle.
>

> **Important: Analysis availability and required files**
>
>
> The active ASPC is resolved from normalized `asp_id`, `diagnosis_id`, and
> `environment`. An enabled analysis needs matching evidence for review, but
> enabling it does not make its file mandatory during ingestion. The ASP alone
> defines `expected_files` and `required_files`. For example, `cnv`, `cnvprofile`,
> and `cov` support CNV, CNV-profile, and coverage views respectively. A ready
> sample can lack one of these optional resources.
>

## DNA sample YAML

DNA bundles may include these file keys:

- `vcf_files`
- `cnv`
- `cnvprofile`
- `cov`
- `biomarkers`
- `transloc`
- `pgx`

`lowcov` is not a DNA analysis file key. A low-coverage BED file cannot satisfy
the `COVERAGE` analysis, which requires the configured `cov` coverage resource.
Keep low-coverage BED handling in a separately approved analysis contract before
adding it to center configuration.

The assay narrows that list through `assay_specific_panels.expected_files`. For example, if an ASP expects `vcf_files`, `cov`, and `cnv`, those are the only DNA files accepted for that assay. If `cnv` is also listed in `required_files`, missing or unreadable CNV JSON fails the ingest before the sample is published as ready.

| File key | Default requirement | Data type | Consumed by | Meaning |
| --- | --- | --- | --- | --- |
| `vcf_files` | Required for `panel-dna` and `wgs` unless ASP overrides `required_files` | VEP-annotated VCF | Small variants, reports, OncoKB enrichment, database-version extraction | SNV and small indel calls for the sample. |
| `cnv` | Optional unless listed in ASP `required_files` | JSON | CNV tab, reports | Copy-number calls such as gains, losses, and size/effect metadata. |
| `cnvprofile` | Optional unless listed in ASP `required_files` | Image | CNV tab | Visual CNV profile displayed beside the CNV table. It is stored as sample file metadata and does not create CNV collection rows. |
| `cov` | Optional unless listed in ASP `required_files` | JSON | Coverage tab, overview QC | Gene/exon/probe coverage metrics. Coverage and `CNV_PROFILE` are independent resources. |
| `transloc` | Optional unless listed in ASP `required_files` | SnpEff-annotated breakend VCF | Translocations tab, reports | Structural/translocation calls. |
| `biomarkers` | Optional unless listed in ASP `required_files` | Shared JSON object | Independent HRD, MSI, and TMB measurements for headers, rules, and reports | [Shared measurement contract](ingest-files/biomarkers-json.md). Only supplied measurements become available. |
| `pgx` | Optional unless listed in ASP `required_files` | JSON object or array of objects | Persisted in `pgx`; no clinical review tab or report section | Pharmacogenomic calls or annotations. |

Ingest publication is atomic from the user's perspective:

1. Resolve ASP and active ASPC contracts.
2. Require readable ASP-mandatory files and record unavailable optional expected files.
3. Parse and validate the readable evidence resources.
4. Write the sample and parsed evidence in one required MongoDB transaction.
5. Commit the `ready` state with the successful dependent writes.
6. Abort on failure, leaving prior data unchanged; there is no compensating-delete fallback.

Pipeline-format example:

```yaml
diagnosis: "hematology-myeloid"
name: "seed_case"
genome_build: 38
sample_no: 2
case_id: "seed_case"
control_id: "seed_control"
profile: "production"
assay: "hema_GMSv1"
asp_family: "panel-dna"
asp_category: "DNA"
sex: "female"
sequencing_technology: "Illumina"
pipeline: "SomaticPanelPipeline"
pipeline_version: "3.1.14"
paired: true
clarity_case_id: "seed_case_clarity"
clarity_control_id: "seed_control_clarity"
clarity_case_pool_id: "seed_pool"
clarity_control_pool_id: "seed_pool"
case_ffpe: false
control_ffpe: false
case_sequencing_run: "seed_run"
control_sequencing_run: "seed_run"
case_reads: 49039064
control_reads: 45889968
case_purity: null
control_purity: null
vcf_files: "/srv/coyote4-data/coyote4/incoming/seed_case.vcf"
cnv: "/srv/coyote4-data/coyote4/incoming/seed_case.cnvs.json"
cnvprofile: "/srv/coyote4-data/coyote4/incoming/seed_case.profile.png"
cov: "/srv/coyote4-data/coyote4/incoming/seed_case.coverage.json"
```

Notes:

- `vcf_files` is the primary SNV/indel input.
- `cov` is used for coverage/gene coverage views.
- `cnv` and `cnvprofile` are optional but common for panel DNA workflows.
- `cnvprofile` is an image resource attached to the sample. It is served in the CNV tab beside the CNV table, but it does not create dependent database rows.
- `transloc`, `biomarkers`, and `pgx` are optional expected DNA resources. Missing or unreadable optional files are recorded as unavailable. Readable files must parse and validate before their evidence can support clinical review.
- The VCF `##VEP=` header supplies the database-version snapshot. This example
  intentionally does not repeat it in YAML.
- The raw file expectations for `vcf_files`, `cnv`, `cov`, `biomarkers`, `transloc`, and `pgx` are documented in [Sample Input Files](ingest-files/README.md#file-contracts).

## RNA sample YAML

RNA bundles may include these file keys:

- `fusion_files`
- `expression_path`
- `classification_path`
- `qc`
- `pgx`

As with DNA, the assay panel can narrow these through `assay_specific_panels.expected_files`, and only the configured RNA file keys are used by ingest and shown in the sample edit page.

| File key | Default requirement | Data type | Consumed by | Meaning |
| --- | --- | --- | --- | --- |
| `fusion_files` | Required for `panel-rna` and `wts` unless ASP overrides `required_files` | JSON | Fusions tab, RNA reports | Fusion calls and supporting evidence. |
| `expression_path` | Optional unless ASP marks it required | JSON | Expression/review workflows | Expression measurements or expression-derived features. |
| `classification_path` | Optional unless ASP marks it required | JSON | RNA classification workflows | Classifier output for RNA workflows. |
| `qc` | Optional unless ASP marks it required | JSON | RNA QC/overview | RNA quality-control metrics. |
| `pgx` | Optional unless listed in ASP `required_files` | JSON object or array of objects | Persisted in `pgx`; no clinical review tab or report section | Pharmacogenomic calls or annotations. |

Pipeline-format example:

```yaml
name: "RNA_DEMO"
case_id: "RNA_DEMO"
sample_no: 1
paired: false
genome_build: 38
profile: "production"
assay: "assay_rna_1"
asp_family: "wts"
asp_category: "RNA"
sex: "female"
sequencing_technology: "Illumina"
pipeline: "RnaFusionPipeline"
pipeline_version: "1.4.0"
clarity_case_id: "RNA_DEMO_CLARITY"
clarity_case_pool_id: "RNA_DEMO_POOL"
case_ffpe: false
case_sequencing_run: "RUN_RNA_001"
case_reads: 58200431
case_purity: null
fusion_files: "/srv/coyote4-data/coyote4/incoming/rna_demo.fusions.json"
expression_path: "/srv/coyote4-data/coyote4/incoming/rna_demo.expression.json"
classification_path: "/srv/coyote4-data/coyote4/incoming/rna_demo.classification.json"
qc: "/srv/coyote4-data/coyote4/incoming/rna_demo.qc.json"
```

Notes:

- `fusion_files` is the main RNA variant-like input.
- `expression_path`, `classification_path`, and `qc` are optional but recommended for richer RNA workflows.
- RNA manifests support the same case and control metadata fields as DNA
  manifests: Clarity IDs, pool IDs, FFPE state, sequencing run, read count, and
  purity where meaningful. Unpaired RNA samples omit control fields. Missing
  source metadata must remain absent; ingest does not invent a sequencing run or
  read count.
- RNA fusion ingest has no VEP step. FusionCatcher and STAR-Fusion frame,
  breakpoint-region, and evidence values are stored as caller output and are
  never interpreted through `vep_metadata` or written to `anno_vep`.
- `pipeline` and `pipeline_version` identify the upstream workflow release. The
  current sample contract does not have a separate per-caller software-version
  map. A center using independently versioned FusionCatcher and STAR-Fusion
  releases should define that provenance contract before adding ad-hoc keys to
  `database_versions`; caller software versions are not database versions.
- `expression_path` and `classification_path` are valid only for an ASP whose
  sequencing family is `wts`, and only when the resolved ASPC enables the
  corresponding `EXPRESSION` or `CLASSIFICATION` analysis. Targeted
  `panel-rna` configurations may enable fusion and QC, but cannot enable
  expression or classification.
- A selected fusion ISGL contains one gene symbol per line. A fusion passes the
  gene-list predicate when either `gene1` or `gene2` occurs in the effective
  selected list. With no selected fusion ISGL, the ASP covered genes apply; if
  the resolved scope is empty, no fusions pass the gene-list predicate.
- A repo-local example is available at `tests/fixtures/ingest/generic_rna_sample.yaml`.
- The raw JSON file expectations for `fusion_files`, `expression_path`, `classification_path`, and `qc` are documented in [Sample Input Files](ingest-files/README.md#file-contracts).

## Database-version extraction and override behavior

For DNA VCF ingest, Coyote4 reads the first `##VEP=` header line and retains
only recognised version fields. The retained values are written to
`samples.database_versions`; all other VEP-header details, including paths,
timestamps, and plugin-specific values, are discarded.

For human builds 37 and 38, `database_versions.assembly` stores `GRCh37` or
`GRCh38`. Patch labels such as `GRCh38.p13` and aliases `hg19` and `hg38`
resolve to their base build. The separate `genome_build` field uses an integer.

If the YAML includes `database_versions`, Coyote4 validates its keys and merges
the values after header extraction. Therefore a YAML value has precedence for
the same canonical key, while header-derived values remain for keys absent from
the YAML. If neither source supplies a recognised value, no placeholder is
written.

`database_versions.vep`, when present, is used at runtime to:

- resolve consequence-group mappings from `vep_metadata`
- load VEP consequence translations
- load variant-class translations for sample views and reports

The sample retains the VEP metadata version used when reopening or reporting it.

DNA report generation and all sample-bound DNA table/filter operations require
`sample.database_versions.vep` during consequence resolution. They do not fall
back to the newest `vep_metadata` document. A VCF without a usable VEP version
can be ingested as raw data, but DNA interpretation/reporting cannot proceed
until the sample has a valid VEP version linked to seeded `vep_metadata`.

## Database version metadata

The following are the only stored keys. Their labels may occur with different
punctuation or casing in a VCF header; the VCF parser normalizes recognised
external labels. A YAML override must use the canonical key exactly.

| Stored key | Display label | Example |
| --- | --- | --- |
| `assembly` | Assembly | `GRCh38` |
| `clinvar` | ClinVar | `202008` |
| `cosmic` | COSMIC | `92` |
| `dbsnp` | dbSNP | `154` |
| `ensembl` | Ensembl | `103.4c8d44a` |
| `gencode` | GENCODE | `GENCODE 37` |
| `genebuild` | Genebuild | `2014-07` |
| `gnomad` | gnomAD | `r2.1` |
| `hgmd_public` | HGMD Public | `20194` |
| `polyphen` | PolyPhen | `2.2.2` |
| `sift` | SIFT | `sift5.2.2` |
| `vep` | VEP | `103` |

When YAML or API input supplies `database_versions`, it must use these canonical
keys exactly. Only external VCF-header labels are normalized before persistence.

## Validation reminders

- DNA sample YAML must not include RNA file keys.
- RNA sample YAML must not include DNA file keys.
- `case_id` is always required.
- `control_id` must be omitted for single-sample ingest.
- `sample_no` must match the pairing mode.
- DNA VCF headers should provide `vep`; a manifest override is available only
  for an explicit correction or an upstream pipeline that cannot emit it.
- `database_versions.vep`, when stored, must be seeded in `vep_metadata` before
  DNA filtering or reporting.
- If `filters` is omitted entirely during ingest, ASPC defaults are initialized onto the sample.
- Once stored, `samples.filters` is used as-is until reset or explicit update.
- A pipeline manifest may use `assay`, `diagnosis`, `profile`, and
  `sequencing_technology`; they are normalized before clinical validation.
- Source file paths below `COYOTE4_DATA_HOST_ROOT` are retained unchanged in
  sample file records. Any symlink target outside that root requires its own
  same-path Compose bind mount.
