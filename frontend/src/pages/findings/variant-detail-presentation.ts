// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import {
  objectMetrics
} from "@/components/detail/VariantKnowledgebase"
import { displayValue } from "@/lib/detail-formatters"

/** Describe the recorded GT. Only two called alleles establish a diploid zygosity. */
export function describeGenotype(gt: unknown): {
  label: string
  phase?: "Phased" | "Unphased"
  tone: "neutral" | "reference" | "heterozygous" | "alternate" | "incomplete"
} {
  if (gt != null && typeof gt !== "string") return { label: "Unrecognized call", tone: "neutral" }
  const call = gt?.trim()
  if (!call) return { label: "Not recorded", tone: "neutral" }
  const alleles = call.split(/[/|]/)
  if (alleles.some(allele => !/^(?:0|[1-9]\d*|\.)$/.test(allele))) {
    return { label: "Unrecognized call", tone: "neutral" }
  }
  if (alleles.every(allele => allele === ".")) return { label: "No call", tone: "neutral" }
  if (alleles.length !== 2) {
    return { label: alleles.length === 1 ? "Single allele reported" : `${alleles.length} alleles reported`, tone: "neutral" }
  }

  const phase = call.includes("|") ? "Phased" : "Unphased"
  const [first, second] = alleles
  if (first === "." || second === ".") return { label: "Partial call", tone: "incomplete", phase }
  if (first === second) {
    return first === "0" ? { label: "Homozygous REF", tone: "reference", phase }
      : { label: "Homozygous ALT", tone: "alternate", phase }
  }
  return { label: alleles.includes("0") ? "Heterozygous" : "Heterozygous ALT", tone: "heterozygous", phase }
}

function frequencyPercent(value: unknown): string {
  if (typeof value !== "number" && !(typeof value === "string" && value.trim())) return "-"
  const fraction = Number(value)
  return Number.isFinite(fraction) && fraction >= 0 && fraction <= 1
    ? (fraction * 100).toFixed(1)
    : "-"
}

export function caseVaf(genotypes: { type?: string; AF?: unknown }[]): string {
  const specimen = genotypes.find((gt) => gt.type === "case")
  const percent = frequencyPercent(specimen?.AF)
  return percent === "-" ? "-" : `${percent}%`
}

export function variantLocation(variant: any) {
  if (!variant) return "-"
  const ref = Array.isArray(variant.REF) ? variant.REF.join(",") : variant.REF
  const alt = Array.isArray(variant.ALT) ? variant.ALT.join(",") : variant.ALT
  return `${variant.CHROM}:${variant.POS} ${displayValue(ref)}>${displayValue(alt)}`
}

export function clinicalSig(csq: any, variant: any) {
  return csq?.CLIN_SIG || variant?.INFO?.CLNSIG || variant?.INFO?.CLIN_SIG
}

export function ponRows(value: unknown) {
  if (!value || typeof value !== "object") return []
  return Object.entries(value)
    .flatMap(([caller, callerValue]: [string, unknown]) => {
      if (!callerValue || typeof callerValue !== "object" || Array.isArray(callerValue)) return []
      const evidence = callerValue as Record<string, unknown>
      const num = displayValue(evidence.NUM)
      const ratio = /^(\d+)\s*\/\s*(\d+)$/.exec(num)
      const detected = ratio && Number(ratio[2]) > 0 && Number(ratio[1]) <= Number(ratio[2])
        ? `${num} (${(100 * Number(ratio[1]) / Number(ratio[2])).toFixed(1)})`
        : num
      const raw = evidence.VAFS
      const values = Array.isArray(raw) ? raw : String(raw ?? "").split(",").filter((item) => item.trim())
      return [{ caller, detected, frequencies: values.slice(-20).map(frequencyPercent) }]
    })
}

export function brcaExchangeMetrics(record: any) {
  if (!record) {
    return [{ label: "Status", value: "No local BRCA Exchange evidence is available." }]
  }

  const grch38 = record.chr38 && record.pos38
    ? `${record.chr38}:${record.pos38} ${record.ref38 || ""}>${record.alt38 || ""}`.trim()
    : "-"
  return [
    ...objectMetrics(record, [
      { label: "Clinical significance", keys: ["enigma_clinsig"] },
      { label: "References", keys: ["enigma_clinsig_refs"] },
      { label: "Comment", keys: ["enigma_clinsig_comment"] },
    ]),
    { label: "GRCh38", value: grch38, monospace: grch38 !== "-" },
  ]
}
