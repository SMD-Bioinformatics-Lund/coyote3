// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { isGermlineOnly, sampleFilterSection } from "@/lib/sample-shape"


export function displayValue(value: unknown) {
  if (value === undefined || value === null || value === "") return "-"
  if (Array.isArray(value)) return value.length ? value.join(", ") : "None"
  if (typeof value === "number") return Number.isInteger(value) ? String(value) : String(Number(value.toFixed(4)))
  return String(value)
}

export function formatFileSize(value: unknown) {
  if (value == null || String(value).trim() === "") return null
  const size = Number(value)
  if (!Number.isFinite(size) || size < 0) return null
  const units = ["B", "KB", "MB", "GB", "TB"]
  let scaled = size
  let unitIndex = 0
  while (scaled >= 1024 && unitIndex < units.length - 1) {
    scaled /= 1024
    unitIndex += 1
  }
  const formatted = unitIndex === 0 || scaled >= 10 ? scaled.toFixed(0) : scaled.toFixed(1)
  return `${formatted} ${units[unitIndex]}`
}

export function numericBiomarkerValue(value: unknown) {
  if (value == null || String(value).trim() === "") return null
  const numeric = Number(value)
  return Number.isFinite(numeric) ? numeric : null
}

export function formatPurityPercentage(value: unknown) {
  const purity = numericBiomarkerValue(value)
  if (purity === null) return null
  const percentage = purity >= 0 && purity <= 1 ? purity * 100 : purity
  return `${Number(percentage.toFixed(2))}%`
}

export function selectedPanelEntriesFromContext(context: any) {
  const selected = context?.selected_gene_panels
  if (!selected || typeof selected !== "object") return []
  return Object.entries(selected).flatMap(([target, raw]: [string, any]) => {
    const lists = Array.isArray(raw?.lists) ? raw.lists : []
    return lists.map((entry: any) => ({
      ...entry,
      target: String(target).toUpperCase(),
    }))
  })
}

export function selectedPanelEntriesFromFilters(context: any, sample: any) {
  const sections = [
    {
      target: "SNV",
      ids: sampleFilterSection(sample || context?.sample, "snv", "somatic")?.snvlists,
      options: context?.snv_genelist_options,
    },
    {
      target: "CNV",
      ids: sampleFilterSection(sample || context?.sample, "cnv", "somatic")?.cnvlists,
      options: context?.cnvlist_options,
    },
    {
      target: "FUSION",
      ids: sampleFilterSection(sample || context?.sample, "fusion", "somatic")?.fusionlists,
      options: context?.fusionlist_options,
    },
    {
      target: "TRANSLOCATION",
      ids: sampleFilterSection(sample || context?.sample, "translocation", "somatic")?.fusionlists,
      options: context?.fusionlist_options,
    },
  ]
  return sections.flatMap((section) => {
    const ids = Array.isArray(section.ids) ? section.ids : []
    const options = Array.isArray(section.options) ? section.options : []
    return ids.map((id: string) => {
      const option = options.find((item: any) => String(item?.id || item?.isgl_id || item?._id) === String(id))
      return {
        id: String(id),
        name: option?.display_name || option?.name || option?.label || String(id),
        target: section.target,
        adhoc: Boolean(option?.adhoc),
        is_active: true,
        gene_count: Number(option?.gene_count || 0),
        covered_count: Number(option?.gene_count || 0),
        uncovered_count: 0,
        genes: [],
        covered: [],
        uncovered: [],
      }
    })
  })
}

export function normalizePanelEntries(context: any, sample: any) {
  const richEntries = selectedPanelEntriesFromContext(context)
  if (richEntries.length) return richEntries
  return selectedPanelEntriesFromFilters(context, sample)
}

export function fileItems(context?: any) {
  return context?.sample_expected_files || []
}

export function reportItems(sample: any) {
  const reports = sample?.reports || sample?.report_files || []
  if (Array.isArray(reports)) return reports
  if (reports && typeof reports === "object") return Object.values(reports)
  return []
}

export function configuredAnalysisSections(sample: any, context?: any) {
  const sections = context?.analysis_sections || context?.aspc?.analysis_types || sample?.analysis_sections || []
  return new Set((Array.isArray(sections) ? sections : []).map((item: unknown) => String(item).toLowerCase()))
}

export type OverviewFilterGroup = {
  key: string
  label: string
  rows: Array<[string, unknown]>
}

export function hasConfiguredAnalysis(configured: Set<string>, ...keys: string[]) {
  return keys.some((key) => configured.has(key))
}

export function overviewFilterGroups(sample: any, context?: any): OverviewFilterGroup[] {
  const configured = configuredAnalysisSections(sample, context)
  const omics = String(sample?.asp_category || "").toLowerCase()
  const include = (...keys: string[]) => configured.size === 0 || hasConfiguredAnalysis(configured, ...keys)

  if (omics === "rna") {
    if (!include("fusion", "fusions")) return []
    const fusion = sampleFilterSection(sample, "fusion")
    return [{
      key: "fusion",
      label: "Fusion filters",
      rows: [
        ["Callers", fusion.fusion_callers],
        ["Effects", fusion.fusion_effects],
        ["Gene lists", fusion.fusionlists],
        ["Minimum spanning pairs", fusion.min_spanning_pairs],
        ["Minimum spanning reads", fusion.min_spanning_reads],
      ],
    }]
  }

  if (omics !== "dna") return []
  const groups: OverviewFilterGroup[] = []
  if (include("snv", "snvs", "small_variant", "small_variants")) {
    const intents = new Set<string>(context?.snv_filter_intents?.length ? context.snv_filter_intents : sample?.analysis_intents?.length
      ? sample.analysis_intents
      : Object.keys(sample?.filters || {}).filter(intent => sample.filters[intent]?.snv))
    if (!intents.size) intents.add("somatic")
    for (const intent of ["somatic", "germline"] as const) {
      if (!intents.has(intent)) continue
      const snv = sampleFilterSection(sample, "snv", intent)
      const rows: OverviewFilterGroup["rows"] = [
        ["Minimum depth", snv.min_depth],
        ["Minimum alternate reads", snv.min_alt_reads],
        ["Minimum VAF", snv.min_freq],
        ["Maximum VAF", snv.max_freq],
      ]
      if (intent === "somatic") rows.push(["Maximum control VAF", snv.max_control_freq])
      rows.push(
        ["Maximum population frequency", snv.max_popfreq],
        ["Consequences", snv.vep_consequences],
        ["Excluded filter flags", snv.exclude_flags],
        ["Gene lists", snv.snvlists],
      )
      groups.push({
        key: intent === "somatic" ? "snv" : "germline-snv",
        label: intent === "germline" ? "Germline SNV filters"
          : intents.has("germline") ? "Somatic SNV filters" : "SNV filters",
        rows,
      })
    }
  }
  if (isGermlineOnly(sample)) return groups
  if (include("cnv", "cnvs")) {
    const cnv = sampleFilterSection(sample, "cnv")
    groups.push({ key: "cnv", label: "CNV filters", rows: [
      ["Minimum size", cnv.min_cnv_size],
      ["Maximum size", cnv.max_cnv_size],
      ["Gain cutoff", cnv.cnv_gain_cutoff],
      ["Loss cutoff", cnv.cnv_loss_cutoff],
      ["Effects", cnv.cnveffects],
      ["Gene lists", cnv.cnvlists],
    ] })
  }
  if (include("coverage", "cov")) {
    const coverage = sampleFilterSection(sample, "coverage")
    groups.push({ key: "coverage", label: "Coverage filters", rows: [
      ["Warning threshold", coverage.warn_cov],
      ["Error threshold", coverage.error_cov],
    ] })
  }
  if (include("translocation", "translocations", "fusion", "fusions")) {
    const translocation = sampleFilterSection(sample, "translocation")
    groups.push({ key: "translocation", label: "DNA fusion / translocation filters", rows: [
      ["Gene lists", translocation.fusionlists],
    ] })
  }
  return groups
}
