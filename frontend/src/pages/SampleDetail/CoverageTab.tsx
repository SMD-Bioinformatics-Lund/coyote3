// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Notice } from "@/components/ui/notice"
import { MetricCard, SurfacePanel } from "@/components/cards/Panel"
import { ServerCsvButton } from "@/components/data-table/ServerCsvButton"
import { DataTable } from "@/components/data-table/DataTable"
import { AppLoader } from "@/components/layout/AppLoader"
import { SearchInput } from "@/components/ui/search-input"
import { Select } from "@/components/ui/select"
import type { CoverageGeneListOption, CoverageSamplePayload } from "@/lib/generated"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { api } from "@/lib/api"
import { shortCount } from "@/lib/detail-formatters"
import { sampleFilterSection } from "@/lib/sample-shape"
import { useQuery } from "@tanstack/react-query"
import { ColumnDef } from "@tanstack/react-table"
import { icon } from "@/lib/assets"
import { useEffect, useMemo, useState } from "react"
import { coverageNumber, flattenCoverageTable, metric, usesLegacyIntervalCoverage } from "./coverage-presentation"
import { CoverageGeneView } from "./CoverageGeneView"
import { IntervalCoverageView } from "./IntervalCoverageView"

type CoverageViewPayload = CoverageSamplePayload & {
  coverage: { genes?: Record<string, Record<string, unknown>> }
}

export function CoverageTab({ sampleId, sample }: { sampleId: string; sample?: any }) {
  const access = useCurrentUserAccess()
  const canExport = hasPermission(access.data, "coverage.low:download")
  const legacyIntervals = usesLegacyIntervalCoverage(sample)
  const configuredCutoff = Number(sampleFilterSection(sample, "coverage").warn_cov)
  const cutoff = Number.isFinite(configuredCutoff) && configuredCutoff > 0 ? configuredCutoff : 500
  const [selectedGene, setSelectedGene] = useState<string | null>(null)
  const [geneSearch, setGeneSearch] = useState("")
  const [selection, setSelection] = useState<{ sampleId: string; id: string } | null>(null)
  if (selection && selection.sampleId !== sampleId) {
    setSelection(null)
    setGeneSearch("")
    setSelectedGene(null)
  }
  const geneListId = !legacyIntervals && selection?.sampleId === sampleId ? selection.id : ""
  const [listOptions, setListOptions] = useState<{ sampleId: string; lists: CoverageGeneListOption[] } | null>(null)
  const exportButton = (rowKeys: () => [string | null, string][]) => <ServerCsvButton
    endpoint={`/samples/${sampleId}/coverage/exports/context`}
    fallbackFilename={`coverage_${sampleId}.csv`}
    postBody={() => ({ cov_cutoff: cutoff, gene_list_id: geneListId || null, rows: rowKeys() })}
  />
  const { data, isLoading, error } = useQuery({
    queryKey: ["sample-coverage", sampleId, cutoff, geneListId],
    queryFn: ({ signal }) => api.get<CoverageViewPayload>(`/samples/${sampleId}/coverage?cov_cutoff=${cutoff}${geneListId ? `&gene_list_id=${encodeURIComponent(geneListId)}` : ""}`, { signal }).then((res) => res.data),
    retry: false,
  })
  useEffect(() => {
    if (data) setListOptions({ sampleId, lists: data.gene_lists || [] })
  }, [data, sampleId])
  const availableLists = listOptions?.sampleId === sampleId ? listOptions.lists : []
  const scopeControl = legacyIntervals || data?.coverage_format === "interval" ? null : <div className="space-y-1">
    <p className="type-label">Coverage scope</p>
    <Select label="Coverage gene list" value={geneListId}
      options={[{ value: "", label: "Assay scope" }, ...availableLists.map(list => ({ value: list.id, label: list.label }))]}
      onValueChange={id => { setSelection({ sampleId, id }); setSelectedGene(null); setGeneSearch("") }} />
    <p className="type-meta text-muted-foreground">Optionally narrow assay coverage to a gene list. Finding filters are unchanged.</p>
  </div>

  const rows = useMemo(() => flattenCoverageTable(data?.cov_table), [data])
  const coveredGenes = Object.keys(data?.coverage?.genes || {}).length
  const geneNames = useMemo(() => Object.keys(data?.coverage?.genes || {}).sort(), [data])
  const byGene = useMemo(() => {
    const groups = new Map<string, { rows: typeof rows; min: number }>()
    for (const row of rows) {
      let group = groups.get(row.gene)
      if (!group) {
        group = { rows: [], min: Number.NaN }
        groups.set(row.gene, group)
      }
      group.rows.push(row)
      const depth = coverageNumber(row)
      if (Number.isFinite(depth) && (!Number.isFinite(group.min) || depth < group.min)) group.min = depth
    }
    return groups
  }, [rows])
  const geneSummaries = useMemo(() => geneNames.map(gene => {
    const group = byGene.get(gene)
    return { gene, count: group?.rows.length ?? 0, min: group?.min ?? Number.NaN }
  }), [byGene, geneNames])
  const filteredGeneSummaries = useMemo(() => {
    const query = geneSearch.trim().toLowerCase()
    if (!query) return geneSummaries
    return geneSummaries.filter((item) => item.gene.toLowerCase().includes(query))
  }, [geneSearch, geneSummaries])
  const selectedGeneData = selectedGene ? data?.coverage?.genes?.[selectedGene] : null
  const selectedRows = selectedGene ? (byGene.get(selectedGene)?.rows ?? []) : rows

  useEffect(() => {
    if (!geneNames.length) {
      setSelectedGene(null)
      return
    }
    setSelectedGene((current) => current && geneNames.includes(current) ? current : geneNames[0])
  }, [geneNames])

  const columns: ColumnDef<any, any>[] = [
    {
      id: "gene",
      header: "Gene",
      accessorFn: (row) => row.gene,
      cell: ({ row }) => (
        <button
          type="button"
          onClick={() => setSelectedGene(row.original.gene)}
          className="font-bold text-primary underline-offset-2 hover:underline"
        >
          {row.original.gene}
        </button>
      ),
    },
    {
      id: "region",
      header: "Region",
      accessorFn: (row) => row.region || row.nbr || "-",
      cell: ({ row }) => <span className="text-xs">{row.original.region || row.original.nbr || "-"}</span>,
    },
    {
      id: "chrom",
      header: "Chrom",
      accessorFn: (row) => row.chrom || row.chr || "-",
      cell: ({ row }) => <span className="text-xs">{row.original.chrom || row.original.chr || "-"}</span>,
    },
    {
      id: "start",
      header: "Start",
      accessorFn: (row) => Number(row.start || 0),
      cell: ({ row }) => <span className="text-xs">{metric(row.original.start)}</span>,
    },
    {
      id: "end",
      header: "End",
      accessorFn: (row) => Number(row.end || 0),
      cell: ({ row }) => <span className="text-xs">{metric(row.original.end)}</span>,
    },
    {
      id: "coverage",
      header: "Coverage",
      accessorFn: (row) => Number.isFinite(coverageNumber(row)) ? coverageNumber(row) : undefined,
      sortUndefined: "last",
      cell: ({ row }) => {
        const value = coverageNumber(row.original)
        return (
          <span className={`text-xs font-bold ${!Number.isFinite(value) ? "text-muted-foreground" : value < cutoff ? "text-fail" : "text-pass"}`}>
            {Number.isFinite(value) ? value.toFixed(1) : "-"}
          </span>
        )
      },
    },
    {
      id: "exon",
      header: "Exon",
      accessorFn: (row) => row.exon || row.exon_nr || row.nbr || "-",
      cell: ({ row }) => {
        const value = row.original.exon_nr || row.original.exon || row.original.nbr
        return <span className="text-xs">{Array.isArray(value) ? value.map((item: any) => item.nbr || item).join(", ") : value || "-"}</span>
      },
    },
  ]

  if (isLoading) return <div className="space-y-3">{scopeControl}<AppLoader label="Loading coverage" /></div>
  if (error) {
    return (
      <div className="space-y-3">{scopeControl}<Notice tone="danger">
        <icon.alertTriangle className="mr-2 inline h-4 w-4" />
        {displayError(error, "Error loading coverage")}
      </Notice></div>
    )
  }

  if (data?.coverage_format === "interval") {
    return <IntervalCoverageView canExport={canExport} exportButton={exportButton} intervals={data.intervals || []} cutoff={data.cov_cutoff} sampleId={sampleId} />
  }

  return (
    <div className="space-y-3">
      <SurfacePanel
        title="Coverage"
        description="Low-covered genes, exon/CDS/probe coverage, and blacklist controls for the active assay design."
      >
        {scopeControl}
        <div className="grid gap-2 sm:grid-cols-3">
          <MetricCard title="Low regions" value={shortCount(rows.length)} />
          <MetricCard title="Genes with coverage" value={shortCount(coveredGenes)} />
          <MetricCard title="Assay group" value={data?.smp_grp || "-"} className="uppercase" />
        </div>
      </SurfacePanel>

      <div className="coverage-split-layout flex min-w-0 flex-col gap-3 md:flex-row">
        <aside className="coverage-sidebar min-w-0 space-y-3">
          <SurfacePanel
            title="Low-Coverage Genes"
            description={geneSearch.trim()
              ? `${filteredGeneSummaries.length} of ${geneNames.length} gene(s) below ${cutoff}X`
              : `${geneNames.length} gene(s) below ${cutoff}X`}
            actions={
                <SearchInput
                  type="search"
                  value={geneSearch}
                  onChange={(event) => setGeneSearch(event.target.value)}
                  placeholder="Search genes..."
                  aria-label="Search low-coverage genes"
                />
            }
          >
            <div className="max-h-[28rem] space-y-1 overflow-y-auto pr-1">
              {filteredGeneSummaries.map((item) => (
                <button
                  key={item.gene}
                  type="button"
                  onClick={() => setSelectedGene(item.gene)}
                  className={`flex w-full items-center justify-between gap-2 rounded-lg border px-2.5 py-2 text-left transition-colors ${
                    selectedGene === item.gene
                      ? "border-primary bg-primary/10 text-primary"
                      : "border-border bg-background/70 hover:bg-muted"
                  }`}
                >
                  <span className="min-w-0">
                    <span className="block truncate text-xs font-medium">{item.gene}</span>
                    <span className="type-label text-muted-foreground">{item.count} low region(s)</span>
                  </span>
                  <span className="rounded-md bg-fail/10 px-1.5 py-0.5 type-label font-bold text-fail">
                    {Number.isFinite(item.min) ? `${item.min.toFixed(1)}X` : "-"}
                  </span>
                </button>
              ))}
              {!geneSummaries.length && (
                <p className="rounded-lg border border-dashed border-border p-3 text-xs text-muted-foreground">
                No low-covered genes for the current cutoff and coverage scope.
                </p>
              )}
              {geneSummaries.length > 0 && !filteredGeneSummaries.length && (
                <p className="rounded-lg border border-dashed border-border p-3 text-xs text-muted-foreground">
                  No low-coverage genes match {geneSearch.trim()}.
                </p>
              )}
            </div>
          </SurfacePanel>

          <SurfacePanel title="Low Regions">
            <DataTable hideExport={!canExport}
              renderExportButton={table => exportButton(() => table.getPrePaginationRowModel().rows.map(row => row.original.exportKey))}
              columns={columns} data={selectedRows} filename={`coverage_${sampleId}.csv`} />
          </SurfacePanel>
        </aside>

        <div className="coverage-main min-w-0 flex-1 space-y-3">
          {selectedGene && selectedGeneData ? (
            <CoverageGeneView gene={selectedGene} geneData={selectedGeneData} cutoff={cutoff} smpGrp={data?.smp_grp || ""} />
          ) : (
            <div className="rounded-xl border border-dashed border-border bg-card/60 px-4 py-8 text-center text-sm text-muted-foreground">
              Select a gene from the low-coverage list to inspect transcript coverage, exons, probes, and blacklist low regions.
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
