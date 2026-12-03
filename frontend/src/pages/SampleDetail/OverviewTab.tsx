// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState } from "react"
import { Button } from "@/components/ui/button"
import { FiltersSidebar } from "./FiltersSidebar"
import { MissingMetadataCell } from "./MissingMetadataCell"
import { SampleSexBadge } from "@/components/detail/SampleSexBadge"
import { Surface } from "@/components/ui/surface"
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from "@/components/ui/table"
import { TimeDisplay } from "@/components/ui/time-display"
import { VepVersionBadge } from "@/components/ui/vep-version-badge"
import { api } from "@/lib/api"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { notifyActionError, notifySuccess } from "@/lib/notifications"
import { apiPath } from "@/lib/runtime-paths"
import {
  sampleArtifactCountLabel,
  sampleArtifactPresentation,
  sampleArtifactStatus,
} from "@/lib/sample-artifact-ui"
import { sampleDiagnosis, sampleReported } from "@/lib/sample-shape"
import { SampleGeneSettings, SettingsCard } from "@/pages/SampleDetail/SampleGeneSettings"
import { invalidateSampleQueries } from "./sample-queries"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { icon as appIcon } from "@/lib/assets"
import { ConfigurationApplyButton, type ConfigurationApplication } from "./ConfigurationApplyButton"
import { Link } from "react-router-dom"
import { displayValue, fileItems, formatFileSize, formatPurityPercentage, overviewFilterGroups, reportItems } from "./overview-data"
import { StatusPill } from "./OverviewStatusPill"

const specimenFields = [
  ["ID", "id"], ["Clarity ID", "clarity_id"], ["Pool ID", "clarity_pool_id"],
  ["Sequencing run", "sequencing_run"], ["Reads", "reads"], ["BAM", "bam"],
  ["BAI", "bai"], ["FFPE", "ffpe"], ["Purity", "purity"],
] as const

function ffpeLabel(value: boolean | null | undefined) {
  if (value === true) return "Yes"
  if (value === false) return "No"
  return "Not recorded"
}

export function OverviewTab({ sampleId, sample, context }: { sampleId: string; sample: any; context?: any }) {
  const queryClient = useQueryClient()
  const access = useCurrentUserAccess()
  const applyLatestAspc = useMutation({
    mutationFn: (request: ConfigurationApplication) => api.post(`/samples/${sampleId}/aspc/apply-latest`, request).then((response) => response.data),
    onSuccess: () => {
      invalidateSampleQueries(queryClient, sampleId)
      notifySuccess("Latest assay configuration applied", "The sample now uses the latest assay configuration.", "Assay configuration", { type: "sample", id: sampleId, name: sample?.name || sampleId })
    },
    onError: (error) => notifyActionError("Unable to apply latest assay configuration", error, "Assay configuration", { type: "sample", id: sampleId, name: sample?.name || sampleId }),
  })
  const verificationSample = context?.verification_sample_used || sample?.verification_sample_used
  const files = fileItems(context)
  const mayEdit = hasPermission(access.data, "sample:edit:own")
  const editable = { sampleId, version: sample?.version, mayEdit }
  const [editingFilters, setEditingFilters] = useState<string | null>(null)
  const reports = reportItems(sample)
  const diagnosis = context?.diagnosis_display_name || sampleDiagnosis(sample)
  const version = String(sample?.pipeline_version ?? "").trim()
  const pipelineVersion = version && !/^(?:unknown|not[ _-]provided)$/i.test(version)
    ? ` (${/^v/i.test(version) ? version : `v${version}`})`
    : ""
  const filterGroups = overviewFilterGroups(sample, context)
  const resolution = context?.assay_config?.aspc_resolution ?? sample?.aspc_resolution
  const databaseVersions = Object.entries(sample?.database_versions || {})
    .filter(([, value]) => value !== null && value !== undefined && value !== "")
  const configId = context?.aspc_update?.current_aspc_id || context?.assay_config?.aspc_id
  const configVersion = context?.aspc_update?.current_version ?? context?.assay_config?.version
  const metadataGroups = [
    { title: "Analysis", icon: appIcon.dna, fields: [
      { label: "Type", value: sample?.asp_category || sample?.asp_family ? <>
        {sample?.asp_category && <StatusPill tone="blue">{String(sample.asp_category).toUpperCase()}</StatusPill>}
        {sample?.asp_family && <StatusPill tone="blue">{sample.asp_family}</StatusPill>}
      </> : null },
      { label: "Sex", value: sample?.sex ? <SampleSexBadge sex={sample.sex} /> : "Not recorded" },
      { label: "Sequencing", value: <>
        <MissingMetadataCell {...editable} section="sample" field="platform" label="platform" value={sample?.platform}>
          {sample?.platform ? <StatusPill tone="green">{sample.platform}</StatusPill> : "Platform -"}
        </MissingMetadataCell>
        <MissingMetadataCell {...editable} section="sample" field="read_mode" label="read mode" value={sample?.read_mode}>
          {sample?.read_mode ? <StatusPill tone="green">{sample.read_mode}</StatusPill> : "Read mode -"}
        </MissingMetadataCell>
      </> },
      { label: "Reference", value: sample?.genome_build ? <StatusPill>{`GRCh${sample.genome_build}`}</StatusPill> : null },
      { label: "Environment", value: sample?.environment ? <StatusPill tone="yellow">{sample.environment}</StatusPill> : null },
    ] },
    { title: "Workflow", icon: appIcon.workflow, fields: [
      { label: "Assay", value: sample?.asp_id ? <StatusPill tone="blue">{sample.asp_id}</StatusPill> : null },
      { label: "Diagnosis", value: diagnosis ? <StatusPill tone="blue">{diagnosis}</StatusPill> : "Not recorded" },
      { label: "Configuration", value: configId ? <StatusPill tone="blue">{configId}{configVersion ? ` v${configVersion}` : ""}</StatusPill> : null },
      { label: "Pipeline", value: <>
        <MissingMetadataCell {...editable} section="sample" field="pipeline" label="pipeline" value={sample?.pipeline}>
          {sample?.pipeline ? <StatusPill tone="blue">{sample.pipeline}{pipelineVersion}</StatusPill> : "-"}
        </MissingMetadataCell>
        {!version && mayEdit && <MissingMetadataCell {...editable} section="sample" field="pipeline_version" label="pipeline version" value={sample?.pipeline_version}>Version -</MissingMetadataCell>}
        {!sample?.pipeline && pipelineVersion && <StatusPill>{pipelineVersion.trim()}</StatusPill>}
      </> },
      { label: "Reporting", value: sampleReported(sample) ? <StatusPill tone="blue">Reported</StatusPill> : null },
    ] },
  ]

  return (
    <div className="sample-overview space-y-1.5">
      {context?.overview_warning && (
        <Surface as="section" variant="card" role="status" className="border-warn/35 p-3 text-sm">
          <strong>Showing saved sample settings.</strong>{" "}{context.overview_warning}
        </Surface>
      )}
      {resolution?.used_base_configuration && (
        <Surface as="section" variant="card" className="flex items-start gap-2 border-warn/35 bg-card/95 p-3 text-sm">
          <appIcon.alertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-warn" />
          <div className="min-w-0">
            <strong className="text-warn">Base configuration in use.</strong>{" "}
            <span className="text-muted-foreground">
              {resolution.warning || "No diagnosis-specific assay configuration is active."}{" "}
              Requested diagnosis: <strong className="text-foreground">{resolution.requested_diagnosis_id || sample?.diagnosis_id || "Not recorded"}</strong>.
            </span>
          </div>
        </Surface>
      )}

      <div className="overview-summary-grid">
        <SettingsCard title="Sample Meta" className="sample-meta-card">
          {metadataGroups.filter((group) => group.fields.some((field) => field.value !== null))
            .map(({ title, icon: Icon, fields }) => <section key={title} className="sample-meta-group" aria-label={title}>
              <h3 className="sample-meta-group-title type-label"><Icon className="size-3.5" aria-hidden="true" />{title}</h3>
              <dl className="sample-meta-fields">
                {fields.filter((field) => field.value !== null).map((field) => <div key={field.label}>
                  <dt className="type-meta">{field.label}</dt>
                  <dd className="type-body-sm">{field.value}</dd>
                </div>)}
              </dl>
            </section>)}
          {context?.aspc_update?.available && (
            <div className="mt-3 rounded-lg border border-primary/25 bg-primary/5 p-2">
              <p className="text-xs font-semibold">Newer assay configuration available: {context.aspc_update.latest_aspc_id}{context.aspc_update.latest_version ? ` v${context.aspc_update.latest_version}` : ""}</p>
              {mayEdit && <ConfigurationApplyButton sampleId={sampleId} pending={applyLatestAspc.isPending} apply={applyLatestAspc.mutateAsync} />}
            </div>
          )}
        </SettingsCard>

        <SettingsCard title="Case and Control" className="sample-meta-card">
          <div className="sample-meta-fields">
            <Table density="compact" className="overview-specimens">
              <TableHeader>
                <TableRow>
                  <TableHead className="w-1/4 border-r border-border">Field</TableHead>
                  <TableHead className="bg-pass/8 text-pass border-r-2 border-border">Case</TableHead>
                  <TableHead className="bg-tier3/8 text-tier3">Control</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {specimenFields.map(([label, field], row) => (
                  <TableRow key={field}>
                    <TableHead scope="row" className="border-t border-r border-border bg-muted/35 text-left font-semibold">{label}</TableHead>
                    {(["case", "control"] as const).map(section => {
                      if (section === "control" && !sample?.paired) return row === 0
                        ? <TableCell key={section} rowSpan={specimenFields.length} className="align-top text-muted-foreground">Not paired</TableCell> : null
                      const value = field === "id" ? sample?.[section]?.id || sample?.[`${section}_id`] : sample?.[section]?.[field]
                      const text = field === "ffpe" ? ffpeLabel(value)
                        : field === "purity" ? formatPurityPercentage(value) : displayValue(value)
                      return <TableCell key={section} className={section === "case"
                        ? "border-t border-r border-border bg-pass/5" : "border-t border-border bg-tier3/5"}>
                        <MissingMetadataCell {...editable} section={section} field={field} label={label} value={value}>{text}</MissingMetadataCell>
                      </TableCell>
                    })}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </SettingsCard>

        <SettingsCard title={`Files & QC (${String(sample?.asp_category || "-").toUpperCase()})`} className="sample-meta-card overview-files">
          <div className="sample-meta-fields divide-y divide-border">
            {files.length ? files.map((file: any, index: number) => (
              <article key={file.key || file.path || index} className="flex items-start justify-between gap-2 px-2 py-1.5">
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="text-sm font-semibold">{sampleArtifactPresentation(file.analysis_type, file.key).label}</span>
                    <StatusPill tone={file.required ? "blue" : "muted"}>{file.required ? "Required" : "Optional"}</StatusPill>
                    <StatusPill tone="muted">{formatFileSize(file.size_bytes) ?? "Size unknown"}</StatusPill>
                    {sampleArtifactCountLabel(file.analysis_type, file.data_count) && (
                      <StatusPill tone="green">{sampleArtifactCountLabel(file.analysis_type, file.data_count)}</StatusPill>
                    )}
                  </div>
                  <p className={`mt-0.5 break-all type-meta ${file.path && file.exists === false ? "text-fail" : "text-muted-foreground"}`}>
                    {file.path || sampleArtifactPresentation(file.analysis_type, file.key).missingMessage}
                  </p>
                  {file.registered_on && <div className="type-meta text-muted-foreground">Registered <TimeDisplay value={file.registered_on} mode="full" /></div>}
                  {file.checksum && (
                    <p className="mt-0.5 break-all type-meta text-muted-foreground">
                      checksum {file.checksum}
                    </p>
                  )}
                </div>
                <StatusPill tone={sampleArtifactStatus(file.availability).tone}>
                  {sampleArtifactStatus(file.availability).label}
                </StatusPill>
              </article>
            )) : <p className="px-2 py-1.5 text-sm text-muted-foreground">No assay-configured files for this sample.</p>}
          </div>
        </SettingsCard>
      </div>

      <div className="overview-provenance">
        <Surface as="section" className="px-2 py-1.5" aria-label="Record history">
          <h3 className="sample-meta-group-title type-label"><appIcon.userRound className="size-3.5" />Record history</h3>
          <dl className="overview-version-list type-body-sm">
            <div><dt>Created by</dt><dd>{sample?.created_by || "Unknown"}</dd></div>
            <div><dt>Updated by</dt><dd>{sample?.updated_by || "Unknown"}</dd></div>
          </dl>
        </Surface>
        <Surface as="section" className="px-2 py-1.5" aria-label="Database versions">
          <h3 className="sample-meta-group-title type-label"><appIcon.database className="size-3.5" />Database versions</h3>
          {databaseVersions.length ? <dl className="overview-version-list">
            {databaseVersions.map(([key, value]) => <div key={key}>
              <dt className={key === "vep" ? "sr-only" : "type-meta"}>{key === "vep" ? "VEP" : key}</dt>
              <dd>{key === "vep" ? <VepVersionBadge version={value} /> : <StatusPill>{displayValue(value)}</StatusPill>}</dd>
            </div>)}
          </dl> : <p className="type-meta text-muted-foreground">Not recorded</p>}
        </Surface>
      </div>

      {reports.length > 0 && (
        <SettingsCard title="Saved Reports">
          <div className="grid gap-2 md:grid-cols-2 xl:grid-cols-3">
            {reports.map((report: any, index: number) => {
              const reportId = report?._id || report?.id || report?.report_id || report?.report_num || index
              const label = report?.report_name || report?.file || report?.report_id || `Report ${index + 1}`
              return (
                <div key={String(reportId)} className="content-item p-3">
                  <p className="break-all text-sm font-semibold">{label}</p>
                  <TimeDisplay
                    value={report?.created_at || report?.time_created || report?.date}
                    mode="full"
                    className="mt-1 text-xs text-muted-foreground"
                  />
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Link to={`/samples/${sample?.name || sampleId}/reports/${reportId}`} className="rounded-lg bg-primary px-3 py-1.5 text-xs font-bold text-primary-foreground">
                      View
                    </Link>
                    <a href={apiPath(`/samples/${sample?.name || sampleId}/reports/${reportId}/download`)} className="rounded-lg border border-border px-3 py-1.5 text-xs font-bold hover:bg-muted">
                      Download
                    </a>
                  </div>
                </div>
              )
            })}
          </div>
        </SettingsCard>
      )}

      <SampleGeneSettings key={sampleId} sampleId={sampleId} sample={sample} context={context} />
      <SettingsCard title="Configured Filters" className="sample-meta-card">
        <div className="configured-filter-grid">
          {filterGroups.length ? filterGroups.map((group) => {
            const Icon = group.key === "cnv" ? appIcon.layers
              : group.key === "coverage" ? appIcon.chartNoAxesCombined
              : group.key.includes("snv") ? appIcon.dna : appIcon.network
            return <section key={group.key} aria-labelledby={`filter-group-${group.key}`}
              data-fact-columns={group.rows.filter(([, value]) => !Array.isArray(value)).length > 4 ? 3 : 2}
              className="content-item configured-filter-card">
              <header className="configured-filter-heading">
                <span className="configured-filter-icon"><Icon className="size-4" aria-hidden="true" /></span>
                <h3 id={`filter-group-${group.key}`} className="type-card-title text-foreground">{group.label}</h3>
                {mayEdit && !context?.overview_warning && editingFilters === null && <Button
                  type="button" className="ml-auto size-7" variant="ghost" size="icon"
                  aria-label={`Edit ${group.label}`} onClick={() => setEditingFilters(group.key)}>
                  <appIcon.pencilLine className="size-3.5" />
                </Button>}
              </header>
              {mayEdit && !context?.overview_warning && editingFilters === group.key
                ? <div className="p-2"><FiltersSidebar sampleId={sampleId} sample={sample} context={context}
                    activeTab={group.key === "coverage" ? "coverage" : `${group.key}s`}
                    intent={group.key === "germline-snv" ? "germline" : "somatic"}
                    sectionHeading={group.label} inline showConfigurationUpdate={false}
                    onClose={() => setEditingFilters(null)} /></div>
                : <dl className="configured-filter-fields">
                {group.rows.map(([label, rowValue]) => (
                  <div key={label} className={`configured-filter-field ${Array.isArray(rowValue) ? "is-list" : ""}`}>
                    <dt className="type-meta text-muted-foreground">{label}</dt>
                    <dd className="type-body-sm text-foreground">
                      {Array.isArray(rowValue) && rowValue.length > 0
                        ? <ul className="configured-filter-tokens" aria-label={label}>
                          {rowValue.map((value, index) => <li key={index} className="configured-filter-token">{String(value ?? "")}</li>)}
                        </ul>
                        : <span className="type-numeric font-semibold">{displayValue(rowValue)}</span>}
                    </dd>
                  </div>
                ))}
              </dl>}
            </section>
          }) : <p className="type-body-sm text-muted-foreground">No configurable filters apply to the enabled analyses for this sample.</p>}
        </div>
      </SettingsCard>

      {verificationSample && (
        <section className="paper-inset rounded-xl px-3 py-2">
          <h2 className="text-base font-semibold uppercase tracking-wide text-foreground">Verification Sample</h2>
          <p className="type-body-sm mt-2 font-semibold text-warn">
            Verification sample used: {verificationSample}
          </p>
        </section>
      )}
    </div>
  )
}
