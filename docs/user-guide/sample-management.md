# Sample management

The Samples page is the clinical worklist. It shows every sample visible to the
current user after role, assay, group, environment, date, and search filters are
applied.

## Find samples

![Synthetic worklist in Modern layout with testing samples visible.](../assets/screenshots/find-sample.png)

1. Choose **All profiles** to include testing samples you can access.
2. Enter a sample or case identifier in **Search samples** and select **Search**.
3. Check **Live samples** for active work or **Reported samples** for saved reports.
   When several rows share a case ID, check the sample name and assay before opening one.

| Control | Behavior |
| --- | --- |
| DNA/RNA menu | Restricts the worklist by omics layer, sequencing family, or assay group. |
| Environment scope | Shows production only or all environments allowed for the user. |
| Date added | Uses a preset or custom date range. |
| Search | Searches supported sample and case identifiers on submission. |
| Rows per page | Sets the size of each Live and Reported page and saves it to your profile. |
| Live samples | Shows samples still in the active review workflow. |
| Reported samples | Shows samples with saved reports and includes the latest report date. |

The worklist has **Classic** and **Modern** layouts. Classic shows both worklist
sections together. Each has its own sort order, page number and total. Modern shows the selected tab and the matching count on the other tab.
Export to CSV retrieves biomarker values for the displayed page when selected.
The layout choice is saved in the user profile. While the worklist is open,
committed changes trigger a fresh read with your current filters and permissions.
When a sample’s first report is saved, the updated worklist shows it in Reported
if it matches your filters and page.

Returning to a background tab or reconnecting refreshes the view. If live updates
are interrupted, a message appears and visible pages check for changes every
five seconds while the network is available. An offline browser cannot receive
new data.

## Table columns

| Column | Meaning |
| --- | --- |
| Sample | Canonical sample name and link to its workspace. |
| Case ID | Case identifier supplied by the ingest manifest. |
| Case Clarity | Case identifier from the upstream LIMS when provided. |
| Control | Control sample identifier for paired analyses. |
| Control Clarity | Control LIMS identifier when provided. |
| Profile | Production, validation, testing, or development context. |
| Assay | Assay panel used to resolve configuration. |
| Diagnosis | Requested in-silico diagnosis or `base`. |
| Pipeline | Pipeline name and version when supplied. |
| Data | One status indicator: a tick for complete data, warning for partial availability, or cross when unavailable. Hover, focus, or click opens counts and availability for every listed data type. |
| Added | Time the sample was added, shown in local time. |
| Latest reported | Most recent saved report time on the reported worklist. |

The Data column is not sortable. Its tooltip retains the separate counts and
availability states for the sample's analysis types.

## Open a sample

Select the document icon for **Overview**, or the sample name for **Findings**. The workspace displays only analyses
enabled by the sample omics layer and resolved ASPC.

In **Overview → Workflow**, Diagnosis shows the current display name from the
shared diagnosis collection. If the definition is missing, the row shows the
sample’s saved diagnosis ID. Pipeline shows the version in parentheses when known.

| Sample type | Possible pages |
| --- | --- |
| DNA | Overview, findings or separate SNV/CNV/translocation tabs, coverage, biomarkers, PGx when supported, and reports. |
| RNA | Overview, fusions, expression/classification for enabled WTS workflows, QC, PGx when supported, and reports. |

A missing analysis page means it is not enabled for that sample. It does not
mean that the analysis ran and returned no findings.

For symptom-based checks, see [sample readiness and missing results](sample-readiness-and-missing-results.md).

## Sorting and navigation state

Server-backed tables sort the complete filtered result before pagination.
Multiple columns may be added to the sort order. Supported table state is kept
in the URL, so opening a finding and returning restores the active analysis,
filters, sorting, search, and page.

## Export

**Export to CSV** includes the table's data columns and omits selection and
action controls. Sample export includes identifiers, assay context, pipeline
metadata, resource states, biomarker values, counts, and report dates where
available.

## Related guides

| Task | Guide |
| --- | --- |
| DNA review | [DNA clinical review](dna-review.md) |
| RNA review | [RNA clinical review](rna-review.md) |
| Review and report a sample | [Sample review](clinical-review-workflow.md) |
