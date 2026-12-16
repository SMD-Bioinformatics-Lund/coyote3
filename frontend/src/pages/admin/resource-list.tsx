// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

/* eslint-disable react/only-export-components -- shared admin renderers and value helpers are intentionally colocated */
import type { ColumnDef } from "@tanstack/react-table"
import { TableBadge } from "@/components/ui/table-badge"
import { TimeDisplay } from "@/components/ui/time-display"
import { accentColor, configuredValueDescription, valueBadgeClass } from "@/lib/badge-colors"
import { fullDateTime, shortCount } from "@/lib/detail-formatters"
import { cn } from "@/lib/utils"
import type { AdminFormMode, AdminResourceSpec, FormField, FormSpec } from "@/pages/admin/resource-specs"
import { RecordProvenance } from "./RecordProvenance"
import { provenanceLabel, provenanceSearchValue } from "./record-provenance"
import { readFormPath, writeFormPath } from "./form-paths"

export function valueLabel(value: unknown) {
  if (Array.isArray(value)) return value.join(", ")
  if (typeof value === "boolean") return value ? "yes" : "no"
  if (value && typeof value === "object") return JSON.stringify(value)
  return String(value ?? "")
}

export function titleize(value: string) {
  if (value === "record_provenance") return "Created by"
  const resourceLabels: Record<string, string> = {
    is_active: "Status",
    definition_is_active: "Shared status",
    asp_id: "Assay ID",
    asp_ids: "Assays",
    asp_category: "Assay category",
    asp_group: "Assay group",
    asp_family: "Assay family",
    aspc_id: "Configuration ID",
    isgl_id: "Gene list ID",
  }
  if (resourceLabels[value]) return resourceLabels[value]
  return value.replaceAll("_", " ").replace(/\b\w/g, (char) => char.toUpperCase())
}

export function compactList(value: unknown, max = 3) {
  const values = normalizeList(value)
  if (!values.length) return "-"
  const visible = values.slice(0, max).join(", ")
  return values.length > max ? `${visible} +${values.length - max}` : visible
}

export function activeLabel(value: unknown) {
  return value === false ? "inactive" : "active"
}

export function ValueBadge({
  value,
  kind,
  color,
  title,
}: {
  value: string
  kind?: string
  color?: string
  title?: string
}) {
  if (color) {
    const displayColor = accentColor(color)
    return (
      <TableBadge
        title={title || configuredValueDescription(value) || value}
        style={{
          borderColor: `color-mix(in srgb, ${displayColor} 45%, transparent)`,
          backgroundColor: `color-mix(in srgb, ${displayColor} 14%, var(--background))`,
          color: "var(--foreground)",
        }}
      >
        {value}
      </TableBadge>
    )
  }
  return (
    <TableBadge className={valueBadgeClass(value, kind)} title={title || configuredValueDescription(value) || value}>
      {value}
    </TableBadge>
  )
}

export function StatusBadge({ value }: { value: unknown }) {
  const active = value !== false
  return (
    <TableBadge className={cn(
      "rounded-full font-semibold",
      active
        ? "border-pass/40 bg-pass/10 text-pass"
        : "border-muted-foreground/30 bg-muted text-muted-foreground"
    )}>
      {active ? "Active" : "Inactive"}
    </TableBadge>
  )
}

export function MiniBadges({ values, max = 4, kind, roleColors }: { values: unknown; max?: number; kind?: string; roleColors?: Record<string, string> }) {
  const items = normalizeList(values)
  if (!items.length) return <span className="text-muted-foreground">-</span>
  return (
    <div className="flex max-w-[22rem] flex-wrap gap-1">
      {items.slice(0, max).map((item) => (
        <ValueBadge key={item} value={item} kind={kind} color={kind === "role" ? roleColors?.[item] : undefined} />
      ))}
      {items.length > max && (
        <details className="w-full">
          <summary className="cursor-pointer rounded-md py-1.5 type-body-sm font-medium text-link">
            More ({items.length - max})
          </summary>
          <div className="flex flex-wrap gap-1">
            {items.slice(max).map(item => (
              <ValueBadge key={item} value={item} kind={kind} color={kind === "role" ? roleColors?.[item] : undefined} />
            ))}
          </div>
        </details>
      )}
    </div>
  )
}

export function rowId(row: any, spec: AdminResourceSpec) {
  for (const key of spec.idKeys) {
    if (row?.[key]) return String(row[key])
  }
  return String(row?._id ?? "")
}

export function rowDisplayName(row: any, spec: AdminResourceSpec) {
  const displayKeys = [
    "name",
    "username",
    "email",
    "label",
    "display_name",
    "displayname",
    "role_id",
    "permission_id",
    "asp_id",
    "aspc_id",
    "isgl_id",
  ]
  for (const key of displayKeys) {
    if (row?.[key]) return String(row[key])
  }
  return rowId(row, spec) || spec.title
}

export function mutationDisplayName(result: any, fallback: string) {
  const data = result?.data || result || {}
  return String(data?.meta?.sample_name || data?.meta?.resource_name || data?.resource_name || fallback)
}

export function mutationResourceId(result: any, fallback: string) {
  const data = result?.data || result || {}
  return String(data?.meta?.sample_oid || data?.resource_id || fallback)
}

export function defaultForField(field: FormField) {
  if (field.default !== undefined) return field.default
  if (field.display_type === "checkbox") return false
  if (field.display_type === "checkbox-group" || field.display_type === "multi-select") return []
  if (field.display_type?.includes("structured")) return {}
  if (field.data_type === "json") return {}
  if (field.data_type === "list") return []
  return ""
}

export function formStateFromSpec(form: FormSpec | undefined, doc: any) {
  const state: Record<string, any> = {}
  Object.entries(form?.fields || {}).forEach(([key, field]) => {
    state[key] = doc?.[key] !== undefined ? doc[key] : defaultForField(field)
    if (field.display_type === "reporting-structured" && state[key] !== null) {
      let reporting = structuredClone(state[key] || {})
      for (const group of field.groups || []) {
        for (const nested of group.fields) {
          if (readFormPath(reporting, nested.key) === undefined && nested.default !== undefined) {
            reporting = writeFormPath(reporting, nested.key, structuredClone(nested.default))
          }
        }
      }
      state[key] = reporting
    }
  })
  return state
}

export function normalizeList(value: any) {
  if (Array.isArray(value)) return value.map(optionValue).filter(Boolean)
  if (typeof value === "string") {
    return value
      .split(/\n|,/)
      .map((item) => item.trim())
      .filter(Boolean)
  }
  return []
}

export type ResourceListFilter = {
  field: string
  label: string
  allLabel: string
}

export function resourceFilterValues(row: any, field: string) {
  if (field === "is_active") return [row?.is_active === false ? "false" : "true"]
  const value = row?.[field]
  const values = Array.isArray(value) ? value : [value]
  return values.map((item) => String(item ?? "").trim()).filter(Boolean)
}

export function resourceFilterOptionLabel(field: string, value: string) {
  if (field === "is_active") return value === "false" ? "Inactive" : "Active"
  if (field === "auth_type") return titleize(value)
  return value
}

export function rowMatchesResourceFilters(
  row: any,
  definitions: ResourceListFilter[],
  selections: Record<string, string>
) {
  return definitions.every(({ field }) => {
    const selected = selections[field]
    return !selected || resourceFilterValues(row, field).includes(selected)
  })
}

export function optionValue(option: any) {
  if (option && typeof option === "object") {
    return String(option.value ?? option.id ?? option.key ?? option.permission_id ?? option.role_id ?? option.name ?? "")
  }
  return String(option ?? "")
}

export function optionLabel(option: any) {
  if (option && typeof option === "object") {
    return String(option.label ?? option.name ?? option.permission_id ?? option.role_id ?? option.value ?? "")
  }
  return String(option ?? "")
}

export function optionDescription(option: any) {
  if (!option || typeof option !== "object") return ""
  return String(option.description ?? option.category ?? "")
}

export function optionsForDependency(field: FormField, formValues?: Record<string, any>) {
  if (field.options_from_field) return normalizeList(formValues?.[field.options_from_field])
  const dependency = field.options_by_field
  if (!dependency) return null
  const selectedDependencies = normalizeList(formValues?.[dependency.field])
  if (!selectedDependencies.length && dependency.allow_unselected) return field.options || []
  const options = selectedDependencies.flatMap((value) => dependency.values[value.toLowerCase()] || [])
  const inputDependency = field.options_require_inputs
  const inputs = new Set(normalizeList(formValues?.[inputDependency?.field || ""]))
  const seen = new Set<string>()
  return options.filter((option) => {
    const value = optionValue(option)
    if (inputDependency && !(inputDependency.values[value] || []).some((input) => inputs.has(input))) return false
    if (!value || seen.has(value)) return false
    seen.add(value)
    return true
  })
}

export function coerceFieldValue(field: FormField, value: any) {
  if (field.display_type === "assay-access") return Array.isArray(value) ? value : []
  if (field.readonly && value === "") return undefined
  if (field.display_type === "checkbox") return Boolean(value)
  if (field.display_type === "checkbox-group" || field.display_type === "multi-select" || field.data_type === "list") return normalizeList(value)
  if (field.data_type === "int" || field.data_type === "float") {
    if (value === "" || value === null || value === undefined) return undefined
    if ((typeof value !== "number" && typeof value !== "string") || String(value).trim() === "") return value
    const numeric = Number(value)
    // Preserve invalid input for contract validation instead of truncating it or
    // serializing NaN as null, which could clear an optional saved setting.
    if (!Number.isFinite(numeric) || (field.data_type === "int" && !Number.isSafeInteger(numeric))) return value
    return numeric
  }
  return value
}

export function submitPayload(form: FormSpec | undefined, values: Record<string, any>, mode: Exclude<AdminFormMode, "view">) {
  const payload: Record<string, any> = {}
  Object.entries(form?.fields || {}).forEach(([key, field]) => {
    if (field.readonly || field.readonly_mode?.includes(mode)) return
    if (field.display_type === "password" && !values[key]) return
    const value = coerceFieldValue(field, values[key])
    if (value !== undefined) payload[key] = value
  })
  return payload
}

export function fieldLabel(key: string, field?: FormField) {
  return field?.label || titleize(key)
}

/** Decode complete JSON containers while preserving unfinished cell text for editing. */
export function parseCellValue(value: string): unknown {
  const trimmed = value.trim()
  if (!trimmed) return ""
  if (trimmed === "true") return true
  if (trimmed === "false") return false
  if (!Number.isNaN(Number(trimmed)) && /^-?\d+(\.\d+)?$/.test(trimmed)) return Number(trimmed)
  if (trimmed.startsWith("[") || trimmed.startsWith("{")) {
    try {
      return JSON.parse(trimmed) as unknown
    } catch {
      return trimmed
    }
  }
  return trimmed
}

const identityDisplayFields: Record<string, string[]> = {
  permission_id: ["label"], role_id: ["label"], username: ["fullname"],
  asp_id: ["name", "display_name"], aspc_id: ["name", "display_name"], isgl_id: ["name", "displayname"],
}

export function adminColumnTitle(field: string) {
  const labels: Record<string, string> = { permission_id: "Permission", role_id: "Role", username: "User", asp_id: "Assay", aspc_id: "Configuration", isgl_id: "Gene list", updated_by: "Updated by" }
  return labels[field] || titleize(field)
}

export function adminTableColumns(
  fields: string[],
  primaryIdentifier: string,
  roleColors: Record<string, string> = {},
): ColumnDef<Record<string, unknown>>[] {
  return fields.map((field) => ({
    id: field,
    header: adminColumnTitle(field),
    accessorFn: (row) => adminExportValue(field, row),
    cell: ({ row }) => adminCell(field, row.original, {
      roleColors,
      primaryIdentifier: field === primaryIdentifier,
    }),
    meta: {
      exportValue: (row: Record<string, unknown>) => adminExportValue(field, row),
      cellClassName: field === "permissions" ? "min-w-64" : undefined,
    },
  }))
}

export function adminFields(preferred: string[], rows: any[]) {
  const seen = new Set<string>()
  const hidden = new Set(["_id", "id", "version_history", "created_by", "updated_by", "installed_by", "system_managed", "system_installed", "record_provenance"])
  // With no records, use the resource's declared columns and the same
  // composite identity headers used by the populated list.
  const rowHas = (key: string) => !rows.length || rows.some((row) => row?.[key] !== undefined)
  for (const key of ["created_on", "created_at", "updated_on", "updated_at"]) hidden.add(key)
  if (rowHas(preferred[0])) {
    for (const key of identityDisplayFields[preferred[0]] || []) hidden.add(key)
  }
  const selected = preferred.filter((key) => !hidden.has(key) && rowHas(key) && !seen.has(key) && seen.add(key))
  if (selected.length >= 5) return [...selected, "record_provenance", "updated_by"]
  for (const key of rows.flatMap((row) => Object.keys(row || {}))) {
    if (selected.length >= 8) break
    if (seen.has(key) || hidden.has(key) || key.startsWith("_rev")) continue
    if (rowHas(key)) {
      seen.add(key)
      selected.push(key)
    }
  }
  return [...selected, "record_provenance", "updated_by"]
}

export function adminCell(
  field: string,
  row: any,
  context?: { roleColors?: Record<string, string>; primaryIdentifier?: boolean },
) {
  const value = row?.[field]
  if (field === "record_provenance") return <RecordProvenance record={row} />
  if (field === "updated_by") return <RecordProvenance record={row} kind="updated" />
  if (context?.primaryIdentifier && identityDisplayFields[field]) {
    const display = identityDisplayFields[field].map((key) => row[key]).find((entry) => typeof entry === "string" && entry.trim())
    return <div className="min-w-32 max-w-80 whitespace-normal break-words [overflow-wrap:anywhere]">
      <span className="block font-semibold text-foreground">{display || valueLabel(value) || "-"}</span>
      {display && display !== value && <span className="block type-meta text-muted-foreground">{valueLabel(value)}</span>}
    </div>
  }
  if (field === "description") return <span className="block min-w-48 max-w-lg whitespace-pre-wrap break-words text-sm [overflow-wrap:anywhere]">{valueLabel(value) || "-"}</span>
  if (["created_on", "updated_on", "last_login", "time_added", "created_at", "updated_at"].includes(field)) {
    return <TimeDisplay value={value} className="text-sm font-normal" />
  }
  if (field === "is_active") return <StatusBadge value={value} />
  if (field === "paired") {
    return <ValueBadge value={value ? "Paired" : "Unpaired"} kind={value ? "status" : "warning"} />
  }
  if (field === "reported") {
    return <ValueBadge value={value ? "Reported" : "Unreported"} kind={value ? "status" : "warning"} />
  }
  if (field === "data_counts") {
    const counts = value && typeof value === "object" && !Array.isArray(value) ? value : {}
    const numericLabels: Record<string, string> = {
      snvs: "SNV",
      cnvs: "CNV",
      fusions: "Fusion",
      translocations: "Transloc",
    }
    const booleanLabels: Record<string, string> = {
      cov: "Cov",
      coverage: "Coverage",
      hrd: "HRD",
      msi: "MSI",
      tmb: "TMB",
      expression: "Expression",
      classification: "Classification",
      qc: "QC",
      rna_expr: "Expr",
      rna_expression: "Expr",
      rna_class: "Class",
      rna_classification: "Class",
      rna_qc: "QC",
      pgx: "PGx",
    }
    const badges = [
      ...Object.entries(numericLabels)
        .filter(([key]) => Number(counts[key] || 0) > 0)
        .map(([key, label]) => `${label} ${shortCount(Number(counts[key]))}`),
      ...Object.entries(booleanLabels)
        .filter(([key]) => counts[key] === true || (["hrd", "msi", "tmb"].includes(key) && Number(counts[key]) > 0))
        .map(([, label]) => label),
    ]
    return <MiniBadges values={badges} max={6} />
  }
  if (field === "email") {
    const email = String(value || "")
    if (!email) return <span className="text-muted-foreground">-</span>
    return (
      <a className="link-text text-sm font-semibold" href={`mailto:${email}`} title={`Email ${email}`}>
        {email}
      </a>
    )
  }
  if (["role_id", "primary_role"].includes(field)) {
    const role = String(value || "")
    return role ? <ValueBadge value={role} kind="role" color={context?.roleColors?.[role] || row?.color} /> : <span className="text-muted-foreground">-</span>
  }
  if (field === "auth_type") {
    return <MiniBadges values={value} kind="auth" max={3} />
  }
  if (field === "roles") {
    return <MiniBadges values={value} kind="role" roleColors={context?.roleColors} max={4} />
  }
  if (field === "list_type") {
    return <MiniBadges values={value} kind="list_type" max={5} />
  }
  if (["asp_category", "asp_group", "asp_family", "platform", "environment", "profile", "diagnosis_id", "asp_category", "ingest_status"].includes(field)) {
    const label = String(value || "")
    return label ? <ValueBadge value={label} /> : <span className="text-muted-foreground">-</span>
  }
  if (["permissions", "tags", "asp_ids", "asp_groups", "analysis_types", "analysis_intents"].includes(field)) {
    const kind = field === "asp_groups" ? "assay_group" : ["analysis_types", "analysis_intents"].includes(field) ? "analysis" : undefined
    return <MiniBadges values={value} max={field === "permissions" ? 5 : 4} kind={kind} />
  }
  if (typeof value === "boolean") return <StatusBadge value={value} />
  if (value && typeof value === "object") return <span className="text-sm text-muted-foreground">{Array.isArray(value) ? compactList(value) : "Configured"}</span>
  return (
    <span
      className={cn(
        "block max-w-[24rem] wrap-anywhere type-body-sm",
        context?.primaryIdentifier ? "font-semibold text-foreground" : "font-normal",
      )}
      title={valueLabel(value)}
    >
      {valueLabel(value) || "-"}
    </span>
  )
}

export function adminExportValue(field: string, row: any) {
  if (field === "record_provenance") return provenanceLabel(row)
  const value = row?.[field]
  if (["created_on", "updated_on", "last_login", "time_added", "created_at", "updated_at"].includes(field)) return fullDateTime(value)
  if (field === "is_active") return activeLabel(value)
  if (Array.isArray(value)) return value.join("; ")
  if (value && typeof value === "object") return JSON.stringify(value)
  return valueLabel(value)
}

/** Include labels rendered alongside resource identifiers when searching a table column. */
export function adminSearchValue(field: string, row: Record<string, unknown>) {
  if (field === "record_provenance") return provenanceSearchValue(row)
  if (field === "updated_by") return provenanceSearchValue(row, "updated")
  return [adminExportValue(field, row), ...(identityDisplayFields[field] || []).map(key => row[key])]
}
