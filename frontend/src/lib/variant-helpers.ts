// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

type FindingFlags = Partial<Record<
  "fp" | "irrelevant" | "blacklisted" | "blacklist" | "override_blacklist" |
  "blacklist_group_match" | "interesting" | "comments", unknown
>>

export function isFlaggedFinding(finding: FindingFlags) {
  return Boolean(
    finding?.fp ||
      finding?.irrelevant ||
      finding?.blacklisted ||
      (finding?.blacklist && finding?.override_blacklist !== true),
  )
}

export function findingRowClass(finding: FindingFlags) {
  return isFlaggedFinding(finding)
    ? [
        "!bg-fail/5 text-muted-foreground hover:!bg-fail/10 dark:!bg-fail/10 dark:hover:!bg-fail/15",
        "[&_a]:text-muted-foreground [&_button]:text-muted-foreground",
      ].join(" ")
    : finding?.blacklist_group_match
      ? "!bg-warn/10 hover:!bg-warn/15 dark:!bg-warn/15 dark:hover:!bg-warn/20"
      : "hover:bg-primary/10 dark:hover:bg-primary/20"
}

export function tierValue(finding: { tier?: unknown; classification?: { class?: unknown; tier?: unknown } | null }) {
  const raw = finding?.classification?.class ?? finding?.classification?.tier ?? finding?.tier
  if ((typeof raw !== "number" && typeof raw !== "string") || String(raw).trim() === "") return 999
  const parsed = Number(raw)
  return Number.isFinite(parsed) ? parsed : 999
}

export function statusLabels(finding: FindingFlags) {
  const labels: string[] = []
  if (finding?.fp) labels.push("False positive")
  if (finding?.blacklisted || (finding?.blacklist && finding?.override_blacklist !== true)) labels.push("Blacklisted")
  if (finding?.blacklist_group_match && !finding?.blacklist) labels.push("Group blacklist match")
  if (finding?.irrelevant) labels.push("Irrelevant")
  if (finding?.interesting) labels.push("Interesting")
  if (Array.isArray(finding?.comments) && finding.comments.length > 0) labels.push("Has comments")
  return labels.join(" | ")
}

export function filterFlags(value: unknown) {
  const raw = Array.isArray(value) ? value : [value]
  return raw
    .flatMap((item) => String(item ?? "").split(","))
    .map((item) => item.trim())
    .filter(Boolean)
}

export function normalizedCallerList(value: unknown) {
  const raw = Array.isArray(value) ? value : String(value || "").split(/[,&]/)
  const seen = new Set<string>()
  return raw
    .map((item) => String(item || "").trim())
    .filter((item) => {
      const identity = item.toLocaleLowerCase()
      if (!item || item === "-" || seen.has(identity)) return false
      seen.add(identity)
      return true
    })
}

export function selectedFusionCall(fusion: any) {
  if (Array.isArray(fusion?.calls) && fusion.calls.length > 0) {
    return fusion.calls.find((call: any) => call?.selected === 1 || call?.selected === true) ?? {}
  }

  return {}
}

/** Explain why caller evidence cannot supply a fusion identity for tier matching. */
export function fusionTierUnavailableReason(fusion: {
  calls?: Array<{ selected?: number | boolean; breakpoint1?: string; breakpoint2?: string }>
}) {
  if (!fusion.calls?.length) return "Missing fusion evidence"
  const selected = fusion.calls.find((call) => call.selected === 1 || call.selected === true)
  if (!selected) return "Select a fusion call"
  if (!selected.breakpoint1?.trim() || !selected.breakpoint2?.trim()) return "Missing fusion evidence"
  return undefined
}

export function fusionGenes(fusion: any) {
  if (fusion?.gene1 || fusion?.gene2) return [fusion.gene1 || "", fusion.gene2 || ""]
  return []
}

export function fusionCallers(fusion: any) {
  if (Array.isArray(fusion?.calls)) {
    return normalizedCallerList(fusion.calls.map((call: any) => call?.caller).filter(Boolean)).join(", ")
  }
  return "-"
}

export function selectedTranslocationAnnotation(translocation: any) {
  const info = translocationInfo(translocation)
  const mane = info?.MANE_ANN ?? translocation?.MANE_ANN
  if (Array.isArray(mane) && mane.length) return mane[0] ?? {}
  if (mane && !Array.isArray(mane) && typeof mane === "object" && Object.keys(mane).length) return mane
  const annotations = info?.ANN ?? translocation?.ANN
  if (Array.isArray(annotations)) return annotations[0] ?? {}
  if (annotations && typeof annotations === "object") return annotations
  return {}
}

export function translocationInfo(translocation: any) {
  const info = translocation?.INFO
  if (Array.isArray(info)) return info.find((item: any) => item && typeof item === "object") ?? {}
  return info && typeof info === "object" ? info : {}
}

/** Display stored split/paired counts for each sample without estimating support. */
export function translocationReadSupport(finding: { GT?: unknown }) {
  if (!Array.isArray(finding.GT)) return "-"
  const count = (value: unknown) => Array.isArray(value) ? value.join("/") : String(value ?? "-")
  return finding.GT.map((row: Record<string, unknown>) =>
    `${row.type || row.sample || "Sample"}: ${count(row.SR)} / ${count(row.PR)}`,
  ).join("; ") || "-"
}

export function translocationGenes(translocation: any) {
  if (Array.isArray(translocation?.genes) && translocation.genes.length > 0) {
    return translocation.genes.map((gene: unknown) => String(gene || "").trim()).filter(Boolean)
  }
  if (typeof translocation?.genes === "string" && translocation.genes.trim()) {
    return translocation.genes.split(/[&^,;/]+/).map((gene: string) => gene.trim()).filter(Boolean)
  }
  const annotation = selectedTranslocationAnnotation(translocation)
  const info = translocationInfo(translocation)
  const geneText =
    annotation?.Gene_Name ??
    annotation?.Gene ??
    annotation?.SYMBOL ??
    annotation?.gene ??
    info?.Gene_Name ??
    info?.GENE ??
    translocation?.gene
  if (typeof geneText === "string" && geneText.trim()) {
    return geneText.split(/[&^,;/]+/).map((gene: string) => gene.trim()).filter(Boolean)
  }
  return [translocation?.gene1, translocation?.gene2]
    .map((gene) => String(gene || "").trim())
    .filter(Boolean)
}

export function translocationHgvs(annotation: any) {
  return {
    coding: annotation?.HGVSc ?? annotation?.HGVS_c ?? annotation?.hgvsc ?? annotation?.hgvs_c,
    protein: annotation?.HGVSp ?? annotation?.HGVS_p ?? annotation?.hgvsp ?? annotation?.hgvs_p,
  }
}

export function translocationType(translocation: any) {
  const annotation = selectedTranslocationAnnotation(translocation)
  const terms = annotation?.Annotation ?? annotation?.Consequence
  if (Array.isArray(terms) && terms.length > 0) return terms.join(", ")
  if (typeof terms === "string" && terms.trim()) return terms.trim()
  const raw = translocationInfo(translocation)?.SVTYPE ?? translocation?.SVTYPE ?? translocation?.svtype ?? translocation?.type
  if (raw) return String(raw)
  return "BND"
}

export function translocationPanelStatus(translocation: any) {
  const info = translocationInfo(translocation)
  const raw = info?.PANEL ?? info?.panel ?? translocation?.panel
  if (raw === true) return "Yes"
  if (raw === false) return "No"
  const text = String(raw ?? "").trim()
  if (!text || text === "-") return "-"
  if (text.toUpperCase() === "IN") return "Yes"
  if (text.toUpperCase() === "OUT") return "No"
  return text
}

export function translocationPositionLabel(translocation: any) {
  const info = translocationInfo(translocation)
  const chrom = translocation?.CHROM ?? translocation?.chrom ?? info?.CHROM
  const pos = translocation?.POS ?? translocation?.pos
  const left = chrom && pos ? `${chrom}:${pos}` : String(pos || "-")
  if (translocation?.END != null) return `${left}–${translocation.END}`
  const alt = translocationAlt(translocation)
  if (alt) return `${left} ${alt}`
  const chrom2 = info?.CHR2 ?? translocation?.chrom2
  const end = info?.END ?? translocation?.end
  if (chrom2 || end) return `${left} ${chrom2 || "-"}:${end || "-"}`
  return left
}

export function translocationAnnotationIdentity(finding: { CHROM?: string; POS?: number; END?: number | null; ALT?: string | string[] }) {
  const end = finding.END == null ? "" : `-${finding.END}`
  const alt = Array.isArray(finding.ALT) ? finding.ALT[0] : finding.ALT
  return `${finding.CHROM}:${finding.POS}${end}^${alt}`
}

export function translocationAlt(translocation: any) {
  const alt = translocation?.ALT ?? translocationInfo(translocation)?.ALT
  return Array.isArray(alt) ? alt[0] : alt
}
