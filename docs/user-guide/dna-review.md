# DNA clinical review

The DNA review workspace is the main clinical area for reviewing sample findings, assigning tiers, writing comments, and preparing report previews. The page is driven by the sample ASPC, so only analyses enabled for that sample's assay, diagnosis, and environment are shown.

> **Info: Detailed UI reference**
>
>
> This guide explains the DNA review workflow. For a complete page-by-page table and badge dictionary, see the [UI Page and Table Reference](pages-and-table-columns.md).
>

## Review Workspace

The sample detail page is organized around a persistent sample header and a selectable analysis layout. **Classic** places the enabled finding tables on one Findings page so SNVs, CNVs, and structural findings can be compared without changing tabs. **Modern** gives each enabled analysis its own tab. The choice applies to both DNA and RNA samples and is retained with the user's account.

| Area | Purpose |
| --- | --- |
| Sample header | Shows sample name, assay, profile, ingest status, and available biomarker badges. |
| Overview | Shows sample settings, case/control context, files/QC, biomarkers, and gene settings. |
| Findings | Combined presentation of enabled clinical finding sections when Classic is selected. |
| Small Variants | SNV/indel table with filtering, tiering, bulk actions, and detail links. Shown as a separate tab in Modern. |
| CNVs | Copy-number event table and CNV detail workflow. |
| Fusions | Fusion finding table and fusion detail workflow. |
| Translocations | Structural rearrangement table and detail workflow. |
| Coverage | Gene, exon, and probe coverage context. |
| Reports | Temporary report preview and save/export workflow. |

In Classic, **Jump to** moves directly to a finding section. Use **Filters** beside the table heading to open its group in the shared sidebar. Expand other groups to review their settings together. **Apply** saves that group. **Reset all sample filters** restores the sample’s assay defaults after confirmation.

## Small Variants

![Synthetic somatic SNVs in the Modern layout.](../assets/screenshots/small-variants.png)

1. Check the **SNV** entry under **Gene Panel(s)**. The adjacent CNV entry applies to a
   separate analysis. Use **View genes** to inspect the selected lists.
2. Expand the filters on the right to review the active thresholds. Use the search
   box above the table to find a gene or HGVS description within the results.
3. Select the arrow at the end of a row to open the [variant details](#variant-detail).
   Scroll horizontally if needed. The gene link opens **Tiered Variant Search**.

The Small Variants table shows SNVs and indels in descending order of case allele frequency (AF). Equal values are ordered by the displayed gene A–Z, ignoring case, then by record ID. A measured zero precedes an unavailable case AF. Within an AF group, rows without a gene follow the named genes. The order applies across the full filtered result, including when you load more rows.

SNV CSV exports show case and control evidence as allele percentage followed by
variant reads / total depth. Each unavailable measurement appears as `-`; available
measurements, including zero, are retained even when another field is missing.

ASPC `snv_filter_mode` defaults to `shared`: all SNVs use one normal filter
profile and its published policy. `independent` retains separate configured
somatic and germline flows. No germline rules are injected into somatic selection.
Review intent does not establish biological origin.

Small variants, CNVs and translocations open in **All**, loading up to 250 matches at a time. Scroll or choose **Load more** for the next batch. Choosing a numbered page size changes only that findings table.

| Column | Meaning |
| --- | --- |
| Select | Checkbox used for bulk actions. |
| Info | Review and evidence status. This can include false-positive, blacklist, irrelevant, interesting, comment, `OKB`, `Rx`, `PGx`, and `CGC` markers. |
| Gene | The displayed gene symbol from the selected consequence. HGNC normalization can add an info marker when a previous symbol or alias resolved to the approved HGNC record. |
| HGVS | HGVSc and HGVSp for the selected transcript. Long values are expandable. |
| Exon | Selected transcript exon value. |
| Intron | Selected transcript intron value. |
| Type | Compact variant class such as `SNV`, `DEL`, `INS`, `INDEL`, or `SUB`. |
| Indel Size | Indel length when supplied; `-` when unavailable. |
| Consequence | VEP consequence badges. Hover shows VEP metadata and impact. |
| PopFreq (%) | Public population frequency as a percentage, displayed with up to six decimal places. A recorded zero is shown as `0`; unavailable values are shown as `-`. |
| HS | Hotspot metadata attached to the variant. Hover shows the available source and identifiers. When several COSMIC identifiers occur for one source, the latest identifier is shown. The same marker appears on the variant detail page. |
| Tier | Current clinical tier. Clicking an assigned tier opens reported-variant context when available. |
| Chr:Pos | Neutral chromosome coordinate link for IGV. |
| Flags | Configured filter flag badges from the VCF `FILTER` field. |
| Case % | Case VAF percentage followed by alternate/total read depth `(VD/DP)`. The sample header shows the case and control identifiers. |
| Control % | Control VAF percentage and depth. Hidden for unpaired samples. |
| Unlabeled detail column | Opens the variant detail page. |

### Status And Knowledgebase Markers

| Marker | Meaning |
| --- | --- |
| False-positive icon | Finding is marked as false positive and the row is visually de-emphasized. |
| Blacklist icon | Finding matches a known technical artifact unless overridden. |
| Irrelevant icon | Finding is marked irrelevant for this review. |
| Interesting icon | Finding is marked for additional attention. |
| Comment icon | Comments or annotations exist. |
| `OKB` | Gene exists in the local public OncoKB cancer gene cache. |
| `Rx` | Historical local OncoKB actionable evidence exists. |
| `PGx` | Gene exists in the ClinPGx public gene cache. |
| `CGC` | At least one displayed gene exists in the installed COSMIC Cancer Gene Census. |

> **Warning: Knowledgebase evidence**
>
>
> Public OncoKB access excludes therapeutic data. The `Rx` badge is based on historical local actionable evidence, while the public OncoKB API card can be fetched from the detail page for current public summaries.
>

### Bulk Actions

Bulk actions operate on selected rows and are sent as one request.

| Action family | Examples |
| --- | --- |
| Classification | Set Tier 1, 2, 3, or 4; remove a tier. |
| Review state | Mark/unmark false positive, irrelevant, or interesting. |
| Blacklist state | Add blacklist, override blacklist, or clear blacklist override. |

Successful actions update the table in place and create audit/notification context. Failure notifications should explain the clinical resource and action that failed.

For Tier I, II or III, **Include automatic text** can add a matching published
annotation template. Select **Preview annotation text**, review each result, then
confirm. Findings without a matching template receive the tier without generated
text. Leave the option unchecked to save classifications alone. A changed rule
publication requires a fresh preview. See [bulk annotation templates](../reference/clinical-reporting-rules.md#bulk-annotation-templates).

Every bulk action opens a confirmation dialog that identifies the selected
operation and the number of affected findings. The mutation is sent only after
explicit confirmation.

## Variant Detail

![Evidence and annotation controls for a synthetic small variant.](../assets/screenshots/variant-evidence.png)

1. Confirm the gene, transcript, position and HGVS values under **Variant Identity**.
2. Compare the case **VAF** with the case and control read counts at the foot of
   the card. Control evidence is available for paired samples.
3. Leave **Global annotation** unchecked for a comment on this sample's finding.
   Select it only when you intend to create an annotation shared across matching findings.

| Card/table | Information |
| --- | --- |
| Header | Gene, HGVS, sample link, caller badges, coordinate, and high-level status. |
| Classification | Current tier and tier-changing controls. |
| Add comment or annotation | Markdown editor with explicit preview. |
| Sample comments | The newest visible sample comment opens first. Use the arrows to read older or newer entries. Long entries scroll inside the card. |
| Global annotations | Reusable annotations for the same finding across samples. Each annotation has its own entry in the global carousel. Click its text to use it as a draft. |
| Variant identity | Coordinate, class, transcript, HGVS, gene/HGNC context, selected consequence, exon and intron. VAF shows the case allele frequency here and in the header. |
| Genotype/evidence | Case/control VAF, depth, and caller evidence. |
| Transcript consequences | The selected transcript appears first. Each transcript shows consequence, impact and the newest tier for the exact transcript in the current assay scope. RefSeq and Ensembl MANE badges identify matches to the current HGNC reference. |
| Prediction and clinical signals | SIFT and PolyPhen display the prediction class in a badge and its recorded numeric score below. Population frequencies appear alongside external identifiers. |
| PON evidence | Each tool has a row with the detection count and up to 20 recent frequencies. Each frequency badge is a percentage. |
| Knowledgebase | Search across database sections or expand a source to inspect its evidence. COSMIC tables appear one below the other. Release badges name their product or product family. Open **Installed products** for individual releases. The sample annotation version comes from the sample record. HPA opens in **Chord** view, which uses ribbon width and a color scale from zero to the selected transcript’s highest tissue expression. Hover over a ribbon for the tissue and exact value, or click it to select that tissue. **Dot density** shows the distribution across transcripts and highlights one transcript with a line. Both plots open with transcript values for the selected tissue expanded. Longer tables support search by transcript ID. |
| Seen in other samples | The 10 newest accessible samples with the same genomic finding, ordered by date added. **Show more** expands the list to at most 25. Each row includes the assay group, case VAF and tier in that sample’s scope. |

## CNVs, Fusions, And Translocations

These tabs use the same review model as small variants: status/evidence badges, core biological identity, supporting evidence, tier, and detail link.

| Tab | Primary review information |
| --- | --- |
| CNVs | Genes, region, gain/loss/effect, size, copy-number metrics, tier, and CNV detail context. |
| Fusions | Fusion partners, breakpoints, read support, callers, tier, and fusion detail context. |
| Translocations | Partner genes, breakpoints, structural type, HGVS/notation, panel context, tier, and translocation detail context. |

The findings workspace gets result counts from each filtered table. The sample
`edit-context` API includes aggregate statistics by default. Clients that only
need workspace settings can skip the count queries with `?include_counts=false`.

Small-variant details show the finding, its classification, comments and transcripts first.
Knowledgebases and **Seen In Other Samples** load independently. A failed lookup can be
retried in its section. API clients can request each section at `/review`, `/knowledge`
or `/occurrences` under the small-variant detail URL. The detail URL itself returns
the complete response.

The CNV detail page loads COSMIC evidence separately. You can review the CNV, comments,
classification and overlapping genes while the evidence loads. If the lookup fails,
select **Retry** in Knowledgebases. API clients receive COSMIC evidence with the CNV
by default. To load it separately, request the CNV with `?include_cosmic=false`
and use `GET /api/v1/samples/{sample_id}/cnvs/{cnv_id}/cosmic` for the evidence.

### Select a translocation transcript combination

Open the finding's **Transcript Combinations** table to compare the two partners'
genes and transcripts. MANE badges identify matches to the HGNC reference;
a missing badge does not establish a match.

With `translocation:manage` permission, select a SnpEff combination as the finding's
display and reporting anchor. The selected row appears first; all alternatives
remain stored in `INFO.ANN`. The selection source becomes `manual_override`.
Existing saved reports keep their snapshots. If another user changed the finding,
reload it before selecting again.

## Coverage

Coverage review shows whether the sample has adequate coverage for the configured assay and gene lists.

| Area | Information |
| --- | --- |
| Summary | Warning/error cutoffs and aggregate coverage state. |
| Gene coverage | Gene-level coverage, low-coverage intervals, exon/probe context, and pass/warning/error state. |
| Gene links | Gene rows link to richer gene/probe/exon views when available. |

## Reports

The Reports tab previews clinical report output from the current filter state and reportable findings.

| Step | Meaning |
| --- | --- |
| Build preview | Uses current filters and configured report sections to create a temporary report preview. |
| Review rendered report | Shows the formatted report body before saving. |
| Save report | Stores the report, filter snapshot, ASPC identifier, and reported finding snapshots. |
| Export/PDF | Produces report output for downstream clinical use when enabled. |

Saved reports retain finding, filter and configuration snapshots for historical
review and cross-sample searches. Later changes to source findings do not update
these snapshots.
