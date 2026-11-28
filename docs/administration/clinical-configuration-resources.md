# Clinical configuration resources

Centers define groups, assays, diagnoses, gene lists and clinical rules. The
application defines the analysis workflows these resources can use. A new group
or assay can reuse supported analyses; a new analysis requires implementation.
See [supported application capabilities](supported-capabilities.md) for the matrix
and configuration boundaries.

![Assay resources and governed publication](../assets/diagrams/assay-configuration-relationships.svg)

## Resource responsibilities

| Resource | Defines | Requires | Used by |
| --- | --- | --- | --- |
| Assay group | Center grouping and availability, with an access-scope identifier | Registered stable identifier and active status for new operations | ASP selection, configuration availability, eligible gene lists and user scope. |
| Assay / ASP | Assay design, group, DNA/RNA category, family, physical covered genes, sequencing settings and file policy | Active registered group | Ingest validation, analysis eligibility, configurations and sample identity. |
| Shared diagnosis definition | Reusable named clinical scope | Stable identifier and active definition | Assay associations, configuration and reporting scope selectors. |
| Assay–diagnosis association | Availability of one named scope for one assay | Shared definition and an assay identifier | Named-scope selection for that assay. Both definition and association must be active for new configuration. |
| Assay configuration / ASPC | Analysis/intents, filter defaults and report settings for an assay, scope and environment | ASP, valid scope and eligible selected lists; reporting rules are optional | Initial sample filters, enabled analyses, report configuration and revision traceability. |
| Gene list / ISGL | Analysis-specific in-silico gene selection | Valid list type, genes and eligible assay/group bindings; applicable diagnosis scopes | Optional filter defaults and sample review choices. |
| Clinical reporting rule set | Tested, reviewed report logic and wording for an assay/scope/analyte/language | Registered compatible assay and valid scope for rule submission and independent publication workflow | Report evaluation and compatibility of reporting configurations. |
| Public assay catalog | Public descriptions and presentation of operational offerings | Available operational resources and its own approval/publication workflow | Public catalog pages; not clinical filtering or sample access. |
| User, role, permission and scope | Who may perform an action and which clinical records they may access | Identity baseline, active accounts, suitable grants and scope assignments | All administrative and clinical workflows. |
| Sample | One ingested case's identity, evidence availability, saved filters and configuration lineage | Available assay/group, resolvable active ASPC, valid manifest and required inputs | Clinical review, findings, annotations and reports. |

## Assay identity and input policy

An ASP establishes what the pipeline is expected to deliver. `expected_files`
controls the available analysis choices; `required_files` selects inputs whose
absence rejects ingestion. An expected-but-not-required input may be absent,
in which case the sample records missing evidence. It is not an empty result set.

ASP physical coverage and ISGL selection serve different purposes. Physical
coverage describes the assay design and provides a default gene scope. ISGLs
select an analysis-specific subset for review. Neither a diagnosis name nor a
report-rule name supplies the genes automatically.

## Base, named scopes and environments

Base is the implicit default scope. Never create a `base` diagnosis document or
association. Named definitions are shared; their associations and ASPCs are
assay-specific. Reusing the same diagnosis across two assays does not share their
thresholds, report language or configuration revision.

One active ASPC serves an `(asp_id, diagnosis_id, environment)` combination.
Install the combinations used at your center on **Assay configurations**.

Numeric filter fields retain decimal zeros while you type, so `0.0` can be
continued to `0.005`. Saved thresholds are numbers. Arrow controls use the
field's configured increment; integer fields use whole-number increments.

Reporting controls show reportable tiers only for selected report sections.
Unchecking a section preserves its tier settings for reuse if selected again.
Read-only configuration views display saved selections even if current editing
options have changed. Reporting settings belong to the ASPC for a diagnosis and
environment; the assay view links to **Assay Configurations** to inspect them.

Ingest and sample configuration resolution first look for the requested named
scope and then may fall back to Base in the **same environment** if both the definition and its assay association are active. Resolution records
the requested/resolved scope and a warning when that fallback is used. A development
ASPC does not substitute for a production ASPC. Each configuration is validated when saved.

The sample's `current_aspc_id` references one exact configuration revision.
That release captures the assay revision, biological group, category, family,
enabled analyses, intents and reference genome. The resolver derives context
from these captured resources; it does not use the latest assay definition.
The sample stores its requested diagnosis and effective filters. Comparing that
diagnosis with the release diagnosis determines the Base warning. Applying a
different release is an explicit, audited sample operation.

## Gene lists and analysis types

Standard ISGL types are `snv`, `cnv`, `fusion`, `expression` and `pgx` in the
bundled vocabulary. Corresponding `adhoc_*` types represent ad-hoc list choices;
they do not create additional finding types. Keep list type and eligible assay/
group bindings consistent with the intended filter. The typed form also validates
the list's diagnosis scopes against the associated assays/diagnoses.

An active list is offered only when it is eligible for the selected assay or group
and analysis. Selecting it narrows that analysis; selecting an SNV list does not
implicitly filter CNVs or fusions. Creating a list alone does not select it for
an ASPC or overwrite an existing sample's filters.

Lists are optional unless referenced by configured filters. With no selected ISGL
or ad-hoc genes, applicable gene queries use the assay's eligible genes. An empty
resolved scope selects no findings. Other evidence, policy and review filters
still apply.

## Reporting rules and query policy

Clinical reporting rules are governed database releases. They select report content
and wording; separate [query rules](query-rules.md) govern finding retrieval and
exceptions. `filter_flag_metadata.yaml`
only controls flag presentation.

Reporting resolution uses assay, diagnosis, analyte and language. It prefers an
exact published scope and can use the assay's published Base scope when no exact
published release exists. A rule must declare each configured report analysis.
Draft and unapproved content does not satisfy a published-release lookup.

Individual ASPC creation and editing are independent of rule publication.
Each report preview resolves the current published rules and validates their
compatibility with the configured report sections. Missing rules produce a warning
and omit automatic summary text; the report remains available. Ambiguous, invalid,
or incompatible selected publications still fail validation rather than silently
falling back or inventing wording. None of these outcomes requires copying rule
content into the ASPC.

## Access and historical records

Action permissions and clinical access scopes are separate. A user needs both the
relevant action grant and access to the assay/group/environment. Registering an
assay or group does not grant access to every user. Independent review requirements
also apply even when a user has broad administrative permissions.

New samples receive the active ASPC revision and its initial filters. If that
revision or its eligibility changes while files are being parsed, ingestion stops
before saving the bundle. Retry after checking the active configuration.

An existing sample opens with its recorded revision, including when a newer
revision uses a different reference assembly. Review and apply a compatible
revision from Sample Settings or the filters sidebar. For a migrated sample
without a recorded revision, the first preview shows the filters saved on the
sample. Saved reports retain the evidence captured when they were created.

Gene-list and ad hoc gene edits use the same editing lock as the sample filters.
If another reviewer is editing those filters, retry after they close the editor.

## Missing prerequisites and their effects

| Missing or unavailable resource | Effect | Resolution |
| --- | --- | --- |
| Registered active group | New assay configuration and new ingest are blocked. Existing records remain accessible under their permissions. | Register or activate the intended group; do not change historical IDs to bypass it. |
| Operational ASP | An ASPC cannot be created for the missing assay. | Install the ASP on the Assays page. |
| Named diagnosis definition or active association | Named scope is unavailable for new configuration. | Register/reuse the definition and select it; use association administration for an existing assay. Base needs neither. |
| Unselected ISGL | No missing-list error solely because no list exists. | Confirm the ASP fallback gene scope is intended, or create/select the needed list. |
| Selected ISGL missing, inactive or incompatible | ASPC validation rejects that selection; it cannot supply the intended default scope. | Select an eligible active list of the correct analysis type. |
| Compatible published rule | Missing publication produces a warning and no automatic summary; ASPC authoring and report rendering remain available. Existing invalid or incompatible publications still fail validation. | Publish reviewed wording for the intended scope when automatic text is needed; do not invent wording to suppress the warning. |
| Runtime ASPC for a requested named scope | Exact diagnosis takes priority, then Base within the same assay and environment, with a recorded warning. Without either configuration, ingest fails. | Create a named configuration when the diagnosis needs specific settings. |
| Stored ASPC revision referenced by an existing sample | Analysis/report views cannot resolve its recorded configuration. | Restore the revision or use the explicit supported configuration-update workflow. |
| ASP file declaration or compatible analysis choice | The analysis is unavailable in the ASPC editor; report sections cannot enable it independently. | Review the pipeline/file contract and supported assay-family capabilities. |
| Required ingest file | Ingest is rejected. | Supply the validated required input; do not weaken the requirement merely to admit an incomplete sample. |
| Expected but optional input | Ingest may proceed with a missing-evidence state; that resource is unavailable for review. | Supply the input when available or follow the approved incomplete-evidence workflow. |
| Public catalog release | No published catalog offering for the assay. Clinical use does not depend on catalog publication. | Publish catalog content if public presentation is required. |
| Optional external knowledgebase | Its enrichment is unavailable; it does not create the assay or its evidence. | Load/configure the relevant reference release when required. HGNC/VEP prerequisites still apply to workflows using their validation/metadata. |

## Related procedures

- [Add and activate an assay](install-assay-resources.md)
- [Shared diagnoses and assay associations](assay-diagnoses.md)
- [Analysis and reporting availability](assay-analysis-availability.md)
- [Plan changes to existing configuration](planning-configuration-changes.md)
- [Clinical rule authoring and publication](../reference/clinical-reporting-rules.md)
