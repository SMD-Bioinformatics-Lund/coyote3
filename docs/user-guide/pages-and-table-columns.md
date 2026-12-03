# UI Page And Table Reference

Look up a screen, column or badge here. For the steps to review a case and issue a
report, follow the [clinical review procedure](clinical-review-workflow.md).

| Look up | Section |
| --- | --- |
| Review flags, tiers and evidence symbols | [Badge reference](#badge-reference) |
| Sample list, filters and readiness | [Samples page](#samples-page) and [sample detail](#sample-detail) |
| Small-variant, CNV or structural result columns | [Small variants](#small-variants), [CNVs](#cnvs-tab), [translocations](#translocations-tab) and [RNA fusions](#fusions-tab) |
| Finding annotations and supporting evidence | [Finding detail pages](#finding-detail-pages) |
| Report list and saved documents | [Reports and saved reports](#reports-page-and-saved-reports) |
| Assay catalogs and administration tables | [Assay catalog](#assay-catalog), [matrix](#assay-catalog-matrix) and [admin pages](#admin-pages) |

## General Table Rules

All clinical tables follow the same basic conventions.

| Pattern | Meaning |
| --- | --- |
| Search field | Filters the visible table rows or submits a backend search, depending on the page. |
| Export to CSV | Downloads the same clinical context represented by the table, not a raw MongoDB dump. |
| Row count | Shows the total number of returned rows for the current filters and page. |
| Sorting | Server-paginated clinical tables sort the complete filtered result set before pagination. Sorting a column therefore changes the full result order, not only the currently visible page. Clicking additional sortable headers builds a multi-column sort. |
| Human dates | Dates are shown as relative text when appropriate, such as `6 h ago`; detailed timestamps remain available in tooltips or detail views. |
| Compact counts | Large counts use short forms such as `5K` so dense tables stay readable. |
| Header rows | Header cells are visually separated from data cells with stronger background and borders. |
| Detail action | Opens the clinical detail page for the row. |

### Contextual Tooltips

Informative controls, compact markers, truncated values, dates, and icon-only
actions use one application-wide tooltip surface. Tooltips open on pointer hover
and keyboard focus, remain close to the pointer or focused control, and move
above the control when there is insufficient space below. The surface uses an
opaque themed background so table text does not show through it.

Clinical badges provide domain-specific content rather than a color
description. For example, consequence tooltips explain the VEP term and impact,
filter-flag tooltips explain the configured filter rule, and CNV artefact
tooltips show the upstream frequency and reference-case count. Concise hints on
general controls are upgraded by the same global tooltip layer. Semantic titles
required for embedded report frames remain accessibility labels and are not
treated as hover hints.

> **Info: Table caching and refresh**
>
>
> Table requests are cached by their clinical query state: sample, page, page size,
> search text, sort columns, and sort directions. Revisiting the same query state
> can reuse cached data for a short time. Paged table state is also reflected
> in the URL so opening a detail page and returning to the sample restores the
> same tab, search, page size, page, and sorting context. Applying filters or
> changing finding state, such as false positive, blacklist, irrelevant,
> interesting, or tier, invalidates the relevant table queries so the next view
> reflects persisted backend state. Smaller client-side tables use the same
> multi-column sort component. When a page controls the table state, the
> sort order is reflected in the URL; otherwise only search and sort settings
> are stored in browser session storage. Row data is not duplicated there.
>

> **Tip: Clinical table reading**
>
>
> Start from the left side of a row. The status column tells you whether the finding has review flags, knowledgebase evidence, comments, or pharmacogenomic context before you read the biological columns.
>

## Badge Reference

### Review Status Badges

These appear in the compact status column of variant-like tables.

| Badge | Meaning | Typical location |
| --- | --- | --- |
| False-positive icon | The finding has been marked as a false positive. The row is visually muted/red-tinted and excluded from normal reporting decisions. | Small variants, CNVs, fusions, translocations, detail pages |
| Blacklist icon | The finding matches a blacklisted technical artifact unless an override exists. | Small variants and other finding tables |
| Irrelevant icon | The finding has been marked clinically irrelevant for the current review context. | Finding tables |
| Interesting icon | The finding has been marked for follow-up or special attention. | Finding tables |
| Comment icon | The finding has one or more comments or annotations. | Finding tables and detail pages |
| `OKB` | The gene is present in the local public OncoKB cancer gene cache. This links to the OncoKB gene page. | Status column, knowledgebase cards |
| `Rx` | Historical local OncoKB actionable evidence exists for the gene or alteration. This is local evidence only and can include drug-level fields from historical center data. | Status column, knowledgebase cards |
| `PGx` | The gene is present in the ClinPGx public gene cache. This links to ClinPGx public gene information when available. Detail pages can fetch richer public API knowledge on demand. | Status column, knowledgebase cards |
| `CGC` | At least one involved gene is present in the installed COSMIC Cancer Gene Census. The tooltip identifies the matching gene or genes. | Small-variant, CNV, fusion, and translocation status columns |

> **Warning: Badge placement**
>
>
> OncoKB and ClinPGx markers are not displayed beside the gene name. They are displayed in the status/evidence column so the gene symbol remains biologically faithful to the source finding.
>

### Tier Badges

| Badge | Meaning | Color intent |
| --- | --- | --- |
| `1` | Tier I, strong clinical significance. | Red/orange clinical priority |
| `2` | Tier II, potential clinical significance. | Yellow/orange review priority |
| `3` | Tier III, uncertain clinical significance. | Blue informational priority |
| `4` | Tier IV, benign or likely benign. | Green low-priority/benign |
| `-` | No tier has been assigned. | Neutral |

Clicking a tier badge in a finding table opens the reported-variant context page for that tiered variant when the row has enough saved classification context.

### Filter Flag Badges

Filter badges are compact labels derived from the VCF `FILTER` field and center-configured metadata in `api/src/coyote_api/config/examples/center/filter_flag_metadata.yaml`.

| Badge family | Meaning |
| --- | --- |
| `PASS` | The finding passed primary pipeline filters. |
| `FAIL...` | A failing quality or rule condition. These badges use fail coloring. |
| `WARN...` | A warning condition that requires review but is not an automatic failure. |
| `PON...` | Panel-of-normals overlap or related artifact evidence. |
| `LOD...` or `T_LOD...` | Limit-of-detection or low-support review condition. |
| Other configured labels | Center-specific labels defined in filter metadata. |

Hovering a flag badge shows the exact raw flag token and the configured explanation for that token.

### VEP Consequence And Impact Badges

Consequence badges are rendered from the selected VEP consequence terms and VEP metadata.

| Impact | Meaning | Color intent |
| --- | --- | --- |
| `HIGH` | Usually protein-truncating, splice-critical, or otherwise high-impact. | Fail/red |
| `MODERATE` | Protein-altering or likely coding consequence. | Warn/yellow |
| `LOW` | Synonymous or low-effect coding consequence. | Pass/green |
| `MODIFIER` | Usually non-coding, intronic, regulatory, upstream, or downstream. | Neutral |

Common compact labels include `missense`, `frameshift`, `splice donor`, `splice acceptor`, `splice region`, `inframe insertion`, `inframe deletion`, `synonymous`, `intron`, and `coding sequence`. Hovering a consequence badge shows the source VEP term, impact, and metadata description.

### Caller And Prediction Badges

| Badge type | Meaning |
| --- | --- |
| Caller badge | One badge per caller, such as `FREEBAYES`, `TNSCOPE`, or `VARDICT`. |
| SIFT/PolyPhen prediction | Color-coded functional prediction. Damaging/deleterious calls use fail or warning colors; benign/tolerated calls use pass coloring; unknown calls are neutral. |
| Biomarker badge | Displays measured HRD, MSI, and TMB values enabled in the sample's stored ASPC. Missing values are omitted; valid zeros are retained. |

## Dashboard

The dashboard is the operational entry point. It summarizes work that a reviewer, developer, or administrator should notice quickly.

| Section | Information shown |
| --- | --- |
| Sample totals | Total samples, analyzed samples, pending samples, and available variants. |
| Variant review | SNV, CNV, fusion, translocation, false-positive, blacklist, pathogenic, VUS, and tier distribution summaries. |
| Top tiered genes | Up to 15 genes ranked by current Tier 1-4 annotation identities across all supported nomenclatures, with tier counts and links to Gene Cohort Explorer. |
| Workflow queues | Ingest status, report readiness, and review state summaries. |
| Sample profiles | Production and non-production profile distribution. |
| Pipeline distribution | Visible samples grouped by their recorded pipeline and pipeline version, with analysed progress per group. |
| Recent samples | Latest loaded samples with assay, diagnosis, status, counts, and relative added time. |
| Panel gene coverage | Covered and germline gene assignments for active targeted DNA and RNA panels. WGS and WTS definitions are intentionally excluded. |
| Panel portfolio | Active targeted-panel count, represented assay groups, accreditation count, and covered/germline gene assignments. |
| Panel analysis capability | Active targeted-panel ASPCs grouped by analysis type, comparing configurations where the analysis is enabled with configurations where it is reportable. WGS and WTS are excluded. |
| Resource health | Operational counts and configuration coverage that help identify stale or missing setup. |
| Knowledgebases online | One compact entry per installed or configured source family, with active release identifiers de-duplicated across that family's products and a link to Knowledgebase Details. |

> **Info: Dashboard performance**
>
>
> Dashboard panels should use aggregate backend endpoints instead of loading full clinical tables. The page is intended to answer "what needs attention?" without triggering heavy review queries.
>

## Knowledgebase Details

Route: `/knowledgebases`

The Knowledgebase Details page is the reference-data inventory and aggregate
coverage view. Opaque source panels group availability, reference coverage,
Cancer Gene Census detail, and a compact product release table. OncoKB gene
types and ClinPGx capabilities use interactive donuts; CIViC and HPA appear
when their local collections contain data. Hovering a segment emphasizes that
segment without changing the underlying count.

When Cancer Gene Census is installed, a large multi-ring chart shows CGC tier,
somatic/germline scope, and role-in-cancer distributions. Ranked mutation
types, molecular-genetics terms, and hallmarks appear only when their source
fields or companion collection have data. Sections for absent collections are
omitted.

This page contains knowledgebase metadata and aggregate reference counts only;
it does not query or display sample-linked information.

The public catalog, assay matrix, assay gene tables, and public gene-list tables
show compact `OncoKB`, `CGC`, `CIViC`, and `PGx` source tags beside genes when
the corresponding local reference collection contains that gene. These tags
indicate reference membership only and do not classify a gene or finding.

## Samples Page

Route: `/samples`

The Samples page lists loaded samples visible to the user. It starts in production scope and can be switched to all permitted profiles. The date control can show all samples, samples added today, or rolling 24-hour, 3-day, 7-day, and 30-day windows. A custom range accepts inclusive local calendar dates; the browser converts those boundaries to UTC before querying the API. The **Maximum rows per page** control selects 25, 50, 100, or 200 rows without limiting the complete result set. Live and reported samples have independent page numbers.

The DNA/RNA navigation menus filter by assay family and assay group using the
registered assays. Counts and group filters follow the same assay-access and
profile scope. Selecting or clearing a group returns both worklists to page one.
Other list filters, such as search text and date range, still apply, so the visible
result count can be lower than the navigation count.

Search is evaluated by the API against the complete sample catalog available to the user before pagination. It matches sample, case, control, and case/control Clarity identifiers. The table total reports the exact number of matching samples, and **Previous** and **Next** navigate every matching page. Sorting is also applied by the API before pagination, including multi-column sorting.

The default **Classic** layout shows the live and reported worklists on the same page. **Modern** provides a focused worklist with separate Live samples and Reported samples tabs. The choice is stored in `users.ui_settings.sample_list_layout` as `classic` or `modern`. An informational banner offers Modern until the user selects that layout for the first time. That acknowledgement is stored in `sample_list_modern_view_tried`, so returning to Classic does not restore the banner.

The layout preferences and default table page size are available from the authenticated user's **Profile** page. Administrators with user-view or user-edit access can inspect or update the same preferences in the **Users** resource under **User settings**. These controls update the structured `ui_settings` object; administrators do not need to edit JSON.

`users.ui_settings.table_page_size` controls the default page size for application tables. The supported values are `25`, `50`, `100`, and `200`; the default is `200`. Existing account preferences and explicit URL page sizes remain in effect. Changing a standard table’s page size saves the new account preference. Findings use the per-table choices described under Sample Detail. Local tables paginate their filtered rows in the browser, while clinical result tables request the selected page from the API. CSV export is not restricted to the visible browser page when the full filtered result is already available locally.

| User setting | Allowed values | Default | Effect |
| --- | --- | --- | --- |
| `analysis_layout` | `classic`, `modern` | `classic` | Uses the combined Findings workspace or separate analysis tabs. |
| `sample_list_layout` | `classic`, `modern` | `classic` | Uses the combined samples worklist or separate Live and Reported tabs. |
| `table_page_size` | `25`, `50`, `100`, `200` | `200` | Sets the account-wide default number of rows per table page. |
| `analysis_modern_view_tried` | `true`, `false` | `false` | Records whether the analysis-layout introduction has been acknowledged. |
| `sample_list_modern_view_tried` | `true`, `false` | `false` | Records whether the samples-layout introduction has been acknowledged. |

Date, profile, live/reported, assay, search, rows-per-page, page, and sort selections are kept in the URL. Refreshing the page or sharing the URL therefore preserves the worklist view without retaining a second copy of the result set in browser memory.

| Column | Data shown | Badges and symbols |
| --- | --- | --- |
| Sample | Select the name to open Findings or the document icon to open Overview. | Document icon |
| Case ID | Case sample identifier from the sample document. | Plain text |
| Case Clarity | Case Clarity/LIMS identifier. | Plain text |
| Control | Control sample identifier when paired. | `-` when unavailable |
| Control Clarity | Control Clarity/LIMS identifier. | `-` when unavailable |
| Profile | Sample profile/environment. | Profile badge such as production/prod |
| Assay | Assay panel identifier. | Plain text |
| Diagnosis | ASPC/diagnosis context. | Plain text |
| Pipeline | Pipeline name and version when recorded. | Plain text |
| Data | Availability of each recorded or expected data type. | One tick for complete data, a warning for partial availability, or a cross when unavailable. Hover or keyboard focus shows every data type and its count or availability. Click to keep details open; press Escape to close them. |
| Added | Human relative added time. | Full timestamp in tooltip |
| Latest reported | Most recent saved report time, on the reported worklist. | Full timestamp in tooltip |

An analysis that is not applicable to a sample is omitted rather than shown as failed. A bundle remains `loading` only while its dependent records are being committed and is excluded from standard worklists. If ingest fails, the staged sample and dependent records are removed; the failure is recorded in ingest operations and audit events. The data tooltip identifies unavailable resources, including missing expected files. A loaded finding file with zero findings remains available.

## Sample Detail

Route: `/samples/:id`

The sample detail page is the main review workspace. Analysis areas are shown from the ASPC revision recorded on the sample, so a sample only exposes analyses enabled when that configuration was applied. Findings opens at `/findings/:id`. Other sample views use `/samples/:id`. The URL retains the selected analysis and table settings on refresh. Availability is validated only after the sample context has loaded.

The **Analysis layout** control provides two account-wide presentation modes:

| Layout | Behavior |
| --- | --- |
| Classic | Shows all enabled findings on one page at `/findings/:id`. Use **Jump to** to move between sections. Use the bookmark beside a finding to compare up to five complete rows while reviewing the tables. Each analysis keeps its own column headings. Use the bookmark again to remove a row. Each table’s **Filters** button opens its group in the shared sidebar. Several groups can stay expanded. |
| Modern | Presents each enabled analysis as an individual tab. This is useful when a reviewer wants the maximum horizontal and vertical space for one table. |

Classic is the default. The selected value is stored once as `ui_settings.analysis_layout`, using `classic` or `modern`, in the authenticated user's document. It applies to both DNA and RNA workspaces and is restored on later sessions. An informational banner offers Modern until it has been selected once. The `analysis_modern_view_tried` acknowledgement keeps the banner dismissed after the user returns to Classic. Changing the layout does not modify the sample, ASPC, filters, findings, or report state. Coverage and Reports remain separate tabs in either layout because they are supporting workflows rather than finding tables.

Each findings table starts at 200 rows. Choose **25**, **50**, **100**, **200**, or **All** above that table. With **All**, server-paged findings load in batches of up to 200 as you reach the end of the loaded rows. Search and sort apply to the full result set. The footer shows how many matches have loaded and offers a retry if a batch fails.

### Sample Header

The header shows sample name, assay, profile, ingest status, and available biomarkers. Biomarker badges are shown only when values are present and meaningful.

### Overview Tab

The overview tab mirrors the sample settings and sample-level context needed before review.

| Card | Information shown |
| --- | --- |
| Sample Meta | Analysis, assay, diagnosis, pipeline and configuration revision. **Update configuration** opens a preview when a newer revision is available. |
| Case and Control | Specimen IDs, Clarity and pool IDs, sequencing runs, reads, alignment files, FFPE and purity. A pencil beside a missing value opens an editor for users with `sample:edit:own`. Enter purity as a percentage. |
| Files & QC | Required and optional files, paths, availability, recorded checksums and registration dates, known sizes and analysis counts. |
| Record history and database versions | Creation and update attribution and the recorded reference database versions. |
| Sample Gene Settings | Selected lists and ad-hoc genes by analysis, effective gene count and assay coverage. **View genes** expands the searchable list. |
| Configured Filters | Sample filter values by analysis and intent. The pencil opens the Findings filter editor in place. |
| Saved Reports | View and download links for reports included in the sample overview. |

> **Caution: Raw payloads**
>
>
> Normal clinical views should not expose raw JSON payloads. Raw inspectors belong only in explicit diagnostics or developer/admin debug screens.
>

### Small Variants

Route: `/samples/:id` in the Small Variants tab or the corresponding Findings section

| Column | Data shown | Badges and symbols |
| --- | --- | --- |
| Select | Row checkbox for bulk actions. | Checkbox |
| Info | Review and knowledgebase status. | False-positive, blacklist, irrelevant, interesting, comment, `OKB`, `Rx`, `PGx`, `CGC` |
| Gene | Source display gene resolved through HGNC when available. | Gene link; info indicator when alias/previous symbol was normalized |
| HGVS | HGVSc and HGVSp for the selected transcript. | Expandable text |
| Exon | Selected transcript exon value. | Plain text |
| Intron | Selected transcript intron value. | Plain text |
| Type | Compact variant class. | `SNV`, `DEL`, `INS`, `INDEL`, `SUB` |
| Indel Size | SVLEN/indel size when present. | `-` when unavailable |
| Consequence | VEP selected consequence terms. | Impact-colored consequence badges |
| PopFreq (%) | Public population frequency as percent, displayed with up to six decimal places. | Monospace number; `0` is retained and missing data is `-` |
| HS | Existing hotspot metadata attached to the variant. | Amber hotspot icon with source and identifier details on hover; `-` when unavailable. When a source contains multiple COSMIC identifiers, only its latest identifier is displayed. |
| Tier | Current classification tier. | Tier badge; opens reported context when available |
| Chr:Pos | Chromosome coordinate. | Neutral coordinate link for IGV |
| Flags | Filter flags from VCF/filter metadata. | PASS/WARN/FAIL/PON/LOD badges |
| Case % | Case VAF percentage and depth. The sample header shows the specimen identifiers. | VAF percentage followed by `(VD/DP)` |
| Control % | Control VAF percentage and depth. Hidden for unpaired samples. | VAF percentage followed by `(VD/DP)` |
| Unlabeled detail column | Opens variant detail. | Detail icon |

Bulk actions include assigning or removing tiers, marking or unmarking a review
state such as false positive, irrelevant, or interesting, adding blacklist
entries, overriding blacklist, and clearing blacklist overrides. Bulk actions
require confirmation and update the table in place after success.

Tier I–III bulk actions offer **Include automatic text** from published annotation
templates. Preview the generated text before confirming. See [bulk actions](dna-review.md#bulk-actions)
for the steps and unmatched-template behavior.

Small-variant sorting is performed after all active filters and search terms have
been applied and before the page slice is returned. Frequency columns, including
case VAF, control VAF, and population frequency, are sorted numerically across
the complete filtered result set. CNV, fusion, and translocation tables follow
the same rule: search and multi-column sort are applied to the filtered backend
result before pagination.

### CNVs Tab

The CNV tab lists copy-number events and opens CNV detail pages.

| Column | Data shown |
| --- | --- |
| Select | Checkbox for permitted bulk actions. |
| Genes | Primary genes, with a count of other genes in the event. |
| Region & Size | Chromosomal interval and event length. Ratio-based calls are evaluated against the configured CNV size range. Structural breakpoint calls with split-read or paired-read evidence are retained even when they do not carry a ratio or meet the segment-size range. |
| Callers | Tools that reported the event. |
| Filter flags | Caller-aware filter metadata from the finding. |
| CN | Diploid copy-number estimate calculated as `2 × 2^ratio`, with the source log2 ratio in parentheses. Structural callers without a ratio display `-`; Coyote does not invent a copy-number estimate for them. |
| Purity | Purity-adjusted copy-number estimate. The column heading includes the case purity used for the calculation when one is available. Gains use `copy number / purity`; losses use `copy number × purity`, preserving the established clinical review convention. |
| SR (ref/alt) | Caller-supplied split-read evidence. This is the primary table evidence for Manta-style calls that do not contain a copy-number ratio. The value is displayed as stored and is not recalculated by Coyote. |
| Status | Review state such as false positive, report inclusion, noteworthy, or normal/control call. Each marker has an explanatory tooltip. Factory query rules retain `NORMAL` calls for WGS and exclude `NORMAL=1` for other families; the assay's published query rules can override this. |
| Artefact | One badge for each caller-supplied `AFRQ_*` field. Hovering shows the frequency and its matching `ACOUNT_*` reference-case count. These values are upstream evidence, not frequencies calculated by Coyote. |
| Unlabeled detail column | Opens the CNV detail page. Review-state and report-inclusion actions are available through the permitted bulk actions and detail controls. |

The CNV bulk-action menu supports tier assignment when tiering is
enabled, false-positive flags, explicit report selection and noteworthy flags.
CNV tiering is enabled by default. Removing an explicit report flag does not
exclude a finding that still has an allowed, usable tier. Report filters and
false-positive exclusions remain effective.

SNV and CNV gene-list scopes are independent. `ISGL.list_type` determines the
selectors in which a list is available; the saved target-specific selection
determines where it is applied. Selecting a multi-purpose ISGL in the SNV
selector therefore does not filter the CNV table. Without a CNV selection, the
table uses ASP covered genes. If neither a CNV selection nor panel genes exist,
there is no CNV gene restriction. An explicitly selected empty or unavailable list
still selects no findings.
RNA fusion uses the same target-specific rule. DNA
fusion/translocation review has its own saved selection under
`filters.somatic.translocation.fusionlists`; it accepts fusion-compatible
ISGLs but does not inherit the RNA fusion or SNV selection.

#### CNV Profile Review

When a DNA sample includes an ingested CNV profile image, the CNV tab presents the calls table and profile in one review workspace. On desktop displays, drag the divider to allocate more width to either the table or image; the selected split is retained in the browser for later reviews. The divider also supports the arrow, Home, and End keys. The profile stays in view as its table scrolls, and its background extends the height of the table. Use **Hide profile** for more table space. In a narrow workspace, **View profile** opens the image in a dialog.

The rotate control switches the profile between its original `0°` orientation and a clockwise `90°` orientation. The image keeps its proportions as the divider moves. If the rotated profile is taller than the viewport, scroll within the image pane to see the rest. Selecting the image opens the original profile in a separate browser tab.

### Fusions Tab

The fusions tab lists caller observations for an enabled fusion analysis. The
table uses the one call marked `selected` in each fusion document. Alternative
calls remain available on the fusion detail page and may be selected there.

| Column family | Data shown |
| --- | --- |
| Select | Checkbox for permitted bulk actions. |
| Info | Review flags, comments, and knowledgebase indicators when available. |
| Fusion | Fusion partners displayed as `Gene1::Gene2`, with a separate link for each gene. |
| Effect | Caller-reported frame context. A normalized value exactly equal to `in-frame` is shown as in-frame; every other non-empty effect is shown as out-of-frame. The tooltip identifies this as caller output rather than a DNA VEP consequence. |
| SP | Spanning-pair count from the selected call. |
| Unique SR | Unique spanning-read count from the selected call. |
| Fusion points | The selected call's two breakpoints. |
| Description | Comma-delimited caller evidence displayed as bounded badges. Exact terms are categorized by `clinical_vocabulary.toml`: important cancer-reference terms are green, not-important or artifact-associated terms are red, contextual terms are gray, and unknown terms are neutral. These colors support review and are not clinical classifications. |
| Callers | Lowercase caller badges for all callers represented in the fusion document. Hover help identifies the upstream caller. |
| Tier | Fusion classification tier. |
| Unlabeled detail column | Opens the fusion detail page, which also supports classification and review-state changes. The `Interesting` review state does not include or exclude a fusion from the report. |

The fusion bulk-action menu contains only fusion review operations: assign or
remove tiers and mark or unmark false positive, irrelevant, interesting, and
blacklisted. These mutations require the
`fusion:manage` permission. The detail page exposes the same controls and
displays their current state using the same review vocabulary as DNA finding
pages.

RNA fusion report eligibility is independent of the `interesting` marker. A
fusion is included only when its classification is Tier 1, Tier 2, or Tier 3
and it is not false positive, irrelevant, or blacklisted. Tier 4 and
unclassified fusions are not reportable.

Fusion filter selections are combined predictably. Multiple selected callers
are alternatives, and multiple selected effects or description terms are also
alternatives within their respective group. Different groups are cumulative:
a matching fusion call must satisfy the selected caller, effect, description,
and read-support groups together. All call-level predicates must be satisfied
by one member of `calls`; evidence from different caller observations is never
combined to admit a row. Description matching uses complete comma-delimited
terms and is case-insensitive, so selecting `cancer` does not match an unrelated
partial word.

The sample overview groups configured filters by analysis. RNA samples display
only fusion callers, effects, lists, and support thresholds when fusion analysis
is enabled. DNA samples display only enabled DNA filter groups (SNV, CNV,
coverage, and DNA fusion/translocation). DNA thresholds are never shown for an
RNA sample, and RNA spanning-read filters are never shown for a DNA sample.

### Expression Tab

The expression tab is a WTS analysis view. It appears only when all of these
conditions are true:

1. the sample is RNA;
2. the ASP belongs to the `wts` family;
3. the sample's recorded ASPC revision enables the `EXPRESSION` analysis type; and
4. an expression resource was successfully ingested for the sample.

| Column | Meaning |
| --- | --- |
| Gene | HGNC symbol from the expression result, with the Ensembl gene identifier as a fallback. |
| TPM | Sample transcripts-per-million value. |
| Reference mean | Mean TPM in the configured reference cohort. |
| Z-score | Signed standardized difference between the sample and reference cohort. The centered bar preserves direction as well as magnitude. |

The view presents the ingested values and does not recalculate the reference
cohort or z-score in the browser. The display applies the following visual
bands consistently:

| Z-score band | Display | Meaning |
| --- | --- | --- |
| `-2 < Z < 2` | Neutral gray | The value is within the displayed reference range. |
| `2 <= |Z| < 3` | Matte amber | The value has a moderate positive or negative deviation from the reference mean. |
| `Z >= 3` | Matte green | The value has a strong positive deviation from the reference mean. |
| `Z <= -3` | Matte red | The value has a strong negative deviation from the reference mean. |

Hovering or focusing the score bar shows the signed score, direction,
magnitude, and applicable band. These colors communicate statistical direction
and magnitude only; they are not a clinical classification and do not replace
assay-specific interpretation.

### Classification Tab

The classification tab follows the same WTS, ASPC, and ingested-resource gates
as expression, using the `CLASSIFICATION` analysis type and classification
resource. Classifier results are sorted by score from highest to lowest and
shown as bounded score bars. Scores between zero and one are rendered as a
percentage of the bar while retaining the original numeric value. The model
name and result semantics remain properties of the ingested classifier output;
Coyote4 does not reinterpret the class labels.

Targeted `panel-rna` assays cannot enable expression or classification through
the standard configuration vocabulary. This prevents an RNA fusion panel from
displaying WTS-only views merely because similarly named files are present.

### Translocations Tab

The translocations tab lists structural rearrangements.

| Column family | Data shown |
| --- | --- |
| Select | Checkbox for permitted bulk actions. |
| Info | Review flags and comments. |
| Gene 1 / Gene 2 | Genes linked to each breakpoint when available. |
| Positions | Breakpoint positions or BND positions. |
| Type | Structural variant type. |
| HGVS | Structural HGVS or notation when available. |
| SR / PR | Stored split-read and paired-read evidence for each available sample genotype. Zero counts are retained. |
| Panel | Matching panel/gene-list context. |
| Tier | Structural variant tier. |
| Filter flags | Caller-aware filter metadata from the structural finding. |
| Unlabeled detail column | Opens the structural finding detail page. False-positive and report-inclusion changes use the permitted bulk actions and detail controls. |

The translocation bulk-action menu supports tier assignment when
tiering is enabled, false-positive flags and explicit report selection.
Translocation tiering is enabled by default. Report inclusion accepts either an
allowed usable tier or the explicit report flag, subject to report filters and
review exclusions. Removing the report flag alone does not remove a tiered event.

### Coverage Tab

The coverage tab shows DNA sample quality coverage and gene-level coverage context. It appears when the sample's recorded ASPC revision enables `COVERAGE` and the DNA sample has a successfully ingested `cov` resource. Coverage is independent of both CNV calls and the CNV profile image.

Coverage uses the captured assay's covered genes, or all genes in the ingested
coverage data when no panel scope exists. The coverage page's own gene-list
selector can narrow this scope. An explicitly selected empty list shows no
measurements. SNV, CNV and fusion finding filters do not change coverage scope.

| Area | Information shown |
| --- | --- |
| Summary | Coverage thresholds, pass/warning/error counts, and overall coverage state. |
| Gene table | Gene symbol, HGNC context, exon/probe counts, low-coverage intervals, and threshold status. |
| Gene detail | Clicking a gene opens gene/probe/exon-level coverage information and links back to HGNC/gene context. |

The region table uses these column headings:

| Column | Data shown |
| --- | --- |
| Gene | Gene name; opens its coverage view. |
| Region | Named target interval. |
| Chrom | Chromosome. |
| Start | Interval start coordinate. |
| End | Interval end coordinate. |
| Coverage | Recorded coverage with threshold context. |
| Exon | Exon identifier when supplied. |

### Reports Tab

The reports tab builds and previews clinical report content from current filters and reportable findings.

| Area | Information shown |
| --- | --- |
| Preview controls | DNA/RNA selection, snapshot toggle, save report, and export/PDF actions where enabled. |
| Report preview | Rendered clinical report preview using the configured report format. |
| Small-variant snapshot | Gene, HGVS identity, tier, and reviewed report text. Somatic and germline rows retain their analysis intent. |
| CNV snapshot | Genes, genomic region, size, gain/loss type, ratio, and callers. |
| DNA fusion/translocation snapshot | Partner genes, breakpoint, HGVS, and selected structural consequence. |
| RNA fusion snapshot | Fusion (`GENE1::GENE2`), selected breakpoints, effect, spanning pairs/reads, classification, and latest visible reviewed annotation. |
| Biomarker snapshot | Biomarker name and the structured result included in the report. |
| PGx snapshot | Gene, pharmacogenomic result, and retained structured result details. |
| Report context | Collapsible technical context used for the report snapshot. |

The rendered RNA report uses the sample's recorded ASPC revision's `reporting.report_header`,
and `report_method`. Clinical rules supply the analysis description. Its result table contains `Fusion`
and `Klassificering`; the detailed section adds effect, breakpoints, spanning
reads, spanning pairs, longest anchor, classification, and reviewed comment.
Each snapshot section uses columns specific to its finding type. Only findings
selected by the corresponding report workflow are shown. For example, the RNA
fusion table consumes the RNA snapshot contract directly and does not fall
back to DNA small-variant fields. Missing canonical fusion fields therefore
surface as report contract errors instead of producing a partially populated
preview.

> **Warning: Temporary snapshot**
>
>
> The report preview is temporary until saved. When a report is saved, Coyote4 stores the report document and reported finding snapshots so future searches can reproduce exactly what was reported.
>

## Finding Detail Pages

Routes:

* `/findings/:id/snv/:varId`
* `/findings/:id/cnv/:varId`
* `/findings/:id/fusion/:varId`
* `/findings/:id/translocation/:varId`

Detail pages put the review decision, comments, and evidence around the finding.

| Card or table | Information shown |
| --- | --- |
| Header | Finding identity, sample link, caller badges, and high-value evidence badges. |
| Classification | Current tier and controls for changing classification. |
| Add comment or annotation | Markdown editor. Detail pages use an explicit preview button. |
| Sample comments | Comments attached to this sample/finding context. |
| Global annotations | Reusable annotations for the same biological finding across samples. Clicking an existing annotation can load it as a draft. |
| Identity | Compact shared summary of gene, transcript, HGVS, chromosome coordinate, variant class, and normalized HGNC context. Small variants include per-sample frequency as `VAF (alternate reads / total depth)`. Translocations include per-sample paired/split-read support and percentages. |
| Sample genotype | Stored small-variant genotype calls, such as `0/1` or `0/0`, by case/control sample. Missing calls display `-`; frequency and read depth appear in the identity summary. |
| RNA fusion identity | The same compact summary format includes spanning pairs, spanning reads and longest anchor from the selected fusion call. Alternative caller evidence remains in the fusion-call table. |
| Genotype/evidence | Case/control VAF, depth, read support, callers, and quality evidence. |
| Transcript consequences | Selected and alternative transcripts, transcript provenance badges, canonical-source status, cDNA/protein notation, consequence, exon/intron, impact, and the newest tier for the exact transcript in the current assay scope. Alternate rows can be promoted to the primary display transcript when the selected transcript better represents the clinical review. |
| Prediction cards | SIFT, PolyPhen, and other configured prediction signals. |
| PON evidence | Separate rows by PON tool/source. |
| Knowledgebase | Default-expanded, responsive source sections for COSMIC, CIViC, BRCA Exchange, IARC TP53, HPA, OncoKB, and ClinPGx evidence when applicable. One search filters all loaded sources. Tables show 10 rows initially and can reveal the complete returned response. Missing type-specific COSMIC products are identified as not configured rather than treated as negative evidence. |
| Seen in other samples | Other samples with the same genomic identity, with assay group, case VAF, and the newest tier resolved in each sample's assay scope. |

> **Info: Transcript selection**
>
>
> Small variant display selects NCBI MANE Plus Clinical first, followed by Ensembl MANE Plus Clinical, NCBI MANE Select, Ensembl MANE Select, VEP canonical protein-coding, the first protein-coding transcript, and finally the first available transcript. HGNC normalization uses HGNC ID when possible and resolves previous symbols or aliases to the same approved HGNC record. Manual transcript changes use the versioned `anno_vep` vault for the sample's VEP version and refresh the selected transcript in place.
>

The transcript table can show the following compact badges in the **Transcript**
column:

| Badge | Meaning |
| --- | --- |
| NCBI MANE+ | HGNC marks the RefSeq transcript as MANE Plus Clinical. |
| ENS MANE+ | HGNC/VEP identifies the Ensembl transcript as MANE Plus Clinical. |
| NCBI MANE | HGNC maps the transcript to RefSeq MANE Select. |
| ENS MANE | HGNC maps the transcript to Ensembl MANE Select. |
| VEP canonical | VEP marks the transcript as canonical. |

The **Canonical** column shows VEP canonical evidence directly from the VEP
CSQ payload.

Knowledgebase matches, gene-level context, table markers, and release visibility
are defined in [Knowledgebase Evidence](../reference/knowledgebases/evidence-sources.md).

## Tiered Variant Search

Route: `/variants/search`

This page searches classification/text annotations and reported findings across samples. It uses
the typed annotation and `reported_variants` contracts, so one result set can
contain small variants, CNVs, fusions, and translocations.

| Control or column | Information shown |
| --- | --- |
| Search mode | Finding identity, gene symbol, HGVSp, HGVSc, genomic, transcript, nomenclature, diagnosis, author, annotation text, or all fields. |
| Include annotation text | Includes stored annotation/report text in the search query. |
| Assays | Filters results by assay. |
| Tier cards | Current result count by tier. |
| Assay distribution | Tier count distribution by assay for the current search. |
| Tier | Clinical annotation tier, or the saved report tier for a snapshot result. |
| Type | Normalized analysis type: SNV, CNV, FUSION, or TRANSLOCATION. |
| Gene(s) | One gene for SNV/CNV findings or both partner genes for fusions and translocations. |
| Finding | Nomenclature-aware primary identity. Small variants prefer the matching HGVS field; CNVs, fusions, and translocations use their typed `variant` identity. |
| Nomenclature | `p`, `c`, `g`, `cn`, `f`, or `t`, identifying which annotation contract applies. |
| HGVSp, HGVSc, genomic, transcript | Small-variant identity fields. They remain empty where they are not applicable. |
| Assay | Assay or assay group. |
| Diagnosis | Diagnosis/diagnosis context. |
| Author | User who created the annotation/classification. |
| Annotation | Stored annotation text, merged with class context when applicable. |
| Samples | Accessible samples linked through saved report snapshots. |

Search combines shared annotations with saved finding snapshots. A snapshot’s `annotation_oid` or `annotation_text_oid` links an annotation to the report and sample. If the search shows an annotation without a recorded report link, its presence alone cannot establish that a sample used that tier.

## Gene Cohort Explorer

Route: `/variants/gene-cohort`

The Gene Cohort Explorer provides a gene-centered summary across DNA and RNA
samples the current user is permitted to access. It combines reported small
variants, CNVs, fusions, and translocations without replacing the tiered search.

| Area | Information shown |
| --- | --- |
| Gene identity | Resolved HGNC symbol and HGNC identifier. Previous symbols and aliases resolve to the approved symbol. |
| Include historical reports | Changes the numerator from the latest report to all saved report versions. Repeated occurrences of the same typed finding in the same sample are counted once. |
| Profiled samples | Ready samples in which the gene was eligible for at least one enabled finding type. |
| Finding prevalence | Samples whose reports contain a typed reported finding involving the gene, divided by profiled samples. |
| Cohort visual summary | Exportable plots for assay prevalence, tier composition, analysis-type composition, sex-stratified prevalence, and the ten most recurrent findings. |
| Assay prevalence | The same numerator and denominator grouped by ASP. |
| Tier distribution | Tier I-IV observations from the selected report scope after sample-and-finding deduplication. |
| Analysis types | Observation counts for SNV, CNV, fusion, and translocation findings. |
| Sex distribution | Prevalence grouped by the sample-level `sex` value. Missing values remain visible as **Not recorded**. |
| Recurrent findings | Distinct nomenclature-aware identities ordered by affected sample count. |
| Samples | Linked sample workspaces, assay context, sex, tiers, finding types, and reported finding labels. |
| Knowledgebase context | Available gene-level sources, Cancer Gene Census role and tier, somatic/germline scope, mutation types, and curated COSMIC hallmarks. |

Each cohort plot can be downloaded as PNG or SVG for presentation and review,
or as CSV for independent inspection of the plotted values. Export filenames
contain the normalized gene symbol and either `latest_reports` or
`historical_reports`, matching the selected report scope. The plots provide a
fast visual summary; the tables below them remain the detailed evidence view.

### Profiled-sample denominator

The denominator is derived per sample and enabled analysis type. A selected
SNV, CNV, or fusion/translocation ISGL defines that type's gene scope. If no
type-specific ISGL is selected, the active ASP `covered_genes` list is used. An
ASP with an empty covered-gene scope contributes no eligible genes. Samples
outside the user's assay or environment access are excluded.

The numerator is read from the `reported_variants` collection. It counts each
eligible sample once when that sample has a Tier I-IV reported finding whose
`gene`, `genes`, `gene1`, or `gene2` field matches the resolved gene. In the
default view, the finding must belong to the report identified by the sample's
`latest_report_id`. The `samples` collection supplies that report reference,
the sample's ASP and environment, access scope, readiness, sex, and effective
gene-filter context. ASP and ISGL documents are then used to determine whether
the gene was profiled. A profiled sample without a saved report remains in the
denominator and contributes nothing to the numerator.

The cohort query reads the snapshot's explicit top-level identity and report
context fields. It does not inspect a generic nested finding payload. Access
and assay scope are established from the eligible sample set before snapshot
lookup. The latest-report view then selects findings by exact `report_oid`;
the historical view selects them by the eligible `sample_oid` and sample name.
This prevents a valid historical snapshot from being excluded because a
duplicated assay label is absent or differs from the sample's current metadata.

Selecting **Include historical reports** queries all saved report versions for
the same eligible and access-controlled sample cohort. A finding reported in
several versions of one sample report contributes one observation, not one per
report. Deduplication uses analysis type, nomenclature-aware identity, and
involved genes. The newest occurrence supplies the tier shown in summaries. A
finding removed from the latest report appears only in the historical view.
The profiled-sample denominator does not change.

The request uses one projected sample query followed by set-based ASP, ISGL,
and reported-finding queries. Compound indexes cover the ready sample scope and
the gene/report/tier lookup, so the service does not issue one query per
sample. Reported observations and returned sample details are bounded. The page
shows a truncation warning if either response limit is reached; figures from a
truncated result must not be used as complete cohort statistics.

> **Important: Clinical interpretation**
>
>
> This value is an application cohort prevalence, not population incidence.
> It depends on access scope, available samples, applied gene lists, assay
> coverage, and saved clinical reports. Compare assay and sex groups only when
> their sample counts and selection context are suitable for that comparison.
>

## Reports Page And Saved Reports

Routes:

* `/reports`
* `/samples/:id/reports/:reportId`

The global Reports page is a read-only library. Reports are created only from
the **Reports** area of a sample workspace, where the active sample,
configuration, comments, and findings are available for clinical review. The
global page cannot preview or create a new report.

The library is newest first, paginated, searchable, and restricted by the
current user's assay and environment access. Each row identifies the report
number, linked sample, assay context, author, creation time, and finding counts
grouped by analysis type. The source filename is secondary metadata under the
report number and is truncated so long generated names do not displace clinical
columns. Selecting a row opens the saved report together with the
immutable `reported_variants` rows captured when that report was created.
These rows can contain SNVs, CNVs, fusions, and translocations according to the
report snapshot. The rendered HTML and downloadable artifact come from the
corresponding document in `reports`; no current sample filtering or report
generation is performed while viewing it.

| Source | Information used |
| --- | --- |
| `reports` | Report ID, sample link, ASP/diagnosis/environment, author, creation time, artifact paths, ASPC/filter snapshots, and reporting-rule provenance. |
| `reported_variants` | Immutable typed findings linked by `report_oid`, including analysis type, nomenclature-aware identity, genes, tier, and report-time text. |
| `samples` | Access-controlled sample lookup used when opening the report under its owning sample. |

## Assay Catalog

Route: `/public/catalog`

The catalog reads reviewed service and gene-scope snapshots from the current
publication. Later edits to assays, configurations or gene lists do not change
that publication. Current HGNC metadata enriches the gene table without expanding
its published scope. Authors manage presentation content and source links in
**Administration > Assay Catalog**; publication validates active resources,
production configuration, supported analyses and eligible gene lists.

| Area | Information shown |
| --- | --- |
| Navigation tree | DNA/RNA → sequencing method → biological group → diagnosis. |
| Introduction and DNA/RNA overviews | Explanatory text and available methods. |
| Service information | Selected level's heading, description and public wording; private configuration references are excluded. |
| Price and TAT | Published pricing and turnaround badges, labelled by service when values differ. |
| Sample types and modes | Published input-material and sample-mode badges. |
| Genes | Unique genes in the published scope, plus the captured assay coverage count when available. |
| Available analyses | Reviewed analyses supported by the assay and production configuration. |
| Platform/read length | Captured platform, read length and read mode when available. |
| Reporting | Published report deliverables. |
| Clinical indications | Indication badges or text. |
| Limitations/public notes | User-facing explanatory notes. |
| Gene table | HGNC symbol, gene name, HGNC ID, chromosome, locus and one selected reference transcript. Analysis tabs separate the published scopes. |

**Compare assays** opens `/public/catalog/compare`. Choose up to three reviewed
assay/diagnosis services; selecting at least two displays their service facts side
by side. See [catalog authoring and publication](../administration/public-assay-catalog.md)
for source eligibility, inheritance and frozen gene scopes.

## Assay Catalog Matrix

Route: `/public/matrix`

The matrix shows frozen published gene coverage across assay/diagnosis columns.

| Header row | Meaning |
| --- | --- |
| Row 1 | Molecular modality. |
| Row 2 | Biological group. |
| Row 3 | Assay, spanning its adjacent diagnosis columns. |
| Row 4 | Diagnosis. Tooltips and accessible labels include assay, analysis and gene-list names. |
| Body rows | One row per gene. A tick means the gene is present in that catalog column; `-` means absent. |

Select one analysis in **Gene list type** (SNV, CNV, fusion, or another available
type) to display its matrix. SNV is selected initially when available; otherwise the first available
analysis is selected. Column headings show diagnoses; gene-list names and analysis
types are available in their tooltips. Submitting a gene search preserves the
selected analysis and clears the other column filters.

Other filters include modality, section, assay, diagnosis, and gene list. Gene search
returns focused rows; otherwise the matrix is paged to keep loading fast.

## Gene Pages

Routes:

* `/public/gene/:geneId/info`

Gene pages present HGNC-centered gene context.

| Section | Information shown |
| --- | --- |
| Identity | Approved symbol, HGNC ID, gene name, status, locus, aliases, and previous symbols. |
| Transcript context | MANE Clinical Plus, MANE Select, Ensembl/RefSeq transcript information when available. |
| Catalog membership | Assays, diagnoses, and gene lists that include the gene. |
| Knowledgebase context | Available source families, OncoKB and ClinPGx context, COSMIC Cancer Gene Census role and tier, somatic/germline scope, mutation types, and hallmarks. Finding-specific evidence remains on finding detail pages. |

## Admin Pages

Routes:

* `/admin`
* `/admin/asp`, `/admin/aspc`, `/admin/genelists`
* `/admin/users`, `/admin/roles`, `/admin/permissions`, `/admin/samples`
* `/admin/audit`
* `/admin/controls`
* `/admin/ingest`
* `/admin/ui-routes`

Each resource has explicit list, `/create`, `/:id/view`, and `/:id/edit` routes.
Assay creation at `/admin/asp/create` opens the assay editor. Sample
creation is handled through ingestion, not the admin document editor. Unknown
admin resource URLs show the not-found page.

Administrative lists use one **Installed by** column for record provenance.
A shield icon identifies system-installed records; its accessible label and
tooltip explain the symbol. Custom records show the recorded creator's username
or email. Missing creator information appears as **Unknown**, not the current user
or last editor. CSV exports use **System** in place of the icon.

This column combines the display of `system_managed` and `created_by`; it does not
rename database fields. The system-management flag still controls protected
operations. Active status, update timestamps, audit actors, and approval identities
remain separate because they describe different properties or events.

Normal administration workflows use typed forms generated from explicit contracts. Admin Samples is the deliberate exception: users with global sample-edit permission can inspect or edit the complete sample document in a JSON editor. The editor checks JSON syntax continuously, while the API validates the document against the persisted sample contract before replacing it.

| Page | Information shown |
| --- | --- |
| Admin home | Available admin resources and operational shortcuts. |
| Resource list | One search field, row count, informative columns, human updated dates, status badges, and view/edit/actions. |
| View page | Same structure as edit page, but read-only. |
| Create/edit page | Field-specific form controls, constants-backed select options, grouped permissions, and validation messages. |
| Admin sample view/edit | Read-only or editable formatted JSON, live syntax status, formatting and reset controls, and server-side sample-contract validation. The route controls Mongo identity even if `_id` is changed in the editor. |
| Audit events | Actor, event type, resource, method/path, severity, outcome, created time, request ID, and details. |
| Application controls | Master background execution, complete sample-ingestion, generic collection-write, maintenance, application-module, and retention controls; observed worker/task/queue/schedule/module state; and the explicit HGNC-backed public OncoKB refresh. |
| Ingest workspace | Watch-folder configuration, ingest task state, and manual ingest controls. |

### Admin Badge Families

| Badge | Meaning |
| --- | --- |
| Role badges | Configured role colors for admin, developer, tester, manager, user, intern, viewer, and external roles. |
| Auth type | `local` and `ldap` badges; a user can have multiple auth types. |
| Active state | Active/inactive status. |
| Assay category | DNA/RNA and other configured categories. |
| Assay group/family/platform | Constants-backed assay group, family, sequencing platform, and read-mode badges. |
| Permission group | Compact permission labels grouped by domain; hover shows the exact permission key such as `sample:edit:global`. |

> **Caution: Governance changes**
>
>
> Clinical configuration resources such as ASP, ASPC, and ISGL follow append-only/versioned governance rules. User, role, and permission records are edited through audited updates rather than raw document mutation.
>

### Application control behavior

The controls page separates configured permission from observed runtime fact.
Task switches answer whether new work is allowed. Runtime cards show whether
workers are online, what queues they consume, what is active or waiting, and
which task families and modules are effectively enabled.

Module switches govern DNA analysis, RNA analysis, reports, tiered variant
search, knowledgebases, ingest workspace, and assay catalog. Disabled module
navigation is omitted, direct UI routes show an unavailable panel, and direct
API calls receive HTTP `503`. Audit remains visible according to
`audit_log:view`; it is not a module switch.

## Notifications

Route: `/notifications`

The page combines two sources without crossing account boundaries:

- durable notifications addressed to the authenticated username, including
  application broadcasts and security notices
- recent action feedback generated in the current browser, stored under a
  username-specific browser key

The API derives the durable inbox owner from the authenticated session. It does
not accept a username query parameter. Signing in as another account in the same
browser therefore loads a different local history and a different server inbox.
Errors are translated into user-facing messages where possible instead of
exposing raw stack traces or generic `500` text.

| Field | Meaning |
| --- | --- |
| Severity | Info, success, warning, or error. |
| Category | Application, feature, maintenance, security, or warning. |
| Title | Human-readable action summary. |
| Message | Useful next-step-oriented explanation. |
| Context | Sample, variant, report, ASP, or admin resource when applicable. |
| Time | Human relative timestamp with full date available. |

**Mark as read** and **Mark as unread** update only your account's read state.
Reading or opening a message leaves it in the tray. **Close** hides one message;
**Clear** hides all currently listed messages, including broadcasts, for your
current browser-tab session. Hidden items stay hidden across refreshes in that
session and return in a new session if still active. Neither action withdraws a
message for other users. Signing out clears local session history. Server retention,
explicit broadcast expiry and sender withdrawal still determine message visibility.

Shared assay, ISGL, diagnosis and knowledgebase activity appears for everyone.
Saved-report notifications go to matching sample-group members with the required
assay/environment scope. Older inbox pages are loaded automatically; reading a
message or receiving a new one does not evict another visible message.

### Broadcast notifications

Route: `/admin/notifications`

Users with `notification.broadcast:create` can publish a message to every
active account, all active accounts assigned one of the selected roles, or an
explicit selection of active usernames. Role selections display active-recipient
counts and are resolved to concrete usernames at send time. The form requires a
category, severity, title, message, and recipient mode. A confirmation dialog
shows the intended audience before publication. Broadcast creation is recorded
in the audit log; reading and dismissing ordinary inbox items are personal UI
state and are not clinical audit events.

## Account profile and administration boundaries

Route: `/profile` for self service; `/admin/users` for delegated administration.

The profile page allows the current user to maintain first name, last name,
full name, and job title. Identity, access, and authentication fields are shown
read-only. Password changes use the dedicated password workflow.

`user:edit` allows a delegated account manager to maintain non-password account
fields. Password values are never accepted by the general user edit endpoint.
Only a superuser may grant or remove the `superuser` role, disable a superuser,
or delete a superuser account.

## Profile And Static Pages

| Route | Purpose |
| --- | --- |
| `/profile` | Shows account identity, roles, auth types, scopes, editable profile settings, and password controls when local auth is enabled. |
| `/about` | Product, application version, installed Coyote Core version, database names, software versions, reference versions, support summary, and operational links. Coyote Core values come from installed distribution metadata; an absent package is shown as not installed. |
| `/contact` | Public contact, service hours, support roles, address, and configured center links from the contact TOML file. |
| External license link | License and usage terms from the configured codebase link. |
