// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

type SampleRouteIdentity = {
  name?: unknown
  sample_name?: unknown
  _id?: unknown
  id?: unknown
} | null | undefined

export function sampleUrlKey(sample: SampleRouteIdentity, fallback?: unknown) {
  const key = sample?.name || sample?.sample_name || fallback || sample?._id || sample?.id
  return encodeURIComponent(String(key || ""))
}

export function sampleDetailPath(sample: SampleRouteIdentity, fallback?: unknown) {
  return `/samples/${sampleUrlKey(sample, fallback)}`
}

const findingSections = ["snvs", "germline-snvs", "cnvs", "translocations", "fusions", "rna-analysis"] as const
export type FindingSectionId = (typeof findingSections)[number]
const sectionIds = new Set<string>(findingSections)

export function isFindingSection(tab: string): tab is FindingSectionId {
  return sectionIds.has(tab)
}

/** Build a workspace URL from an encoded sample key and retain per-table settings. */
export function sampleWorkspacePath(sampleKey: string, tab: string, current?: URLSearchParams) {
  const params = new URLSearchParams(current)
  if (tab === "findings") params.delete("tab")
  else params.set("tab", tab)
  if (tab === "germline-snvs") params.set("intent", "germline")
  else params.delete("intent")
  const search = params.toString()
  return `/${(tab === "findings" || isFindingSection(tab)) ? "findings" : "samples"}/${sampleKey}${search ? `?${search}` : ""}`
}

export function sampleDetailTabPath(sample: SampleRouteIdentity, fallback: unknown, tab: string) {
  return sampleWorkspacePath(sampleUrlKey(sample, fallback), tab)
}

export type FindingType = "variant" | "cnv" | "fusion" | "translocation"

export function findingDetailPath(sampleKey: string, type: FindingType, findingId: unknown) {
  return `/findings/${sampleKey}/${type === "variant" ? "snv" : type}/${encodeURIComponent(String(findingId ?? ""))}`
}

export function sampleFindingPath(sample: SampleRouteIdentity, fallback: unknown, type: FindingType, findingId: unknown) {
  return findingDetailPath(sampleUrlKey(sample, fallback), type, findingId)
}
