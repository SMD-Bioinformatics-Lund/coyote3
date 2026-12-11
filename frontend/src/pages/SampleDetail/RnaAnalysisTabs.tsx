// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import { useQuery } from "@tanstack/react-query"
import { useContext, useMemo, type ReactNode } from "react"
import type { ColumnDef } from "@tanstack/react-table"
import { icon } from "@/lib/assets"
import { DataTable } from "@/components/data-table/DataTable"
import { FINDING_NAVIGATION_COLUMN_META } from "@/components/data-table/detail-navigation-column"
import { AppLoader } from "@/components/layout/AppLoader"
import { ResizableSplitPane } from "@/components/layout/ResizableSplitPane"
import { AppTooltip } from "@/components/ui/app-tooltip"
import { api } from "@/lib/api"
import { FindingsReview, useFindingCount } from "./finding-comparison"
import { PinFinding } from "./PinFinding"

type ExpressionRow = {
  hgnc_symbol?: string
  ensembl_gene_id?: string
  sample_expression?: number
  reference_mean?: number
  z?: number
}

type ClassificationRow = {
  class?: string
  class_?: string
  score?: number
  true?: number
  total?: number
}

const expressionKey = (row: ExpressionRow) => JSON.stringify([row.ensembl_gene_id, row.hgnc_symbol])
const classificationKey = (row: ClassificationRow) => row.class ?? row.class_ ?? ""

/** Embedded RNA results have no document ID. Distinguish repeated labels in source order. */
function useRnaPinColumn<T>(rows: T[], label: string, keyFor: (record: T) => string): ColumnDef<T, any>[] {
  const enabled = useContext(FindingsReview) !== null
  return useMemo(() => {
    if (!enabled) return []
    const occurrences = new Map<string, number>()
    const keys = new Map<T, string>()
    for (const record of rows) {
      const key = keyFor(record)
      const occurrence = occurrences.get(key) ?? 0
      keys.set(record, `${encodeURIComponent(key)}:${occurrence}`)
      occurrences.set(key, occurrence + 1)
    }
    return [{
      id: "actions", header: "", meta: FINDING_NAVIGATION_COLUMN_META,
      cell: ({ row, table }) => <PinFinding row={row} table={table} label={label} recordKey={keys.get(row.original)} />,
    }]
  }, [enabled, rows, label, keyFor])
}

function useRnaAnalysis(sampleId: string) {
  return useQuery({
    queryKey: ["sample-rna-analysis", sampleId],
    queryFn: ({ signal }) => api.get(`/samples/${sampleId}/rna-analysis?include_quality=false`, { signal }).then((response) => response.data),
    staleTime: 0,
  })
}

function AnalysisState({
  isLoading,
  error,
  empty,
}: {
  isLoading: boolean
  error: unknown
  empty: string
}) {
  if (isLoading) return <AppLoader label="Loading RNA analysis" />
  if (error) {
    return (
      <div className="flex items-center gap-2 p-4 text-destructive">
        <icon.alertTriangle className="h-4 w-4" />
        Unable to load RNA analysis.
      </div>
    )
  }
  return <p className="rounded-lg border border-dashed border-border p-2 gap-2 text-xs text-muted-foreground">{empty}</p>
}

function zScorePresentation(value: number) {
  const magnitude = Math.abs(value)
  const direction = value > 0 ? "above" : value < 0 ? "below" : "at"
  if (magnitude >= 3) {
    return {
      barClass: value >= 0 ? "bg-pass/75" : "bg-fail/75",
      label: value >= 0 ? "Strong increase" : "Strong decrease",
      tone: value >= 0 ? "success" as const : "danger" as const,
      detail: `${magnitude.toFixed(2)} standard deviations ${direction} the reference mean. This is a strong expression deviation (|Z| >= 3).`,
    }
  }
  if (magnitude >= 2) {
    return {
      barClass: value >= 0 ? "bg-pass/50" : "bg-fail/50",
      label: value >= 0 ? "Moderate increase" : "Moderate decrease",
      tone: value >= 0 ? "success" as const : "danger" as const,
      detail: `${magnitude.toFixed(2)} standard deviations ${direction} the reference mean. This is a moderate expression deviation (2 <= |Z| < 3).`,
    }
  }
  if (value !== 0) {
    return {
      barClass: value > 0 ? "bg-pass/30" : "bg-fail/30",
      label: value > 0 ? "Reference-range increase" : "Reference-range decrease",
      tone: value > 0 ? "success" as const : "danger" as const,
      detail: `${magnitude.toFixed(2)} standard deviations ${direction} the reference mean. This directional shift remains within the displayed reference range (|Z| < 2).`,
    }
  }
  return {
    barClass: "bg-muted-foreground/25",
    label: "At reference mean",
    tone: "neutral" as const,
    detail: "The expression value is at the reference mean (Z = 0).",
  }
}

function SignedScoreBar({ value, extent }: { value: number; extent: number }) {
  const width = Math.min(50, (Math.abs(value) / Math.max(extent, 1)) * 50)
  const presentation = zScorePresentation(value)
  return (
    <AppTooltip
      label={`${presentation.label}: Z ${value.toFixed(2)}`}
      context="Expression z-score"
      tone={presentation.tone}
      content={presentation.detail}
    >
      <div
        className="relative h-6 min-w-48 overflow-hidden rounded-md border border-border bg-muted/45"
        aria-label={`Z-score ${value.toFixed(2)}: ${presentation.label}`}
        tabIndex={0}
      >
        <span className="absolute inset-y-0 left-1/2 w-px bg-foreground/35" />
        <span
          className={`absolute inset-y-0 ${value >= 0 ? "left-1/2" : "right-1/2"} ${presentation.barClass}`}
          style={{ width: `${width}%` }}
        />
        <span className="relative z-10 flex h-full items-center justify-center type-meta font-bold type-numeric">
          {value.toFixed(2)}
        </span>
      </div>
    </AppTooltip>
  )
}

function ClassificationScore({ row }: { row: ClassificationRow }) {
  const score = Number(row.score || 0)
  const percent = Math.max(0, Math.min(100, score <= 1 ? score * 100 : score))
  const evidence = Number.isFinite(Number(row.true)) && Number.isFinite(Number(row.total))
    ? `${Number(row.true)} of ${Number(row.total)} classifier votes support this class.`
    : `The classifier assigned a score of ${score.toFixed(2)} to this class.`

  return (
    <AppTooltip
      label={`Classifier score ${score.toFixed(2)}`}
      context="Expression-based classification"
      tone="info"
      content={evidence}
    >
      <div
        className="relative h-6 min-w-44 overflow-hidden rounded-md border border-border bg-muted/45"
        role="progressbar"
        aria-label={`${row.class || row.class_ || "Classification"} score`}
        aria-valuenow={percent}
        aria-valuemin={0}
        aria-valuemax={100}
        tabIndex={0}
      >
        <span className="absolute inset-y-0 left-0 bg-tier3/65" style={{ width: `${percent}%` }} />
        <span className="relative z-10 flex h-full items-center justify-center type-meta font-bold type-numeric">
          {score.toFixed(2)}
        </span>
      </div>
    </AppTooltip>
  )
}

function ExpressionPanel({ rows, sampleId, header }: { rows: ExpressionRow[]; sampleId: string; header?: ReactNode }) {
  const pin = useRnaPinColumn(rows, "expression", expressionKey)
  const extent = useMemo(() => rows.reduce((max, row) => Math.max(max, Math.abs(row.z ?? 0)), 2), [rows])
  const columns: ColumnDef<ExpressionRow, any>[] = [
    {
      id: "gene",
      header: "Gene",
      accessorFn: (row) => row.hgnc_symbol || row.ensembl_gene_id || "-",
      cell: ({ row }) => (
        <div className="leading-tight">
          <span className="block font-bold text-foreground">{row.original.hgnc_symbol || row.original.ensembl_gene_id || "-"}</span>
          {row.original.hgnc_symbol && row.original.ensembl_gene_id ? (
            <span className="block type-meta text-muted-foreground">{row.original.ensembl_gene_id}</span>
          ) : null}
        </div>
      ),
    },
    {
      id: "tpm",
      header: "TPM",
      accessorFn: (row) => Number(row.sample_expression || 0),
      cell: ({ getValue }) => <span className="type-numeric">{Number(getValue()).toFixed(2)}</span>,
    },
    {
      id: "reference_mean",
      header: "Reference mean",
      accessorFn: (row) => Number(row.reference_mean || 0),
      cell: ({ getValue }) => <span className="type-numeric">{Number(getValue()).toFixed(2)}</span>,
    },
    {
      id: "z_score",
      header: "Z-score",
      accessorFn: (row) => Number(row.z || 0),
      meta: { headerClassName: "min-w-52", cellClassName: "min-w-52" },
      cell: ({ getValue }) => <SignedScoreBar value={Number(getValue())} extent={extent} />,
    },
    ...pin,
  ]

  return (
    <Surface as="section" variant="card" className="flex w-full min-w-0 flex-col overflow-hidden" aria-label="Expression of selected genes">
      {header ? (
        <div className="flex min-h-9 shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-2">
          {header}
        </div>
      ) : null}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-border/50 bg-muted/50 p-3">
        <div>
          <h4 className="flex items-center gap-2 text-sm font-semibold"><icon.dna className="size-4" /> Expression of Selected Genes</h4>
          <p className="text-xs text-muted-foreground">TPM and z-scores compared with the configured reference cohort.</p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5" aria-label="Z-score legend">
          <span className="badge badge-expression-reference">|Z| &lt; 2 reference</span>
          <span className="badge badge-expression-moderate">|Z| 2-3 moderate</span>
          <span className="badge badge-expression-increase">Z &gt;= 3 increase</span>
          <span className="badge badge-expression-decrease">Z &lt;= -3 decrease</span>
        </div>
      </div>
      <div className="flex min-h-72 min-w-0 flex-col bg-muted/10 p-3">
        <DataTable findingPageSizes
          columns={columns}
          data={rows}
          filename={`${sampleId}.rna-expression.csv`}
          rowLabel="genes"
          searchPlaceholder="Search expression genes..."
          stateKey={`rna-expression-${sampleId}`}
        />
      </div>
    </Surface>
  )
}

function ClassificationPanel({ rows, sampleId, header }: { rows: ClassificationRow[]; sampleId: string; header?: ReactNode }) {
  const pin = useRnaPinColumn(rows, "classification", classificationKey)
  const orderedRows = useMemo(() => [...rows].sort((left, right) => Number(right.score || 0) - Number(left.score || 0)), [rows])
  const columns: ColumnDef<ClassificationRow, any>[] = [
    {
      id: "class",
      header: "Class",
      accessorFn: (row) => row.class || row.class_ || "-",
      cell: ({ getValue }) => <span className="font-semibold text-foreground">{String(getValue())}</span>,
    },
    {
      id: "score",
      header: "Score",
      accessorFn: (row) => Number(row.score || 0),
      meta: { headerClassName: "min-w-48", cellClassName: "min-w-48" },
      cell: ({ row }) => <ClassificationScore row={row.original} />,
    },
    ...pin,
  ]

  return (
    <Surface as="section" variant="card" className="flex w-full min-w-0 flex-col overflow-hidden" aria-label="Expression-based classification">
      {header ? (
        <div className="flex min-h-9 shrink-0 items-center justify-between gap-3 border-b border-border px-4 py-2">
          {header}
        </div>
      ) : null}
      <div className="flex items-center justify-between border-b border-border/50 bg-muted/50 p-3">
        <div>
          <h4 className="flex items-center gap-2 text-sm font-semibold"><icon.barChart3 className="size-4" /> Expression-Based Classification</h4>
          <p className="text-xs text-muted-foreground">Classifier scores are ranked from highest to lowest.</p>
        </div>
      </div>
      <div className="flex min-h-72 min-w-0 flex-col bg-muted/10 p-3">
        <DataTable findingPageSizes
          columns={columns}
          data={orderedRows}
          filename={`${sampleId}.rna-classification.csv`}
          rowLabel="classes"
          searchPlaceholder="Search classification classes..."
          stateKey={`rna-classification-${sampleId}`}
        />
      </div>
    </Surface>
  )
}

export function RnaAnalysisTab({ sampleId, header }: { sampleId: string; header?: ReactNode }) {
  const query = useRnaAnalysis(sampleId)
  const expressionRows = (query.data?.expression?.sample || []) as ExpressionRow[]
  const classificationRows = (query.data?.classification?.classifier_results || []) as ClassificationRow[]
  useFindingCount("rna-analysis", query.isSuccess ? expressionRows.length + classificationRows.length : undefined)
  if (query.isLoading || query.error) {
    return <>{header}<AnalysisState isLoading={query.isLoading} error={query.error} empty="No RNA analysis result was ingested for this sample." /></>
  }

  const expressionPanel = expressionRows.length
    ? <ExpressionPanel rows={expressionRows} sampleId={sampleId} header={header} />
    : null
  const classificationPanel = classificationRows.length
    ? <ClassificationPanel rows={classificationRows} sampleId={sampleId} header={expressionRows.length ? undefined : header} />
    : null

  if (!expressionPanel && !classificationPanel) {
    return <>{header}<AnalysisState isLoading={false} error={null} empty="No expression or expression-based classification result was ingested for this sample." /></>
  }

  return (
    <div className="flex flex-col space-y-4 pb-4">
      {expressionPanel && classificationPanel ? (
        <ResizableSplitPane
          primary={expressionPanel}
          secondary={classificationPanel}
          storageKey="coyote4:rna-analysis-split"
          initialPrimarySize={65}
          minPrimarySize={35}
          maxPrimarySize={80}
          separatorLabel="Resize expression and classification panes"
        />
      ) : expressionPanel || classificationPanel}
    </div>
  )
}
