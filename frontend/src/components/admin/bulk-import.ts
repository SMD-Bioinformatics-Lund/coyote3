// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { parseDocument } from "yaml"
import { configurationContent } from "@/lib/configuration-transfer"

export const BULK_LIMIT = 100
export const BULK_BYTES = 1024 * 1024
export type BulkRecord = Record<string, unknown>
export type BulkKind = "diagnoses" | "assay-groups" | "assay-diagnoses" | "asp" | "aspc" | "genelists" | "reporting-rules"

export const bulkDefinitions = {
  "reporting-rules": {
    permission: "clinical_rules:draft", identity: "scope.asp_id,scope.diagnosis_id,scope.language",
    example: { schema_version: 1, scope: { asp_id: "example-panel", diagnosis_id: "base", language: "sv", analyte: "dna" }, name: "Example report rules", analysis_declarations: {}, terminology: {}, blocks: [], bulk_annotation_rules: [], test_cases: [], references: [] },
    required: ["scope", "name"],
  },
  "assay-diagnoses": {
    permission: "assay.panel:edit", identity: "diagnosis_id",
    example: { diagnosis_id: "example-diagnosis", display_name: "Example diagnosis", description: "", is_active: true },
    required: ["diagnosis_id", "display_name"],
  },
  diagnoses: {
    permission: "assay.panel:edit", identity: "diagnosis_id",
    example: { diagnosis_id: "example-diagnosis", display_name: "Example diagnosis", description: "Replace with your diagnosis description", is_active: true, asp_ids: [] },
    required: ["diagnosis_id", "display_name"],
  },
  "assay-groups": {
    permission: "assay.panel:edit", identity: "group_id",
    example: { group_id: "example-group", display_name: "Example group", description: "Replace with your clinical group description", parent_group_id: null },
    required: ["group_id", "display_name"],
  },
  asp: { permission: "assay.panel:create", identity: "asp_id" },
  aspc: { permission: "assay.config:create", identity: "asp_id,diagnosis_id,environment" },
  genelists: { permission: "gene_list.insilico:create", identity: "isgl_id" },
} as const

export function identityParts(record: BulkRecord, identity: string): unknown[] {
  return identity.split(",").map(path => path.split(".").reduce<unknown>((value, key) =>
    value && typeof value === "object" ? (value as BulkRecord)[key] : undefined, record))
}

/** Read a single resource or bounded list without unsafe YAML or discarded keys. */
export function parseBulkFile(text: string, filename: string, keys: string[], required: string[], identity: string, seen = new Set<string>()): BulkRecord[] {
  if (new TextEncoder().encode(text).length > BULK_BYTES) throw new Error("File must be no larger than 1 MiB")
  if (!/\.(json|ya?ml)$/i.test(filename)) throw new Error("Choose a JSON or YAML file")
  let value: unknown
  if (/\.json$/i.test(filename)) value = JSON.parse(text)
  else {
    const document = parseDocument(text, { schema: "core", uniqueKeys: true })
    const problem = document.errors[0] ?? document.warnings[0]
    if (problem) throw new Error(`Invalid YAML: ${problem.message}`)
    value = document.toJS({ maxAliasCount: 0 })
  }
  if (value !== null && typeof value === "object" && !Array.isArray(value)) value = [value]
  if (!Array.isArray(value) || !value.length || value.length > BULK_LIMIT) throw new Error(`Provide one record or a list of 1–${BULK_LIMIT} records`)
  return value.map((record: unknown, index) => {
    if (!record || typeof record !== "object" || Array.isArray(record)) throw new Error(`Row ${index + 1}: expected an object`)
    const item = configurationContent(record) as BulkRecord
    const unknown = Object.keys(item).filter((key) => !keys.includes(key))
    if (unknown.length) throw new Error(`Row ${index + 1}: unsupported keys: ${unknown.join(", ")}`)
    const missing = required.filter((key) => item[key] == null || item[key] === "")
    if (missing.length) throw new Error(`Row ${index + 1}: missing required keys: ${missing.join(", ")}`)
    const parts = identityParts(item, identity)
    if (parts.some((id) => typeof id !== "string" || !id.trim())) throw new Error(`Row ${index + 1}: ${identity} must contain nonempty strings`)
    const id = parts.join(" / ")
    const canonical = JSON.stringify(parts.map((id) => String(id).trim().toLowerCase()))
    if (seen.has(canonical)) throw new Error(`Row ${index + 1}: duplicate ${identity}: ${id}`)
    seen.add(canonical)
    return item
  })
}

/** Validate the whole selection before offering any records for installation. */
export async function readBulkFiles(files: File[], keys: string[], required: string[], identity: string): Promise<BulkRecord[]> {
  if (files.length > BULK_LIMIT) throw new Error(`Select at most ${BULK_LIMIT} records per upload`)
  const seen = new Set<string>()
  const records: BulkRecord[] = []
  for (const file of files) {
    try {
      if (file.size > BULK_BYTES) throw new Error("File must be no larger than 1 MiB")
      records.push(...parseBulkFile(await file.text(), file.name, keys, required, identity, seen))
      if (records.length > BULK_LIMIT) throw new Error(`Select at most ${BULK_LIMIT} records per upload`)
    } catch (error) {
      throw new Error(`${file.name}: ${displayError(error, "Unable to read file")}`)
    }
  }
  return records
}
