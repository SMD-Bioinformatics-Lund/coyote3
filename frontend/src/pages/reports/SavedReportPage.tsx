// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Notice } from "@/components/ui/notice"
import { Surface } from "@/components/ui/surface"
import { useMemo } from "react"
import { useQuery } from "@tanstack/react-query"
import type { ColumnDef } from "@tanstack/react-table"
import { Link, useParams } from "react-router-dom"
import { icon } from "@/lib/assets"
import { DataTable } from "@/components/data-table/DataTable"
import { AppLoader } from "@/components/layout/AppLoader"
import { PageShell } from "@/components/layout/PageShell"
import { ReportHtmlFrame } from "@/components/reports/ReportHtmlFrame"
import { TableBadge } from "@/components/ui/table-badge"
import { TimeDisplay } from "@/components/ui/time-display"
import { api } from "@/lib/api"
import { apiPath } from "@/lib/runtime-paths"
import { TierBadge } from "@/lib/variant-ui"

type ReportFinding = Record<string, any>

type SavedReportContext = {
  sample_id: string
  report_id: string
  report_name?: string | null
  asp_id?: string | null
  diagnosis_id?: string | null
  environment?: string | null
  author?: string | null
  time_created?: string | null
  finding_count: number
  analysis_counts: Record<string, number>
  findings: ReportFinding[]
}

function findingIdentity(finding: ReportFinding) {
  return finding.variant || finding.hgvsp || finding.hgvsc || finding.genomic || finding.simple_id || finding.cnv || finding.fusion || finding.translocation || "-"
}

function findingGenes(finding: ReportFinding) {
  if (finding.gene1 && finding.gene2) return `${finding.gene1}::${finding.gene2}`
  const additionalGenes = Array.isArray(finding.genes)
    ? finding.genes
    : finding.genes
      ? [finding.genes]
      : []
  const genes = [finding.gene, ...additionalGenes, finding.gene1, finding.gene2].filter(Boolean)
  return Array.from(new Set(genes.map(String))).join(" / ") || "-"
}

export function SavedReportPage() {
  const { id = "", reportId = "" } = useParams()
  const reportPath = `/samples/${encodeURIComponent(id)}/reports/${encodeURIComponent(reportId)}`

  const contextQuery = useQuery({
    queryKey: ["saved-report-context", id, reportId],
    queryFn: ({ signal }) => api.get<SavedReportContext>(`${reportPath}/context`, { signal }).then((response) => response.data),
    enabled: Boolean(id && reportId),
  })

  const htmlQuery = useQuery({
    queryKey: ["saved-report-html", id, reportId],
    queryFn: async ({ signal }) => {
      const response = await api.getBlob(`${reportPath}/html`, { signal, headers: { Accept: "text/html" } })
      return response.data.text()
    },
    enabled: Boolean(id && reportId),
  })

  const columns = useMemo<ColumnDef<ReportFinding, any>[]>(() => [
    {
      id: "analysis_type",
      header: "Analysis",
      accessorFn: (row) => row.analysis_type || "OTHER",
      cell: ({ row }) => <TableBadge className="border-info/35 bg-info/10 text-info">{String(row.original.analysis_type || "OTHER").toUpperCase()}</TableBadge>,
    },
    { id: "genes", header: "Gene(s)", accessorFn: findingGenes },
    { id: "finding", header: "Reported finding", accessorFn: findingIdentity },
    {
      id: "tier",
      header: "Tier",
      accessorFn: (row) => row.tier ?? row.class ?? "-",
      cell: ({ row }) => <TierBadge tier={row.getValue("tier")} />,
    },
    {
      id: "text",
      header: "Report text",
      accessorFn: (row) => row.text || row.annotation || "",
      cell: ({ row }) => <span className="block max-w-[36rem] whitespace-normal">{row.original.text || row.original.annotation || "-"}</span>,
    },
  ], [])

  const loading = htmlQuery.isLoading || contextQuery.isLoading
  const failure = htmlQuery.error || contextQuery.error
  const error = failure ? displayError(failure, "Unable to load saved report") : ""
  const context = contextQuery.data

  return (
    <PageShell
      eyebrow="Report"
      title={context?.report_name || `${id} report ${reportId}`}
      description="Finalized report and the immutable clinical finding snapshot recorded when it was created."
      actions={
        <>
          <a
            href={apiPath(`${reportPath}/download`)}
            className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:bg-muted"
          >
            <icon.download className="h-4 w-4" />
            Download
          </a>
          <Link to="/reports" className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:bg-muted">
            <icon.arrowLeft className="h-4 w-4" />
            All reports
          </Link>
        </>
      }
    >
      {loading ? (
        <AppLoader label="Loading saved report" />
      ) : error ? (
        <Notice tone="danger">{error}</Notice>
      ) : (
        <div className="space-y-3">
          {context && (
            <Surface as="section" variant="panel" className="p-3">
              <div className="mb-3 flex flex-wrap items-start justify-between gap-3 border-b border-border pb-3">
                <div>
                  <h2 className="text-base font-semibold">Reported findings</h2>
                  <p className="text-sm text-muted-foreground">
                    {context.asp_id || "-"} / {context.diagnosis_id || "-"} / {context.environment || "-"}
                  </p>
                </div>
                <p className="flex flex-wrap items-center gap-1 text-sm text-muted-foreground">
                  <span>Created by {context.author || "-"}</span>
                  {context.time_created && <TimeDisplay value={context.time_created} />}
                </p>
              </div>
              <DataTable
                columns={columns}
                data={context.findings || []}
                filename={`${id}_${reportId}_reported_findings.csv`}
                rowLabel="reported findings"
                stateKey={`saved-report-${reportId}`}
              />
            </Surface>
          )}
          <Surface as="section" variant="panel" className="p-3">
            <h2 className="mb-3 border-b border-border pb-3 text-base font-semibold">Rendered report</h2>
            <ReportHtmlFrame title={`${id} saved report`} html={htmlQuery.data ?? ""} className="rounded-xl shadow-sm" />
          </Surface>
        </div>
      )}
    </PageShell>
  )
}
