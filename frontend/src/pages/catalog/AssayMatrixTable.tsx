// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Badge } from "@/components/ui/badge"
import { Surface } from "@/components/ui/surface"
import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from "@/components/ui/table"
import { PageSizeSelect } from "@/components/data-table/PageSizeSelect"
import { KnowledgebaseGeneTags } from "@/components/knowledgebase/OncoKbGeneBadge"
import { SearchInput } from "@/components/ui/search-input"
import { icon } from "@/lib/assets"
import { type FormEvent } from "react"
import { Link } from "react-router-dom"
import { useAnnotationVisibility } from "./annotation-visibility"
import { labelText, matrixBoundaryClass, matrixBoundaryStyle, matrixColumnWidth, matrixModalityLabel } from "./matrix-layout"

export function AssayMatrixTable({
  columns,
  filters,
  filterOptions,
  onFilterChange,
  genes,
  matrix,
  geneMarkers,
  headerSpans,
  page,
  perPage,
  total,
  hasNext,
  hasPrevious,
  geneSearch,
  appliedGeneSearch,
  onGeneSearchChange,
  onGeneSearchSubmit,
  onGeneSearchClear,
  onPageChange,
  onPerPageChange,
}: {
  columns: any[]
  filters: Record<string, string>
  filterOptions: Record<string, string[]>
  onFilterChange: (next: Record<string, string>) => void
  genes: string[]
  matrix: Record<string, any>
  geneMarkers: Record<string, any>
  headerSpans: {
    mod: Array<{ key: string; groupKey: string; label: string; span: number }>
    assayGroup: Array<{ key: string; label: string; span: number }>
    assay: Array<{ key: string; label: string; span: number }>
  }
  page: number
  perPage: number
  total: number
  hasNext: boolean
  hasPrevious: boolean
  geneSearch: string
  appliedGeneSearch: string
  onGeneSearchChange: (value: string) => void
  onGeneSearchSubmit: (event: FormEvent) => void
  onGeneSearchClear: () => void
  onPageChange: (page: number) => void
  onPerPageChange: (perPage: number) => void
}) {
  const updateFilter = (key: string, value: string) => {
    onFilterChange({ ...filters, [key]: value })
  }
  const annotations = useAnnotationVisibility("matrix")
  if (!filterOptions.analysis?.length && !appliedGeneSearch) {
    return (
      <Surface as="section" variant="panel" className="space-y-2 p-4" aria-live="polite">
        <h2 className="type-card-title">No analyses available</h2>
        <p className="type-body-sm">
          Gene coverage requires a catalog analysis with an assigned gene list.
          Check the catalog or ask the catalog administrator to add an analysis and its gene list.
        </p>
      </Surface>
    )
  }

  return (
    <Surface variant="panel" className="dashboard-panel catalog-matrix-panel p-3">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2 border-b border-border/60 pb-3">
        <div className="min-w-0">
          <h2 className="type-card-title text-foreground">Assay Catalog - Gene Coverage Matrix</h2>
          <p className="text-xs font-normal text-muted-foreground">
            {columns.length} visible catalog column(s)
            {appliedGeneSearch ? ` for "${appliedGeneSearch}"` : ""}
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          <Badge variant="outline" className="border-border bg-muted/60 text-foreground">
            {genes.length} genes
          </Badge>
          {annotations.toggle}
          <label className="flex items-center gap-2 type-label font-semibold text-muted-foreground">
            Rows
            <PageSizeSelect
              value={perPage}
              disabled={Boolean(appliedGeneSearch)}
              onValueChange={onPerPageChange}
              className="min-h-9 rounded-lg border border-input bg-background px-2 text-xs font-semibold text-foreground disabled:opacity-50"
            />
          </label>
          <button
            type="button"
            disabled={!hasPrevious}
            onClick={() => onPageChange(Math.max(1, page - 1))}
            className="min-h-9 rounded-lg border border-border px-3 text-xs font-semibold hover:bg-muted disabled:opacity-50"
          >
            Previous
          </button>
          <span className="text-xs font-semibold text-muted-foreground">Page {page}</span>
          <button
            type="button"
            disabled={!hasNext}
            onClick={() => onPageChange(page + 1)}
            className="min-h-9 rounded-lg border border-border px-3 text-xs font-semibold hover:bg-muted disabled:opacity-50"
          >
            Next
          </button>
        </div>
      </div>

      <div className="mb-3 flex flex-wrap items-end justify-between gap-2">
        <label className="grid min-w-40 gap-1 type-label font-semibold text-muted-foreground">
          Gene list type
          <select
            value={filters.analysis || ""}
            onChange={(event) => updateFilter("analysis", event.target.value)}
            disabled={!filterOptions.analysis?.length}
            className="form-control min-h-9 rounded-lg px-2 text-xs font-normal normal-case tracking-normal text-foreground"
          >
            {!filterOptions.analysis?.length && <option value="">No analyses available</option>}
            {(filterOptions.analysis || []).map((analysis) => (
              <option key={analysis} value={analysis}>{analysis.toUpperCase()}</option>
            ))}
          </select>
        </label>
        <form onSubmit={onGeneSearchSubmit} className="flex min-w-[min(100%,18rem)] max-w-[34rem] flex-1 flex-wrap items-end gap-2">
          <SearchInput
            className="min-w-[min(100%,12rem)] flex-1"
            label="Gene search"
            value={geneSearch}
            onChange={(event) => onGeneSearchChange(event.target.value)}
            placeholder="TP53"
          />
          <button type="submit" className="inline-flex min-h-9 items-center gap-1.5 rounded-lg bg-primary px-3 text-xs font-bold text-primary-foreground shadow-sm hover:bg-primary/90">
            <icon.search className="h-3.5 w-3.5" />
            Search
          </button>
          <button type="button" onClick={onGeneSearchClear} className="inline-flex min-h-9 items-center gap-1.5 rounded-lg border border-border px-3 text-xs font-bold hover:bg-muted">
            <icon.x className="h-3.5 w-3.5" />
            Clear
          </button>
        </form>
      </div>

      <div className="mb-3 grid gap-2 rounded-xl border border-border/70 bg-muted/25 p-3 grid-cols-[repeat(auto-fit,minmax(min(100%,11rem),1fr))]">
        {[
          ["mod", "Modality"],
          ["assayGroup", "Section"],
          ["assay", "Assay"],
          ["diagnosis", "Diagnosis"],
          ["list", "Gene list"],
        ].map(([key, label]) => (
          <label key={key} className="grid gap-1 type-label font-semibold text-muted-foreground">
            {label}
            <select
              value={filters[key] || ""}
              onChange={(event) => updateFilter(key, event.target.value)}
              className="form-control min-h-9 rounded-lg px-2 text-xs font-normal normal-case tracking-normal text-foreground"
            >
              <option value="">All</option>
              {(filterOptions[key] || []).map((option) => (
                <option key={option} value={option}>{labelText(option)}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      {!columns.length ? (
        <div className="flex flex-wrap items-center gap-3 type-body-sm">
          <output>No catalog columns match this selection.</output>
          <button type="button" className="min-h-9 rounded-lg border border-border px-3 font-semibold hover:bg-muted"
            onClick={() => {
              onFilterChange({ analysis: filters.analysis })
              onGeneSearchClear()
            }}>
            Reset filters and search
          </button>
        </div>
      ) : (
        <div className="table-frame [contain:paint]">
          <section className="overflow-x-auto" aria-label="Gene coverage matrix" tabIndex={0}>
          {/* Explicit column totals avoid Firefox's max-content overflow with spanning headers. */}
          <Table
            className="catalog-matrix min-w-full table-fixed type-numeric"
            style={{ width: `calc(${annotations.visible ? 18 : 11}rem + ${columns.reduce((width, col) => width + matrixColumnWidth(col.assay || col.isgl_label || col.isgl_key), 0)}px)` }}
          >
            <colgroup>
              <col className="w-44" />
              {annotations.visible && <col className="w-28" />}
              {columns.map((col) => (
                <col
                  key={col.key}
                  style={{ width: matrixColumnWidth(col.assay || col.isgl_label || col.isgl_key) }}
                />
              ))}
            </colgroup>
            <TableHeader className="catalog-matrix-header sticky top-0 z-20 text-foreground shadow-sm">
              <TableRow>
                <TableHead rowSpan={4} className="sticky left-0 z-30 border-r border-border matrix-head-list py-1.5 text-center align-middle text-xs font-medium uppercase text-foreground">
                  Gene
                </TableHead>
                {annotations.visible && (
                  <TableHead rowSpan={4} className="matrix-head-list border-r border-border py-1.5 text-center align-middle whitespace-normal [overflow-wrap:anywhere]">
                    Annotations
                  </TableHead>
                )}
                {headerSpans.mod.map((span, index) => (
                  <TableHead
                    key={span.key}
                    colSpan={span.span}
                    data-tone={["rna", "wts"].includes(span.groupKey.toLowerCase()) ? "warm" : "brand"}
                    className="matrix-head-mod border-r border-border py-2.5 text-center align-middle text-xs font-medium uppercase last:border-r-0"
                    title={span.label}
                    style={index > 0 ? matrixBoundaryStyle("matrix-section") : undefined}
                  >
                    <span className="block whitespace-normal leading-tight [overflow-wrap:anywhere]">
                      {matrixModalityLabel(span.label)}
                    </span>
                  </TableHead>
                ))}
              </TableRow>
              <TableRow>
                {headerSpans.assayGroup.map((span, index) => (
                  <TableHead
                    key={span.key}
                    colSpan={span.span}
                    className="matrix-head-group border-r border-border text-center align-middle text-foreground last:border-r-0"
                    style={index > 0 ? matrixBoundaryStyle("matrix-group") : undefined}
                  >
                    <span className="block whitespace-normal leading-tight [overflow-wrap:anywhere]">
                      {labelText(span.label)}
                    </span>
                  </TableHead>
                ))}
              </TableRow>
              <TableRow aria-label="Assays">
                {headerSpans.assay.map((span) => (
                  <TableHead
                    key={span.key}
                    colSpan={span.span}
                    scope="colgroup"
                    title={span.label}
                    className="matrix-head-assay border-r border-border text-center font-semibold normal-case last:border-r-0"
                  >
                    <span className="block whitespace-normal leading-tight [overflow-wrap:anywhere]">
                      {span.label}
                    </span>
                  </TableHead>
                ))}
              </TableRow>
              <TableRow aria-label="Diagnoses / subpanels">
                {columns.map((col, index) => {
                  const boundary = matrixBoundaryClass(columns, index)
                  return (
                    <TableHead
                      key={col.key}
                      scope="col"
                      className="matrix-head-list border-r border-border px-1.5 py-1.5 text-center align-middle type-label font-medium uppercase text-foreground last:border-r-0"
                      title={`${col.assay} · ${col.diagnosis} · ${col.analysis || "Unassigned"} · ${col.isgl_label || col.isgl_key}`}
                      aria-label={`${col.assay} · ${col.diagnosis} · ${col.analysis || "Unassigned"} · ${col.isgl_label || col.isgl_key}`}
                      style={matrixBoundaryStyle(boundary)}
                    >
                      <span className="block whitespace-normal leading-tight [overflow-wrap:anywhere]">
                        <span className="block normal-case">{labelText(col.diagnosis)}</span>
                      </span>
                    </TableHead>
                  )
                })}
              </TableRow>
            </TableHeader>
            <TableBody>
              {genes.map((gene) => (
                <TableRow key={gene} className="transition-colors duration-75 dark:hover:bg-primary/20">
                  <TableHead className="sticky left-0 z-10 border-r border-border/40 bg-card text-sm font-semibold">
                    <div className="flex max-w-40 flex-wrap items-center gap-1">
                      <Link
                        to={`/public/gene/${encodeURIComponent(gene)}/info`}
                        className="link-text transition-colors duration-100"
                      >
                        {gene}
                      </Link>
                    </div>
                  </TableHead>
                  {annotations.visible && (
                    <TableCell className="border-r border-border/40">
                      <KnowledgebaseGeneTags markers={geneMarkers[gene]} tiny />
                    </TableCell>
                  )}
                  {columns.map((col) => {
                    const present = Boolean(matrix?.[gene]?.[col.mod]?.[col.cat]?.[col.isgl_key])
                    return (
                      <TableCell
                        key={`${gene}:${col.key}`}
                        data-covered={present && !col.no_gene_list ? "true" : undefined}
                        className="h-7 border-r border-border/40 px-0.5 text-center last:border-r-0"
                      >
                        {col.no_gene_list ? <span className="type-meta text-muted-foreground" title="No gene list is assigned to this analysis">N/A</span> : present ? (
                          <span className="matrix-coverage-mark" aria-label="Included" title="Included in this gene list">
                            <icon.check className="size-3" strokeWidth={2.4} aria-hidden="true" />
                          </span>
                        ) : (
                          <span className="text-muted-foreground/65">-</span>
                        )}
                      </TableCell>
                    )
                  })}
                </TableRow>
              ))}
            </TableBody>
          </Table>
          </section>
          {!genes.length && <output className="block type-body-sm p-3">
            {appliedGeneSearch ? "No genes match this search. Try another gene or clear the search."
              : "No genes are available. Choose another analysis or check the assigned gene lists."}
          </output>}
        </div>
      )}
      {genes.length > 0 && columns.length > 0 && <div className="mt-2 text-right type-body-sm text-muted-foreground">
        Showing {genes.length} of {total} gene(s) across {columns.length} visible catalog column(s)
        {appliedGeneSearch ? ` for "${appliedGeneSearch}"` : ""}
      </div>}
    </Surface>
  )
}
