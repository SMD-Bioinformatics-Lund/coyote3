# Data and clinical reference

<!-- badges:start -->
![Coyote4: 4.0.0](https://img.shields.io/badge/Coyote4-4.0.0-4F46A5?style=flat) ![License: GPL-3.0-only](https://img.shields.io/badge/License-GPL--3.0--only-2E7D32?style=flat)
<!-- badges:end -->

For a file entering Coyote4, look up its manifest key and input format. For a record already saved, look up the collection contract and its links. Reviewers can follow the [clinical review walkthrough](../user-guide/clinical-review-workflow.md) from the sample list to a saved report.

## Samples and input files

| Subject | Reference |
| --- | --- |
| Terms such as assay, ASPC and ISGL | [Clinical concepts](clinical-concepts.md) |
| Sample identity and submitted files | [Sample manifest](sample-manifest.md) |
| VCF, JSON and other pipeline inputs | [Input formats](ingest-files/README.md), [format conventions](file-format-conventions.md) |
| HRD, MSI and TMB | [Measurements](measurement-analyses.md) |

## Filtering, reporting and evidence

| Subject | Reference |
| --- | --- |
| Finding selection | [Assay filtering](assay-filtering.md) |
| Filter values and limits | [Filter fields](filter-profile-fields.md) |
| Conditions used in query rules | [Fields and operators](query-condition-fields.md) |
| Suggested report and annotation text | [Reporting rules](clinical-reporting-rules.md) |
| Saved report contents and history | [Report snapshots](report-snapshots.md) |
| External annotation evidence | [Knowledgebases](knowledgebases/README.md) |

## Data structures

| Subject | Reference |
| --- | --- |
| Application components | [System overview](application-overview.md), [domain services](domain-services.md) |
| Finding relationships | [DNA and RNA model](dna-rna-data-model.md) |
| Stored document fields | [Collection contracts](mongodb-collections.md) |
| Links between collections | [Collection relationships](collection-dependencies/README.md) |
| Files written or consumed by the application | [Operational files](operational-files.md) |
