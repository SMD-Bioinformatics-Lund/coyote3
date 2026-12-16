// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Surface } from "@/components/ui/surface"
import { DataTable } from "@/components/data-table/DataTable"
import { PageSizeSelect } from "@/components/data-table/PageSizeSelect"
import { useTablePreferences } from "@/components/data-table/table-preferences"
import {
  DateRangeFilter,
} from "@/components/filters/DateRangeFilter"
import {
  dateRangeLabel,
  parseDateRangePreset,
  resolveDateRange,
} from "@/components/filters/date-range"
import { AppLoader } from "@/components/layout/AppLoader"
import { LayoutDiscoveryBanner } from "@/components/layout/LayoutDiscoveryBanner"
import { PageShell } from "@/components/layout/PageShell"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { SearchInput } from "@/components/ui/search-input"
import { SegmentedControl } from "@/components/ui/segmented-control"
import { useUrlTableState } from "@/hooks/useUrlTableState"
import { useCurrentUserAccess } from "@/lib/access-control"
import { api } from "@/lib/api"
import type { HomeSamplesPayload } from "@/lib/generated"
import { DEFAULT_ENVIRONMENT } from "@/lib/defaults"
import { shortCount } from "@/lib/detail-formatters"
import { sampleListLayoutForUser, sampleListModernViewTriedForUser, useUpdateUiSettings, type SampleListLayout } from "@/lib/user-settings"
import { TABLE_PAGE_SIZE_OPTIONS } from "@/lib/defaults"
import { useQuery } from "@tanstack/react-query"
import { icon } from "@/lib/assets"
import { useEffect, useMemo, useState } from "react"
import { Link, useSearchParams } from "react-router-dom"
import { DEFAULT_LIVE_SORTING, DEFAULT_REPORTED_SORTING, positivePage, resetSamplePagination, type SampleTab } from "./sample-list-presentation"
import { useSampleColumns, sampleExportColumns } from "./useSampleColumns"

const sampleSections = {
  live: { title: "Live samples", description: "Samples awaiting review or active analysis.", Icon: icon.activity },
  reported: { title: "Reported samples", description: "Samples with saved clinical reports.", Icon: icon.fileText },
}

function sectionPage(params: URLSearchParams, section: SampleTab, page: number, size: number, sort: string) {
  const prefix = section === "live" ? "live" : "done"
  params.set(`${prefix}_page`, String(page))
  params.set(`${prefix}_per_page`, String(size))
  params.set(`${section}_sort`, sort)
}

function useSampleWorklist(params: URLSearchParams, user: ReturnType<typeof useCurrentUserAccess>["data"], enabled = true) {
  const query = params.toString()
  return useQuery({
    queryKey: ["samples", user?.username, user?.assay_access, user?.roles, query],
    enabled: enabled && Boolean(user),
    meta: { backgroundIndicator: false },
    queryFn: ({ signal }) => api.get<HomeSamplesPayload>(`/samples?${query}`, { signal }).then(res => res.data),
  })
}

export function Samples() {
  const [searchParams, setSearchParams] = useSearchParams()
  const currentUserQuery = useCurrentUserAccess()
  const updateUiSettings = useUpdateUiSettings()
  const { pageSize: preferredPageSize, setPageSize: persistPageSize } = useTablePreferences()

  // Extract filters from URL
  const category = searchParams.get("panel_type") || searchParams.get("category")
  const assay = searchParams.get("assay")
  const panelTech = searchParams.get("panel_tech")
  const group = searchParams.get("assay_group") || searchParams.get("group")
  const profileScope = searchParams.get("profile_scope") === "all" ? "all" : DEFAULT_ENVIRONMENT
  const activeTab: SampleTab = searchParams.get("sample_tab") === "reported" ? "reported" : "live"
  const searchStr = searchParams.get("search_str") || ""
  const dateRange = parseDateRangePreset(searchParams.get("date_range"))
  const customDateFrom = searchParams.get("date_from") || ""
  const customDateUntil = searchParams.get("date_until") || ""
  const requestedPageSize = Number(searchParams.get("sample_per_page") || preferredPageSize)
  const samplePageSize = TABLE_PAGE_SIZE_OPTIONS.includes(requestedPageSize as typeof TABLE_PAGE_SIZE_OPTIONS[number])
    ? requestedPageSize
    : preferredPageSize
  const livePage = positivePage(searchParams.get("live_page"))
  const reportedPage = positivePage(searchParams.get("reported_page"))
  const sampleListLayout = sampleListLayoutForUser(currentUserQuery.data)
  const modernViewTried = sampleListModernViewTriedForUser(currentUserQuery.data)
  const { addedFrom, addedUntil } = useMemo(
    () => resolveDateRange(dateRange, customDateFrom, customDateUntil),
    [dateRange, customDateFrom, customDateUntil],
  )
  const liveTableState = useUrlTableState({ prefix: "live" })
  const reportedTableState = useUrlTableState({ prefix: "reported" })
  const liveSorting = liveTableState.sorting.length ? liveTableState.sorting : DEFAULT_LIVE_SORTING
  const reportedSorting = reportedTableState.sorting.length
    ? reportedTableState.sorting
    : DEFAULT_REPORTED_SORTING
  const liveSortParam = liveTableState.sortParam || "added:desc"
  const reportedSortParam = reportedTableState.sortParam || "latest_reported:desc"

  const [searchInput, setSearchInput] = useState(searchStr)
  const [customDateFromDraft, setCustomDateFromDraft] = useState(customDateFrom)
  const [customDateUntilDraft, setCustomDateUntilDraft] = useState(customDateUntil)

  useEffect(() => {
    setCustomDateFromDraft(customDateFrom)
    setCustomDateUntilDraft(customDateUntil)
  }, [customDateFrom, customDateUntil])

  const filters = new URLSearchParams({ profile_scope: profileScope })
  if (category) filters.set("panel_type", category)
  if (panelTech) filters.set("panel_tech", panelTech)
  if (assay) filters.set("assay", assay)
  if (group) filters.set("assay_group", group)
  if (searchStr) filters.set("search_str", searchStr)
  if (addedFrom) filters.set("added_from", addedFrom)
  if (addedUntil) filters.set("added_until", addedUntil)
  const classic = sampleListLayout === "classic"
  const pageParams = new URLSearchParams(filters)
  pageParams.set("section", classic ? "both" : activeTab)
  pageParams.set("result", "table")
  if (classic || activeTab === "live") sectionPage(pageParams, "live", livePage, samplePageSize, liveSortParam)
  if (classic || activeTab === "reported") sectionPage(pageParams, "reported", reportedPage, samplePageSize, reportedSortParam)
  const pageQuery = useSampleWorklist(pageParams, currentUserQuery.data)
  const countParams = new URLSearchParams(filters)
  countParams.set("section", activeTab === "live" ? "reported" : "live")
  countParams.set("result", "count")
  const countQuery = useSampleWorklist(countParams, currentUserQuery.data, !classic)
  const live = classic || activeTab === "live" ? pageQuery : countQuery
  const reported = classic || activeTab === "reported" ? pageQuery : countQuery
  const hasAssignments = (live.data ?? reported.data)?.has_sample_assignments

  const showAllProfiles = profileScope === "all"
  const setProfileScope = (nextScope: typeof DEFAULT_ENVIRONMENT | "all") => {
    const newParams = new URLSearchParams(searchParams)
    if (nextScope === "all") newParams.set("profile_scope", "all")
    else newParams.delete("profile_scope")
    resetSamplePagination(newParams)
    setSearchParams(newParams)
  }
  const setSampleTab = (nextTab: SampleTab) => {
    const newParams = new URLSearchParams(searchParams)
    if (nextTab === "reported") newParams.set("sample_tab", "reported")
    else newParams.delete("sample_tab")
    setSearchParams(newParams)
  }
  const setSampleListLayout = (layout: SampleListLayout) => {
    if (layout === sampleListLayout || updateUiSettings.isPending) return
    updateUiSettings.mutate({
      sample_list_layout: layout,
      ...(layout === "modern" ? { sample_list_modern_view_tried: true } : {}),
    })
  }
  const updateSampleFilter = (key: string, value: string, defaultValue = "") => {
    const newParams = new URLSearchParams(searchParams)
    if (!value || value === defaultValue) newParams.delete(key)
    else newParams.set(key, value)
    resetSamplePagination(newParams)
    setSearchParams(newParams)
  }
  const applyCustomDateRange = () => {
    const newParams = new URLSearchParams(searchParams)
    if (customDateFromDraft) newParams.set("date_from", customDateFromDraft)
    else newParams.delete("date_from")
    if (customDateUntilDraft) newParams.set("date_until", customDateUntilDraft)
    else newParams.delete("date_until")
    resetSamplePagination(newParams)
    setSearchParams(newParams)
  }
  const setSamplePage = (state: SampleTab, pageNumber: number) => {
    const newParams = new URLSearchParams(searchParams)
    const key = state === "live" ? "live_page" : "reported_page"
    if (pageNumber <= 1) newParams.delete(key)
    else newParams.set(key, String(pageNumber))
    setSearchParams(newParams)
  }
  const columns = useSampleColumns()
  const liveColumns = useMemo(
    () => columns.filter((column) => column.id !== "latest_reported"),
    [columns],
  )
  const liveSamples = live.data?.live_samples ?? []
  const reportedSamples = reported.data?.done_samples ?? []
  const liveTotal = live.data?.live_total ?? liveSamples.length
  const reportedTotal = reported.data?.done_total ?? reportedSamples.length
  const samples = activeTab === "reported" ? reportedSamples : liveSamples

  const prepareExport = async (rows: Record<string, unknown>[], state: SampleTab, signal: AbortSignal) => {
    const params = new URLSearchParams(filters)
    params.set("result", "export")
    sectionPage(params, "live", livePage, samplePageSize, liveSortParam)
    sectionPage(params, "reported", reportedPage, samplePageSize, reportedSortParam)
    const { data } = await api.get<HomeSamplesPayload>(`/samples?${params}`, { signal, errorNotice: "inline" })
    const available = state === "live" ? data.live_samples : data.done_samples
    const byId = new Map(available.map(row => [row._id, row]))
    const enriched = rows.map(row => {
      const match = byId.get(row._id)
      if (!match) throw new Error("The sample page changed. Refresh the table and export again.")
      return match
    })
    return { rows: enriched, columns: sampleExportColumns(data.live_samples, data.done_samples) }
  }
  const filtered = Boolean(category || panelTech || assay || group || searchStr || dateRange !== "all")
  const renderSampleTable = (rows: Record<string, unknown>[], state: SampleTab) => {
    const { title, description, Icon } = sampleSections[state]
    const query = state === "live" ? live : reported
    if (query.error) return <p role="alert">{title} · {displayError(query.error, "Reload this view to try again.")}</p>
    if (!query.data) return <output className="block p-3 text-muted-foreground">Loading {title.toLowerCase()}…</output>
    return (
      <DataTable
        key={`${currentUserQuery.data?.username}:${state}`}
        columns={state === "reported" ? columns : liveColumns}
        data={rows}
        filename={`${state}_samples.csv`}
        prepareExport={(visibleRows, signal) => prepareExport(visibleRows, state, signal)}
        rowLabel="samples"
        totalCount={state === "live" ? liveTotal : reportedTotal}
        page={state === "live" ? livePage : reportedPage}
        perPage={samplePageSize}
        hasNext={Boolean(state === "live" ? live.data?.has_next_live : reported.data?.has_next_done)}
        hasPrevious={(state === "live" ? livePage : reportedPage) > 1}
        onPageChange={(nextPage) => setSamplePage(state, nextPage)}
        hideSearch
        stateKey={`samples.${state}`}
        sortingState={state === "reported" ? reportedSorting : liveSorting}
        manualSorting
        onSortingChange={(value) => {
          const tableState = state === "reported" ? reportedTableState : liveTableState
          tableState.setSorting(value)
          tableState.updateTableSearchParams({ page: 1, sorting: value })
        }}
        getRowClassName={() => "group"}
        toolbarHeading={sampleListLayout === "classic" && (
          <div className="flex items-center gap-2.5">
            <span className={`grid size-8 shrink-0 place-items-center rounded-md border ${state === "live" ? "border-primary/25 bg-primary/10 text-primary" : "border-pass/30 bg-pass/10 text-pass"}`}>
              <Icon aria-hidden="true" className="size-4" />
            </span>
            <div>
              <h2 id={`${state}-samples-heading`} className="text-base font-semibold leading-tight">{title}</h2>
              <p className="text-xs text-muted-foreground">{description}</p>
            </div>
          </div>
        )}
        emptyMessage={filtered
          ? `No ${title.toLowerCase()} match. Clear the filters or try another search.`
          : state === "live" ? "No live samples yet. Imported samples appear here when available to your account."
          : "No reported samples yet. Samples appear here after reporting."}
      />
    )
  }

  if (currentUserQuery.isLoading || pageQuery.isLoading) {
    return <AppLoader label="Loading samples" />
  }

  const error = currentUserQuery.error || pageQuery.error
  if (error) {
    return (
      <div className="p-8">
        <div className="bg-destructive/10 text-destructive border-l-4 border-destructive p-4 rounded">
          <p className="font-bold">Failed to load samples</p>
          <p>{displayError(error, "No usable response was received. Reload this view to try again.")}</p>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-full flex-col bg-muted/20">
      <PageShell
        eyebrow="Cases"
        title="Samples"
        description="Manage and analyze loaded genomic cases."
        actions={
          <div className="flex min-w-0 flex-wrap items-center gap-2">
            <SegmentedControl
              ariaLabel="Sample profile scope"
              value={showAllProfiles ? "all" : "production"}
              onValueChange={(scope) => setProfileScope(scope === "all" ? "all" : DEFAULT_ENVIRONMENT)}
              items={[
                { value: "production", label: "Production" },
                { value: "all", label: "All profiles" },
              ]}
            />
            <form
              onSubmit={(e) => {
                e.preventDefault()
                const newParams = new URLSearchParams(searchParams)
                if (searchInput) newParams.set("search_str", searchInput)
                else newParams.delete("search_str")
                resetSamplePagination(newParams)
                setSearchParams(newParams)
              }}
              className="relative flex min-w-0 max-w-full flex-auto items-end gap-2"
            >
                <SearchInput
                  type="text"
                  label="Search samples"
                  placeholder="Search samples..."
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                />
              <Button type="submit">Search</Button>
            </form>
          </div>
        }
      >

        {/* Filters Summary */}
        {(filtered || showAllProfiles) && (
          <Surface variant="card" className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground px-5 py-3 [&_[data-slot=badge]]:max-w-full [&_[data-slot=badge]]:whitespace-normal">
            <span className="mr-2 text-xs font-semibold uppercase tracking-wider">Active Filters</span>
            <Badge variant="secondary" className="uppercase bg-primary/10 text-primary hover:bg-primary/20 rounded-md">{showAllProfiles ? "all profiles" : DEFAULT_ENVIRONMENT}</Badge>
            {searchStr && <Badge variant="secondary" className="bg-primary/10 text-primary hover:bg-primary/20 rounded-md">Search: {searchStr}</Badge>}
            {category && <Badge variant="secondary" className="uppercase bg-primary/20 text-primary hover:bg-primary/30 rounded-md">{category}</Badge>}
            {panelTech && <Badge variant="secondary" className="uppercase bg-primary/20 text-primary hover:bg-primary/30 rounded-md">{panelTech}</Badge>}
            {assay && <Badge variant="secondary" className="uppercase bg-primary/20 text-primary hover:bg-primary/30 rounded-md">{assay}</Badge>}
            {group && <Badge variant="secondary" className="uppercase bg-secondary text-secondary-foreground hover:bg-secondary/80 rounded-md shadow-sm">{group}</Badge>}
            {dateRange !== "all" && <Badge variant="secondary" className="bg-primary/10 text-primary hover:bg-primary/20 rounded-md">{dateRangeLabel(dateRange)}</Badge>}
            <Link to="/samples" className="text-xs font-bold text-destructive hover:underline ml-auto bg-destructive/10 px-3 py-1 rounded-md" onClick={() => setSearchInput("")}>Clear All</Link>
          </Surface>
        )}

        <Surface variant="card" className="p-4">
          <div className="mb-3 flex flex-wrap items-end gap-3 border-b border-border/60 pb-3" aria-label="Sample date and limit filters">
            <DateRangeFilter
              idPrefix="sample-date"
              preset={dateRange}
              from={customDateFromDraft}
              until={customDateUntilDraft}
              onPresetChange={(preset) => updateSampleFilter("date_range", preset, "all")}
              onFromChange={setCustomDateFromDraft}
              onUntilChange={setCustomDateUntilDraft}
              onApply={applyCustomDateRange}
            />
            <div className="space-y-1">
              <label htmlFor="sample-page-size" className="block type-meta font-semibold text-muted-foreground">Maximum rows per page</label>
              <PageSizeSelect
                id="sample-page-size"
                className="h-9 min-w-[105px] px-3 text-sm font-medium"
                value={samplePageSize}
                onValueChange={(nextPageSize) => {
                  persistPageSize(nextPageSize)
                  updateSampleFilter("sample_per_page", String(nextPageSize), String(preferredPageSize))
                }}
              />
            </div>
            <div className="ml-auto space-y-1">
              <span className="block type-meta font-semibold text-muted-foreground">Layout</span>
              <SegmentedControl
                ariaLabel="Sample list layout"
                value={sampleListLayout}
                onValueChange={(value) => setSampleListLayout(value as SampleListLayout)}
                items={[
                  { value: "classic", label: "Classic" },
                  { value: "modern", label: "Modern" },
                ]}
              />
            </div>
          </div>
          {hasAssignments !== false && sampleListLayout === "classic" && !modernViewTried && (
            <div className="mb-3">
              <LayoutDiscoveryBanner onTryModern={() => setSampleListLayout("modern")} />
            </div>
          )}
          {hasAssignments === false ? (
            <div role="status" className="rounded-md border border-border bg-muted/60 px-4 py-3">
              <h2 className="text-base font-semibold">No sample access assigned</h2>
              <p className="mt-1 text-sm text-muted-foreground">Ask an administrator to select an environment for your assay under Users → Assay and environment access.</p>
            </div>
          ) : sampleListLayout === "modern" ? (
            <>
              <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-md border border-border bg-muted/60 px-3 py-2">
                <SegmentedControl
                  ariaLabel="Sample state"
                  className="sample-state-tabs"
                  value={activeTab}
                  onValueChange={setSampleTab}
                  items={[
                    { value: "live", label: <>Live samples <span className="ml-1.5 rounded-full bg-background/75 px-1.5 py-0.5 type-label text-foreground">{live.data && !live.error ? shortCount(liveTotal) : "—"}</span></> },
                    { value: "reported", label: <>Reported samples <span className="ml-1.5 rounded-full bg-background/75 px-1.5 py-0.5 type-label text-foreground">{reported.data && !reported.error ? shortCount(reportedTotal) : "—"}</span></> },
                  ]}
                />
                <p className="text-xs font-semibold text-muted-foreground">
                  {sampleSections[activeTab].description}
                </p>
              </div>
              {renderSampleTable(samples, activeTab)}
            </>
          ) : (
            <div className="space-y-5">
              <section aria-labelledby="live-samples-heading">
                {renderSampleTable(liveSamples, "live")}
              </section>
              <section aria-labelledby="reported-samples-heading">
                {renderSampleTable(reportedSamples, "reported")}
              </section>
            </div>
          )}
        </Surface>
      </PageShell>
    </div>
  )
}
