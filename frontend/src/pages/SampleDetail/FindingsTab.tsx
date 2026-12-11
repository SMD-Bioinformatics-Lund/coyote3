// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { icon } from "@/lib/assets"
import { useCallback, useLayoutEffect, useMemo, useRef, useState } from "react"
import { fitFindingFilters } from "./fit-finding-filters"
import type { FindingSectionId } from "@/lib/sample-routing"
import { activeFilterSectionForTab, sampleFilterSection } from "@/lib/sample-shape"
import { PinnedFindings } from "./PinnedFindings"
import { FindingsReview, MAX_PINNED_FINDINGS, type Comparison } from "./finding-comparison"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { useDocumentEditor } from "@/hooks/useDocumentEditor"
import { DocumentEditorNotice } from "@/components/admin/DocumentEditorNotice"
import { CNVTab } from "./CNVTab"
import { FusionsTab } from "./FusionsTab"
import { RnaAnalysisTab } from "./RnaAnalysisTabs"
import { TranslocationsTab } from "./TranslocationsTab"
import { VariantsTab } from "./VariantsTab"
import { CollapsedFiltersRail, FiltersSidebar, ResetSampleFilters } from "./FiltersSidebar"

export type FindingSection = {
  id: FindingSectionId
  label: string
}

export type AnalysisFilterSection = {
  id: string
  label: string
}

export const FILTERABLE_ANALYSIS_SECTIONS = new Set([
  "snvs",
  "germline-snvs",
  "cnvs",
  "fusions",
  "translocations",
  "coverage",
])

function FindingPanel({
  section,
  sampleId,
  cnvProfileName,
  onFilters,
}: {
  section: FindingSection
  onFilters?: (id: string) => void
  sampleId: string
  cnvProfileName?: string
}) {
  const tableHeader = (
    <>
      <h2 id={`finding-section-${section.id}`} className="text-base font-semibold text-foreground">
        {section.label}
      </h2>
      {onFilters && FILTERABLE_ANALYSIS_SECTIONS.has(section.id) && <button type="button" className="finding-filter-link"
        aria-label={`Open ${section.label} filters`} onClick={() => onFilters(section.id)}>
        <icon.filter aria-hidden="true" className="size-3.5" /> Filters
      </button>}
    </>
  )

  return (
    <section id={`findings-${section.id}`} tabIndex={-1} aria-labelledby={`finding-section-${section.id}`} className="finding-review-section">
      {section.id === "snvs" && <VariantsTab sampleId={sampleId} intent="somatic" header={tableHeader} />}
      {section.id === "germline-snvs" && <VariantsTab sampleId={sampleId} intent="germline" header={tableHeader} />}
      {section.id === "cnvs" && <CNVTab sampleId={sampleId} workspaceProfileName={cnvProfileName} header={tableHeader} />}
      {section.id === "fusions" && <FusionsTab sampleId={sampleId} header={tableHeader} />}
      {section.id === "rna-analysis" && <RnaAnalysisTab sampleId={sampleId} header={tableHeader} />}
      {section.id === "translocations" && <TranslocationsTab sampleId={sampleId} header={tableHeader} />}
    </section>
  )
}

function filterGroupSummary(sample: any, tab: string) {
  const section = activeFilterSectionForTab(tab)
  if (!section) return ""
  const filters = sampleFilterSection(sample, section, tab === "germline-snvs" ? "germline" : "somatic") ?? {}
  const values: string[] = []
  const add = (label: string, value: unknown) => { if (value != null && value !== "") values.push(`${label} ${value}`) }
  if (section === "snv") {
    if (filters.min_freq != null) add("Min VAF", `${Number((filters.min_freq * 100).toFixed(3))}%`)
    add("Min depth", filters.min_depth)
  } else if (section === "cnv") {
    add("Gain", filters.cnv_gain_cutoff)
    add("Loss", filters.cnv_loss_cutoff)
  } else if (section === "coverage") {
    add("Warning", filters.warn_cov)
    add("Error", filters.error_cov)
  } else if (Array.isArray(filters.fusionlists)) {
    values.push(`${filters.fusionlists.length} gene lists`)
  }
  return values.join(" · ")
}

export function ClassicAnalysisFiltersSidebar({
  sampleId,
  sample,
  context,
  sections,
  request,
}: {
  sampleId: string
  sample: any
  context?: any
  request?: { section: string } | null
  sections: AnalysisFilterSection[]
}) {
  const [isCollapsed, setIsCollapsed] = useState(true)
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(sections.slice(0, 1).map(s => s.id)))
  const controls = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    if (!request) return
    setIsCollapsed(false)
    setExpanded(previous => new Set([...previous, request.section]))
  }, [request])
  useLayoutEffect(() => {
    if (!request || isCollapsed) return
    const panel = controls.current
    const button = panel?.querySelector<HTMLButtonElement>(`[data-filter="${request.section}"]`)
    if (panel && button) {
      panel.scrollTop += button.getBoundingClientRect().top - panel.getBoundingClientRect().top
      button.focus({ preventScroll: true })
    }
  }, [request, isCollapsed])
  const access = useCurrentUserAccess()
  const documentEditor = useDocumentEditor("sample-filters", sampleId, !isCollapsed && hasPermission(access.data, "sample:edit:own"))
  const filterableSections = sections.filter((section) => FILTERABLE_ANALYSIS_SECTIONS.has(section.id))
  if (filterableSections.length === 0) return null

  if (isCollapsed) {
    return (
      <div className="sticky top-1" aria-label="All finding filters">
        <CollapsedFiltersRail
          label="Finding filters"
          onExpand={() => setIsCollapsed(false)}
          ariaLabel="Expand finding filters"
        />
      </div>
    )
  }

  return (
    <aside ref={fitFindingFilters} aria-label="All finding filters" className="finding-filter-drawer sticky top-1 flex w-72 shrink-0 flex-col overflow-hidden rounded-xl border border-border bg-card shadow-sm">
      <div className="flex shrink-0 items-center gap-2 border-b border-border px-3 py-2.5">
        <icon.filter className="h-4 w-4 text-primary" />
        <h2 className="type-card-title">Finding filters</h2>
        <button
          type="button"
          onClick={() => setIsCollapsed(true)}
          className="filter-collapse-button ml-auto"
          title="Collapse finding filters"
          aria-label="Collapse finding filters"
        >
          <icon.chevronRight className="size-5" />
        </button>
      </div>
      <div ref={controls} role="region" aria-label="Filter controls" tabIndex={0} className="min-h-0 overflow-y-auto overscroll-contain">
        <DocumentEditorNotice editor={documentEditor} />
        {filterableSections.map((section, index) => {
          const open = expanded.has(section.id)
          const summary = filterGroupSummary(sample, section.id)
          return <section key={section.id} className="border-t border-border">
            <button type="button" className="flex w-full items-center gap-2 bg-muted/40 px-2 py-2 text-left"
              data-filter={section.id} aria-expanded={open} aria-controls={`filter-controls-${section.id}`}
              onClick={() => setExpanded(previous => {
                const next = new Set(previous)
                if (open) next.delete(section.id)
                else next.add(section.id)
                return next
              })}>
              {open ? <icon.chevronDown className="size-4" /> : <icon.chevronRight className="size-4" />}
              <span><strong className="type-card-title">{section.label}</strong>
                {summary && <span className="block type-meta text-muted-foreground">{summary}</span>}</span>
            </button>
            <div id={`filter-controls-${section.id}`} hidden={!open} className="p-2">
              <FiltersSidebar inline sectionHeading={section.label} showConfigurationUpdate={index === 0}
                sampleId={sampleId} sample={sample} context={context} editor={documentEditor}
                activeTab={section.id} intent={section.id === "germline-snvs" ? "germline" : "somatic"} />
            </div>
          </section>
        })}
      </div>
      <div className="border-t border-border px-2 py-1">
        <ResetSampleFilters sampleId={sampleId} sampleName={sample.name || sampleId} editor={documentEditor}
          disabled={!documentEditor.owned || !hasPermission(access.data, "sample:edit:own")} />
      </div>
    </aside>
  )
}

export function FindingsTab({ sampleId, sections, onFilters, cnvProfileName }: {
  sampleId: string
  cnvProfileName?: string
  sections: FindingSection[]
  onFilters?: (section: string) => void
}) {
  const jumpBar = useRef<HTMLDivElement>(null)
  const [active, setActive] = useState(sections[0]?.id)
  const [counts, setCounts] = useState<Record<string, number | undefined>>({})
  const [pinned, setPinned] = useState<Comparison[]>([])
  const count = useCallback((section: string, matches: number | undefined) => {
    setCounts(previous => previous[section] === matches ? previous : { ...previous, [section]: matches })
  }, [])
  const pin = useCallback((finding: Comparison) => setPinned(previous =>
    previous.length >= MAX_PINNED_FINDINGS || previous.some(item => item.anchor === finding.anchor)
      ? previous : [...previous, finding]), [])
  const remove = useCallback((anchor: string) => setPinned(previous => previous.filter(item => item.anchor !== anchor)), [])
  const refresh = useCallback((finding: Comparison) => setPinned(previous =>
    previous.map(item => item.anchor === finding.anchor ? finding : item)), [])
  const review = useMemo(() => ({ count, pin, pinned, remove, refresh }), [count, pin, pinned, remove, refresh])

  useLayoutEffect(() => {
    const bar = jumpBar.current
    const main = bar?.closest("main")
    if (!bar || !main) return
    const track = () => {
      const bottom = bar.getBoundingClientRect().bottom + 8
      const current = sections.filter(s => {
        const panel = document.getElementById(`findings-${s.id}`)
        return panel && panel.getBoundingClientRect().top <= bottom
      }).at(-1)
      setActive(current?.id ?? sections[0]?.id)
    }
    const resize = () => {
      bar.parentElement?.style.setProperty("--findings-jump-height", `${bar.offsetHeight}px`)
      track()
    }
    resize()
    const observer = new ResizeObserver(resize)
    observer.observe(bar)
    if (bar.parentElement) observer.observe(bar.parentElement)
    main.addEventListener("scroll", track, { passive: true })
    return () => { observer.disconnect(); main.removeEventListener("scroll", track) }
  }, [sections])

  return <FindingsReview.Provider value={review}>
    <div className="classic-findings space-y-1.5">
      <div ref={jumpBar} className="finding-jump-bar">
        <nav aria-label="Jump to finding section" className="flex items-center gap-1 overflow-x-auto">
          <span className="type-label shrink-0 px-1">Jump to</span>
          {sections.map(s => <button key={s.id} type="button" aria-current={active === s.id ? "location" : undefined}
            className="finding-jump-link" onClick={() => {
              const panel = document.getElementById(`findings-${s.id}`)
              panel?.scrollIntoView({ block: "start" })
              panel?.focus({ preventScroll: true })
            }}>{s.label}{counts[s.id] != null && <span className="ml-1 tabular-nums">{counts[s.id]?.toLocaleString()}</span>}</button>)}
        </nav>
        <PinnedFindings pinned={pinned} remove={remove} />
      </div>
      {sections.map(section => <FindingPanel key={section.id} section={section} sampleId={sampleId} cnvProfileName={cnvProfileName} onFilters={onFilters} />)}
    </div>
  </FindingsReview.Provider>
}
