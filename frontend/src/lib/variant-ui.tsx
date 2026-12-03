// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { icon } from "@/lib/assets"
import { useState, type ReactNode } from "react"
import { TooltipSurface } from "@/components/ui/app-tooltip"
import { tooltipEventPosition, type TooltipPosition } from "@/components/ui/app-tooltip-meta"
import {
  clinicalBadgeClassName,
  consequenceBadgeClassName,
  TableBadge,
  tierBadgeClassName,
} from "@/components/ui/table-badge"
import {
  badgeSeverityClass,
  tooltipSeverityClass,
  VariantTooltipBadge,
} from "@/lib/variant-badge-primitives"
import { cn } from "@/lib/utils"
import { clinpgxGeneUrl, cosmicSearchUrl, oncokbGeneUrl } from "@/lib/external-links"
import { filterFlags, normalizedCallerList } from "@/lib/variant-helpers"
import { TIER_LABELS } from "@/lib/variant-ui-meta"

export type FilterFlagMetadata = {
  exact?: Record<string, FilterFlagMeta>
  prefixes?: Record<string, FilterFlagMeta>
  terms?: Record<string, FilterFlagMeta>
  callers?: Record<string, Record<string, FilterFlagGroups>>
  caller_options?: Record<string, string[]>
}

type FilterFlagGroups = Pick<FilterFlagMetadata, "exact" | "prefixes" | "terms">

type FilterFlagMeta = {
  label?: string
  severity?: "pass" | "warn" | "fail" | "info" | "neutral" | string
  description?: string
  hidden?: boolean
}

const tierMeta: Record<number, { roman: string; short: string; description: string; severity: string }> = {
  1: { ...TIER_LABELS[1], severity: "fail" },
  2: { ...TIER_LABELS[2], severity: "warn" },
  3: { ...TIER_LABELS[3], severity: "info" },
  4: { ...TIER_LABELS[4], severity: "pass" },
}

export function FallbackTierBadge({ candidates = [] }: { candidates?: Array<{ class?: number; match_level?: string; fallback_eligible?: boolean; asp_group?: string; diagnosis_id?: string }> }) {
  const candidate = candidates.find((item) => item.fallback_eligible)
    ?? candidates.find((item) => ["same_group", "parent_group"].includes(item.match_level || ""))
  if (!candidate) return <TierBadge tier={999} />
  return <span className="inline-flex items-center gap-1" title={`Tier from ${candidate.asp_group} / ${candidate.diagnosis_id}. Confirmation required before reporting.`} aria-label={`Suggested Tier ${candidate.class}; confirmation required`}>
    {candidate.match_level === "same_group" ? <TierBadge tier={candidate.class} /> : <TableBadge className="bg-muted text-muted-foreground">{candidate.class}</TableBadge>}
    <icon.circleHelp className="h-3.5 w-3.5 text-muted-foreground" aria-hidden="true" />
  </span>
}

export function TierBadge({ tier, className }: { tier: unknown; className?: string }) {
  const [position, setPosition] = useState<TooltipPosition | null>(null)
  const value = Number(tier)
  if (!Number.isFinite(value) || value === 0 || value === 999) {
    return <span className="text-muted-foreground">-</span>
  }
  const meta = tierMeta[value] || {
    roman: String(value),
    short: "Classification",
    description: "No tier description is configured for this class.",
    severity: "neutral",
  }

  const color =
    value === 1
      ? "bg-tier1"
      : value === 2
        ? "bg-tier2"
        : value === 3
          ? "bg-tier3"
          : value === 4
            ? "bg-tier4"
            : "bg-tierother"

  return (
    <span
      className="inline-flex"
      data-tooltip-managed="true"
      onMouseEnter={(event) => setPosition(tooltipEventPosition(event))}
      onMouseMove={(event) => { if (position) setPosition(tooltipEventPosition(event)) }}
      onMouseLeave={() => setPosition(null)}
      onFocus={(event) => setPosition(tooltipEventPosition(event))}
      onBlur={() => setPosition(null)}
    >
      <TableBadge
        tabIndex={0}
        className={cn(
          "interaction-transition cursor-help text-white outline-none ring-offset-background hover:-translate-y-0.5 hover:shadow-md hover:ring-2 hover:ring-ring/35 focus:ring-2 focus:ring-ring/40",
          tierBadgeClassName,
          color,
          className,
        )}
      >
        {value}
      </TableBadge>
      {position && (
        <TooltipSurface position={position} onDismiss={() => setPosition(null)} className={tooltipSeverityClass(meta.severity)}>
          <span className="mb-1 block type-label font-semibold uppercase tracking-wide opacity-80">
            Tier {meta.roman}
          </span>
          <span className="block font-bold text-foreground">{meta.short}</span>
          <span className="mt-1 block type-meta leading-relaxed text-foreground/75">{meta.description}</span>
        </TooltipSurface>
      )}
    </span>
  )
}

export function CopyNumberBadge({
  value,
  label,
}: {
  value: unknown
  label?: ReactNode
}) {
  const normalized = String(value || "").trim().toLowerCase()
  const isGain = normalized.includes("gain") || normalized.includes("amplif") || normalized === "dup" || normalized === "amp"
  const isLoss = normalized.includes("loss") || normalized.includes("delet") || normalized === "del"
  const className = isGain ? "badge-cnv-gain" : isLoss ? "badge-cnv-loss"
    : normalized === "normal" ? "badge-cnv-normal" : "badge-value-unknown"

  return (
    <TableBadge className={cn("gap-1 whitespace-normal uppercase", className)}>
      <span>{label || normalized || "Unknown"}</span>
      {label && normalized ? <span className="type-label">{normalized}</span> : null}
    </TableBadge>
  )
}

export function AnalysisIntentBadge({ intent }: { intent: unknown }) {
  const normalized = String(intent || "").trim().toLowerCase()
  const className = normalized === "germline"
    ? "badge-germline"
    : normalized === "somatic"
      ? "badge-somatic"
      : "badge-value-unknown"

  return <TableBadge className={cn("uppercase", className)}>{normalized || "Unknown"}</TableBadge>
}

function intentIsPresent(value: unknown) {
  if (typeof value === "boolean") return value
  const normalized = String(value ?? "").trim().toLowerCase()
  return Boolean(normalized) && !["-", "0", "false", "no", "none"].includes(normalized)
}

export function AnalysisIntentBadges({
  somatic,
  germline,
  showEmpty = true,
}: {
  somatic?: unknown
  germline?: unknown
  showEmpty?: boolean
}) {
  if (!intentIsPresent(somatic) && !intentIsPresent(germline)) {
    return showEmpty ? <span className="text-muted-foreground">-</span> : null
  }

  return (
    <span className="flex flex-wrap gap-1">
      {intentIsPresent(somatic) ? <AnalysisIntentBadge intent="somatic" /> : null}
      {intentIsPresent(germline) ? <AnalysisIntentBadge intent="germline" /> : null}
    </span>
  )
}

/**
 * Shape of a finding/variant document as consumed by StatusBadges.
 * Fields are optional because not every variant type carries every flag.
 */
export type FindingRecord = {
  fp?: boolean | null
  blacklisted?: boolean | null
  blacklist?: boolean | number | null
  blacklist_group_match?: boolean | null
  override_blacklist?: boolean | null
  irrelevant?: boolean | null
  interesting?: boolean | null
  noteworthy?: boolean | null
  NORMAL?: 0 | 1 | boolean | null
  comments?: unknown[]
  [key: string]: unknown
}

/**
 * Shape of a ClinPGx gene record as consumed by StatusBadges.
 */
export type ClinPgxRecord = {
  pharmgkb_accession_id?: string | null
  has_cpic_dosing_guideline?: boolean | null
  has_variant_annotation?: boolean | null
  [key: string]: unknown
}

export function StatusBadges({
  finding,
  gene,
  hasOncoKbCancerGene = false,
  hasOncoKbActionable = false,
  hasClinPgxGene = false,
  cosmicCancerGenes = [],
  clinPgxRecord,
}: {
  finding: FindingRecord
  gene?: string
  hasOncoKbCancerGene?: boolean
  hasOncoKbActionable?: boolean
  hasClinPgxGene?: boolean
  cosmicCancerGenes?: string[]
  clinPgxRecord?: ClinPgxRecord
}) {
  const isFp = Boolean(finding?.fp)
  const isBlacklist = Boolean(finding?.blacklisted || (finding?.blacklist && finding?.override_blacklist !== true))
  const isIrrelevant = Boolean(finding?.irrelevant)
  const isInteresting = Boolean(finding?.interesting)
  const isNoteworthy = Boolean(finding?.noteworthy)
  const isNormalCall = finding?.NORMAL === 1 || finding?.NORMAL === true
  const hasBlacklistOverride = Boolean(finding?.override_blacklist)
  const hasComments = Array.isArray(finding?.comments) && finding.comments.length > 0
  const censusGenes = Array.from(new Set(cosmicCancerGenes.filter(Boolean)))

  return (
    <div className="flex flex-wrap items-center gap-1">
      {isFp && (
        <VariantTooltipBadge
          label="False positive"
          description="This finding has been marked as a false positive for the current sample. It stays visible for traceability but should not be used as report evidence unless the flag is removed."
          severity="fail"
          ariaLabel="False positive"
        >
          <icon.xCircle className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {isBlacklist && (
        <VariantTooltipBadge
          label="Blacklisted"
          description="This finding matches the center blacklist. Blacklisted findings are de-prioritized and are normally excluded unless a sample-specific override is applied."
          severity="fail"
          ariaLabel="Blacklisted"
        >
          <icon.ban className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {finding?.blacklist_group_match && !finding?.blacklist && (
        <VariantTooltipBadge
          label="Group blacklist match"
          description="This variant is recorded in the blacklist for this assay group, but not for the current assay. It remains available for review and editing."
          severity="warn"
          ariaLabel="Group blacklist match"
        >
          <icon.ban className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {hasBlacklistOverride && (
        <VariantTooltipBadge
          label="Blacklist override"
          description="The center blacklist match has been overridden for this sample, so the finding remains eligible for review in this sample context."
          severity="info"
          ariaLabel="Blacklist override"
        >
          <icon.shieldCheck className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {isIrrelevant && (
        <VariantTooltipBadge
          label="Irrelevant"
          description="This finding has been marked as irrelevant for the current sample review. It remains auditable and can be restored if the interpretation changes."
          severity="warn"
          ariaLabel="Irrelevant"
        >
          <icon.xSquare className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {isInteresting && (
        <VariantTooltipBadge
          label="Interesting"
          description="This finding has been marked as interesting or report-relevant for focused review."
          severity="pass"
          ariaLabel="Interesting"
        >
          <icon.alertCircle className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {isNoteworthy && (
        <VariantTooltipBadge
          label="Noteworthy"
          description="This finding has been marked for additional reviewer attention without automatically including it in the report."
          severity="warn"
          ariaLabel="Noteworthy"
        >
          <icon.bookmark className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {isNormalCall && (
        <VariantTooltipBadge
          label="Normal/control call"
          description="This CNV record was emitted for the normal or control genome. Whole-genome workflows retain these records for paired review."
          severity="neutral"
          ariaLabel="Normal or control CNV"
          textBadge
        >
          N
        </VariantTooltipBadge>
      )}
      {hasComments && (
        <VariantTooltipBadge
          label="Comments available"
          description="One or more sample-specific comments or annotations are attached to this finding."
          severity="info"
          ariaLabel="Has comments"
        >
          <icon.messageSquare className="h-3.5 w-3.5" />
        </VariantTooltipBadge>
      )}
      {hasOncoKbCancerGene && (
        <VariantTooltipBadge
          href={oncokbGeneUrl(gene)}
          label="OncoKB cancer gene"
          description="The gene is present in the local OncoKB public cancer-gene cache. Open OncoKB for current public gene context."
          severity="info"
          ariaLabel="OncoKB public cancer gene"
          textBadge
        >
          OKB
        </VariantTooltipBadge>
      )}
      {censusGenes.length > 0 && (
        <VariantTooltipBadge
          href={cosmicSearchUrl(censusGenes.join(" "))}
          label="COSMIC Cancer Gene Census"
          description={`${censusGenes.join(", ")} ${censusGenes.length === 1 ? "is" : "are"} present in the installed COSMIC Cancer Gene Census.`}
          severity="pass"
          ariaLabel={`COSMIC Cancer Gene Census: ${censusGenes.join(", ")}`}
          textBadge
        >
          CGC
        </VariantTooltipBadge>
      )}
      {hasOncoKbActionable && (
        <VariantTooltipBadge
          label="Local actionable evidence"
          description="Historical local OncoKB actionable evidence is available for this gene, including drug-level fields from the local cache."
          severity="warn"
          ariaLabel="Historical local OncoKB actionable evidence"
          textBadge
        >
          Rx
        </VariantTooltipBadge>
      )}
      {hasClinPgxGene && (
        <VariantTooltipBadge
          href={clinpgxGeneUrl(gene, clinPgxRecord?.pharmgkb_accession_id)}
          label={
            clinPgxRecord?.has_cpic_dosing_guideline
              ? "ClinPGx dosing gene"
              : clinPgxRecord?.has_variant_annotation
                ? "ClinPGx variant annotation"
                : "ClinPGx gene"
          }
          description={
            clinPgxRecord?.has_cpic_dosing_guideline
              ? "ClinPGx contains pharmacogenomics context for this gene, including a CPIC dosing-guideline marker."
              : clinPgxRecord?.has_variant_annotation
                ? "ClinPGx contains pharmacogenomics variant-annotation context for this gene."
                : "The gene is present in the local ClinPGx gene marker set."
          }
          severity="pgx"
          ariaLabel="ClinPGx gene"
          textBadge
        >
          PGx
        </VariantTooltipBadge>
      )}
    </div>
  )
}

type ArtefactFrequencyItem = {
  key: string
  label: string
  frequency: number
  percent: number
  count: unknown
}

function artefactFrequencyItems(finding: FindingRecord): ArtefactFrequencyItem[] {
  if (!finding || typeof finding !== "object") return []
  return Object.entries(finding)
    .filter(([key, value]) => key.startsWith("AFRQ_")
      && (typeof value === "number" || typeof value === "string")
      && String(value).trim() !== "")
    .map(([key, value]) => {
      const frequency = Number(value)
      const label = key.slice("AFRQ_".length)
      return {
        key,
        label,
        frequency,
        percent: frequency * 100,
        count: finding[`ACOUNT_${label}`],
      }
    })
    .filter((item) => Number.isFinite(item.frequency))
    .sort((left, right) => left.label.localeCompare(right.label))
}

/** Render upstream CNV artefact frequencies with their reference-case counts. */
export function ArtefactFrequencyBadges({ finding }: { finding: FindingRecord }) {
  const items = artefactFrequencyItems(finding)
  if (!items.length) return <span className="text-muted-foreground">-</span>

  return (
    <div className="flex flex-wrap items-center gap-1">
      {items.map((item) => {
        const severity = item.percent >= 1 ? "info" : item.percent >= 0.1 ? "warn" : "pass"
        const countText = item.count !== undefined && item.count !== null && item.count !== ""
          ? ` The reference set contains ${item.count} matching case${Number(item.count) === 1 ? "" : "s"}.`
          : " No matching-case count was supplied."
        return (
          <VariantTooltipBadge
            key={item.key}
            label={`${item.label} artefact frequency`}
            description={`Observed frequency: ${item.percent.toFixed(1)}%.${countText} This evidence is supplied by the upstream CNV pipeline; Coyote displays it but does not recalculate it.`}
            severity={severity}
            ariaLabel={`${item.label} artefact frequency ${item.percent.toFixed(1)} percent`}
            textBadge
            contextLabel="CNV artefact evidence"
          >
            {item.label}
          </VariantTooltipBadge>
        )
      })}
    </div>
  )
}

export function InfoTooltipBadge({
  children,
  label,
  description,
  severity = "info",
  href,
  ariaLabel,
  className,
  appearanceClassName,
  contextLabel = "Transcript marker",
}: {
  children: ReactNode
  label: string
  description: string
  severity?: string
  href?: string
  ariaLabel?: string
  className?: string
  appearanceClassName?: string
  contextLabel?: string
}) {
  return (
    <VariantTooltipBadge
      label={label}
      description={description}
      severity={severity}
      href={href}
      ariaLabel={ariaLabel || label}
      textBadge
      textBadgeSize="clinical"
      appearanceClassName={appearanceClassName}
      contextLabel={contextLabel}
      className={className}
    >
      {children}
    </VariantTooltipBadge>
  )
}


function fallbackFlagSeverity(flag: string) {
  const upper = flag.toUpperCase()
  if (upper === "PASS" || upper.startsWith("PASS")) return "pass"
  if (upper.startsWith("FAIL")) return "fail"
  if (upper.startsWith("WARN")) return "warn"
  if (upper.startsWith("T_LOD") || upper.startsWith("LOD")) return "info"
  if (upper.startsWith("PON")) return "warn"
  return "neutral"
}

function severityLabel(severity: string) {
  return {
    pass: "Pass",
    fail: "Fail",
    warn: "Warning",
    info: "Review",
    neutral: "Filter",
  }[severity] || "Filter"
}

function compactFilterFlag(flag: string) {
  return flag
    .replace(/^(FAIL|WARN|PASS)_/i, "")
    .replace(/^T_LOD_/i, "LOD_")
    .replaceAll("_", " ")
}

function matchFlagMetadata(flag: string, metadata?: FilterFlagGroups): FilterFlagMeta | undefined {
  const upper = flag.toUpperCase()
  const exact = metadata?.terms?.[upper] || metadata?.exact?.[upper]
  if (exact) return exact
  for (const [prefix, meta] of Object.entries(metadata?.prefixes || {})) {
    if (upper.startsWith(prefix.toUpperCase())) return meta
  }
  return undefined
}

function flagMetadata(flag: string, metadata?: FilterFlagMetadata, analysis?: string, callers?: unknown): FilterFlagMeta {
  const shared = matchFlagMetadata(flag, metadata) || {}
  if (!analysis) return shared
  const callerNames = normalizedCallerList(callers)
  if (!callerNames.length) return shared
  const token = (name: string) => name.toLowerCase().replace(/[^a-z0-9]/g, "")
  const configured = metadata?.caller_options?.[analysis] || []
  const candidates = callerNames.map((name) => {
    const canonical = configured.find((candidate) => token(candidate) === token(name))
    return canonical ? matchFlagMetadata(flag, metadata?.callers?.[analysis]?.[canonical]) : undefined
  })
  const first = candidates[0]
  // An unscoped FILTER cannot identify which of several callers produced it.
  // Apply an override only when every recorded caller gives it the same meaning.
  if (first && candidates.every((candidate) => candidate
    && candidate.label === first.label && candidate.description === first.description
    && candidate.severity === first.severity && Boolean(candidate.hidden) === Boolean(first.hidden))) return first
  if (candidates.some(Boolean) && !Object.keys(shared).length) return {
    label: flag,
    severity: "neutral",
    description: "Caller-specific definitions are ambiguous for this finding. Review the original pipeline evidence.",
  }
  return shared
}

function isDisplayableFilterFlag(flag: string, meta: FilterFlagMeta) {
  if (meta.hidden) return false
  if (meta.label || meta.description || meta.severity) return true
  const upper = flag.toUpperCase()
  return upper === "PASS" || upper.startsWith("FAIL") || upper.startsWith("WARN")
}

function displayFilterFlags(value: unknown, metadata?: FilterFlagMetadata, analysis?: string, callers?: unknown) {
  const severityRank: Record<string, number> = { fail: 5, warn: 4, info: 3, pass: 2, neutral: 1 }
  const grouped = new Map<string, { flag: string; meta: FilterFlagMeta; severity: string; label: string }>()

  for (const flag of filterFlags(value)) {
    const meta = flagMetadata(flag, metadata, analysis, callers)
    if (!isDisplayableFilterFlag(flag, meta)) continue
    const severity = String(meta.severity || fallbackFlagSeverity(flag))
    const label = meta.label || compactFilterFlag(flag)
    const key = label.toUpperCase()
    const existing = grouped.get(key)
    if (!existing || (severityRank[severity] || 0) > (severityRank[existing.severity] || 0)) {
      grouped.set(key, { flag, meta, severity, label })
    }
  }

  return Array.from(grouped.values())
}

function FilterFlagBadge({
  flag,
  meta,
  severity,
  label,
}: {
  flag: string
  meta: FilterFlagMeta
  severity: string
  label: string
}) {
  const [position, setPosition] = useState<TooltipPosition | null>(null)
  const description = meta.description || "No center-specific description is configured for this filter flag."

  return (
    <span
      className="relative inline-flex"
      data-tooltip-managed="true"
      onMouseEnter={(event) => setPosition(tooltipEventPosition(event))}
      onMouseMove={(event) => { if (position) setPosition(tooltipEventPosition(event)) }}
      onMouseLeave={() => setPosition(null)}
      onFocus={(event) => setPosition(tooltipEventPosition(event))}
      onBlur={() => setPosition(null)}
    >
      <TableBadge
        tabIndex={0}
        className={cn(
          "max-w-[128px] cursor-help truncate uppercase outline-none ring-offset-background transition-colors duration-100 focus:ring-2 focus:ring-ring/40",
          clinicalBadgeClassName,
          badgeSeverityClass(severity),
        )}
      >
        {label}
      </TableBadge>
      {position && (
        <TooltipSurface position={position} onDismiss={() => setPosition(null)} className={tooltipSeverityClass(severity)}>
          <span className="mb-1 block type-label font-semibold uppercase tracking-wide opacity-80">
            {severityLabel(severity)} filter
          </span>
          <span className="block break-words font-bold text-foreground">{flag}</span>
          <span className="mt-1 block type-meta leading-relaxed text-foreground/75">{description}</span>
        </TooltipSurface>
      )}
    </span>
  )
}

export function FilterFlagBadges({ value, metadata, analysis, callers }: {
  value: unknown; metadata?: FilterFlagMetadata; analysis?: string; callers?: unknown
}) {
  const flags = displayFilterFlags(value, metadata, analysis, callers)
  if (!flags.length) return <span className="text-muted-foreground">-</span>

  return (
    <div className="flex max-w-[240px] flex-wrap items-center gap-1">
      {flags.map(({ flag, meta, severity, label }) => (
        <FilterFlagBadge
          key={`${severity}:${label}:${flag}`}
          flag={flag}
          meta={meta}
          severity={severity}
          label={label}
        />
      ))}
    </div>
  )
}

function impactClass(value: unknown) {
  const impact = String(value || "").toUpperCase()
  if (impact === "HIGH") return "badge-impact-high"
  if (impact === "MODERATE") return "badge-impact-moderate"
  if (impact === "LOW") return "badge-impact-low"
  if (impact === "MODIFIER") return "badge-impact-modifier"
  return "border-muted bg-muted text-muted-foreground"
}

function impactSeverity(value: unknown) {
  const impact = String(value || "").toUpperCase()
  if (impact === "HIGH") return "fail"
  if (impact === "MODERATE") return "warn"
  if (impact === "LOW") return "pass"
  if (impact === "MODIFIER") return "neutral"
  return "info"
}

function impactDescription(value: unknown) {
  const impact = String(value || "").toUpperCase()
  if (impact === "HIGH") {
    return "High predicted consequence. These terms usually indicate a severe coding effect such as truncation, splice disruption, or loss of protein function."
  }
  if (impact === "MODERATE") {
    return "Moderate predicted consequence. These terms usually alter the protein sequence but are not automatically interpreted as loss of function."
  }
  if (impact === "LOW") {
    return "Low predicted consequence. These terms usually have limited expected effect on protein function, such as synonymous or retained-codon changes."
  }
  if (impact === "MODIFIER") {
    return "Modifier consequence. These terms are typically non-coding, intronic, regulatory, intergenic, or otherwise indirect in predicted effect."
  }
  return "No VEP impact description is configured for this value."
}

export function ImpactBadge({ value }: { value: unknown }) {
  const [position, setPosition] = useState<TooltipPosition | null>(null)
  if (!value) return <span className="text-muted-foreground">-</span>
  const severity = impactSeverity(value)
  const impact = String(value).toUpperCase()

  return (
    <span
      className="inline-flex"
      data-tooltip-managed="true"
      onMouseEnter={(event) => setPosition(tooltipEventPosition(event))}
      onMouseMove={(event) => { if (position) setPosition(tooltipEventPosition(event)) }}
      onMouseLeave={() => setPosition(null)}
      onFocus={(event) => setPosition(tooltipEventPosition(event))}
      onBlur={() => setPosition(null)}
    >
      <TableBadge
        tabIndex={0}
        className={cn(
          "cursor-help uppercase outline-none ring-offset-background transition-colors duration-100 focus:ring-2 focus:ring-ring/40",
          impactClass(value),
        )}
      >
        {impact}
      </TableBadge>
      {position && (
        <TooltipSurface position={position} onDismiss={() => setPosition(null)} className={tooltipSeverityClass(severity)}>
          <span className="mb-1 block type-label font-semibold uppercase tracking-wide opacity-80">VEP impact</span>
          <span className="block font-bold text-foreground">{impact}</span>
          <span className="mt-1 block type-meta leading-relaxed text-foreground/75">{impactDescription(value)}</span>
        </TooltipSurface>
      )}
    </span>
  )
}

export function CallerBadges({ value }: { value: unknown }) {
  const callers = Array.from(new Set(normalizedCallerList(value)))
  if (!callers.length) return null

  return (
    <div className="flex flex-wrap items-center gap-1">
      {callers.map((caller) => (
        <TableBadge key={caller} className="max-w-full break-all border-primary/25 bg-primary/10 text-primary">
          {caller}
        </TableBadge>
      ))}
    </div>
  )
}

function predictionSeverity(value: unknown) {
  const text = String(value || "").toLowerCase()
  if (!text) return "neutral"
  if (text.includes("possibly") || text.includes("low_confidence")) return "warn"
  if (text.includes("deleterious") || text.includes("damaging") || text.includes("probably")) return "fail"
  if (text.includes("tolerated") || text.includes("benign")) return "pass"
  return "info"
}

function predictionLabel(value: unknown) {
  const text = String(value || "").toLowerCase()
  if (text.includes("deleterious")) return "Deleterious"
  if (text.includes("possibly")) return "Possibly damaging"
  if (text.includes("low_confidence")) return "Low confidence"
  if (text.includes("probably") || text.includes("damaging")) return "Damaging"
  if (text.includes("tolerated")) return "Tolerated"
  if (text.includes("benign")) return "Benign"
  return "Prediction"
}

function predictionDescription(value: unknown) {
  const text = String(value || "").toLowerCase()
  if (text.includes("deleterious")) {
    return "SIFT predicts that the amino-acid substitution is likely to affect protein function."
  }
  if (text.includes("possibly")) {
    return "PolyPhen predicts a possible damaging effect, with lower confidence than a probably damaging call."
  }
  if (text.includes("low_confidence")) {
    return "The prediction is low confidence and should be interpreted cautiously."
  }
  if (text.includes("probably")) {
    return "PolyPhen predicts a probably damaging protein effect. Treat this as supporting computational evidence, not as a standalone classification."
  }
  if (text.includes("damaging")) {
    return "The prediction suggests a damaging protein effect. Use together with clinical, population, and assay evidence."
  }
  if (text.includes("tolerated")) {
    return "SIFT predicts that the amino-acid substitution is likely tolerated."
  }
  if (text.includes("benign")) {
    return "PolyPhen predicts a benign protein effect."
  }
  return "Computational protein-effect prediction. Interpret as supporting evidence only."
}

export function PredictionBadge({ value }: { value: unknown }) {
  const [position, setPosition] = useState<TooltipPosition | null>(null)
  const raw = String(value ?? "").trim()
  if (!raw || raw === "-") return <span className="text-muted-foreground">-</span>
  const parts = /^([^()]+?)\s*\(\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*\)$/i.exec(raw)
  const label = (parts?.[1] ?? raw).replaceAll("_", " ")
  const severity = predictionSeverity(value)
  return (
    <span
      className="inline-flex min-w-0 max-w-full flex-col items-start gap-1"
      data-tooltip-managed="true"
      onMouseEnter={(event) => setPosition(tooltipEventPosition(event))}
      onMouseMove={(event) => { if (position) setPosition(tooltipEventPosition(event)) }}
      onMouseLeave={() => setPosition(null)}
      onFocus={(event) => setPosition(tooltipEventPosition(event))}
      onBlur={() => setPosition(null)}
    >
      <TableBadge
        tabIndex={0}
        className={cn(
          "max-w-full whitespace-normal break-words text-left cursor-help outline-none ring-offset-background transition-colors duration-100 focus:ring-2 focus:ring-ring/40",
          badgeSeverityClass(severity),
        )}
      >
        {label}
      </TableBadge>
      {parts && <span className="type-meta tabular-nums text-foreground">Score {parts[2]}</span>}
      {position && (
        <TooltipSurface position={position} onDismiss={() => setPosition(null)} className={tooltipSeverityClass(severity)}>
          <span className="mb-1 block type-label font-semibold uppercase tracking-wide opacity-80">Protein prediction</span>
          <span className="block font-bold text-foreground">{predictionLabel(value)}</span>
          <span className="mt-1 block break-words type-meta font-semibold text-foreground/85">{String(value)}</span>
          <span className="mt-1 block type-meta leading-relaxed text-foreground/75">{predictionDescription(value)}</span>
        </TooltipSurface>
      )}
    </span>
  )
}

export type ConsequenceMetadata = {
  short?: string
  display?: string
  desc?: string
  group?: string
  so_term?: string
  label?: string
  display_name?: string
  description?: string
  definition?: string
  tooltip?: string
  impact?: string
  IMPACT?: string
}

type ConsequenceTranslations = Record<string, ConsequenceMetadata>

function consequenceMeta(term: string, translations?: ConsequenceTranslations): ConsequenceMetadata {
  return translations?.[term] || {}
}

function ConsequenceBadge({
  term,
  translations,
  compact,
  wide,
}: {
  term: string
  translations?: ConsequenceTranslations
  compact: boolean
  wide: boolean
}) {
  const [position, setPosition] = useState<TooltipPosition | null>(null)
  const meta = consequenceMeta(term, translations)
  const label = meta.short || meta.display || meta.label || meta.display_name || term.replace(/_variant$/i, "").replaceAll("_", " ")
  const description = meta.desc || meta.description || meta.definition || meta.tooltip || "No VEP metadata description is available for this consequence."
  const impact = meta.impact || meta.IMPACT
  const severity = impactSeverity(impact)

  return (
    <span
      className="inline-flex"
      data-tooltip-managed="true"
      onMouseEnter={(event) => setPosition(tooltipEventPosition(event))}
      onMouseMove={(event) => { if (position) setPosition(tooltipEventPosition(event)) }}
      onMouseLeave={() => setPosition(null)}
      onFocus={(event) => setPosition(tooltipEventPosition(event))}
      onBlur={() => setPosition(null)}
    >
      <TableBadge
        tabIndex={0}
        className={cn(
          "cursor-help lowercase outline-none ring-offset-background transition-colors duration-100 focus:ring-2 focus:ring-ring/40",
          consequenceBadgeClassName,
          wide ? "max-w-[280px] whitespace-normal break-words" : "max-w-[108px] truncate",
          impact ? badgeSeverityClass(severity) : "border-border bg-muted text-foreground",
        )}
      >
        {compact ? label : term}
      </TableBadge>
      {position && (
        <TooltipSurface
          position={position}
          onDismiss={() => setPosition(null)}
          className={impact ? tooltipSeverityClass(severity) : "border-border text-popover-foreground"}
        >
          <span className="mb-1 flex items-center justify-between gap-2 type-label font-semibold uppercase tracking-wide opacity-80">
            <span>VEP consequence</span>
            {impact && <ImpactBadge value={impact} />}
          </span>
          <span className="block font-bold text-foreground">{term}</span>
          <span className="mt-1 block type-meta leading-relaxed text-foreground/75">{description}</span>
          {meta.group && <span className="mt-2 block type-meta">Group: {meta.group.replaceAll("_", " ")}</span>}
          {meta.so_term && <span className="block type-meta">Sequence Ontology: {meta.so_term}</span>}
        </TooltipSurface>
      )}
    </span>
  )
}

export function ConsequenceBadges({
  value,
  translations,
  compact = true,
  wide = false,
}: {
  value: unknown
  translations?: ConsequenceTranslations
  compact?: boolean
  wide?: boolean
}) {
  const terms = (Array.isArray(value) ? value : String(value || "").split(/[,&]/))
    .map((term) => String(term).trim())
    .filter(Boolean)
  if (!terms.length) return <span className="text-muted-foreground">-</span>
  return (
    <div className={cn("flex flex-wrap items-center gap-1", wide ? "max-w-[320px]" : "max-w-[220px]") }>
      {terms.map((term) => (
        <ConsequenceBadge
          key={String(term)}
          term={String(term)}
          translations={translations}
          compact={compact}
          wide={wide}
        />
      ))}
    </div>
  )
}
