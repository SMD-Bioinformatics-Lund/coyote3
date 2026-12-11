// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { SegmentedControl } from "@/components/ui/segmented-control"
import { api } from "@/lib/api"
import { useQuery } from "@tanstack/react-query"
import { useEffect, useMemo, useState } from "react"
import { useLocation, useMatch, useNavigate, useParams, useSearchParams } from "react-router-dom"
import { icon } from "@/lib/assets"

import { CommentsPanel } from "@/components/comments/CommentsPanel"
import { AppLoader } from "@/components/layout/AppLoader"
import { LayoutDiscoveryBanner } from "@/components/layout/LayoutDiscoveryBanner"
import { PageFrame } from "@/components/layout/PageFrame"
import { useCurrentUserAccess } from "@/lib/access-control"
import { moduleIsEnabled, useApplicationModules } from "@/lib/app-module-state"
import { isFindingSection, sampleDetailPath, sampleUrlKey, sampleWorkspacePath } from "@/lib/sample-routing"
import { hasSampleFile, sampleFileName } from "@/lib/sample-shape"
import {
  analysisLayoutForUser,
  analysisModernViewTriedForUser,
  useUpdateUiSettings,
  type AnalysisLayout,
} from "@/lib/user-settings"
import { CNVTab } from "./CNVTab"
import { CoverageTab } from "./CoverageTab"
import { usesLegacyIntervalCoverage } from "./coverage-presentation"
import { BiomarkersTab } from "./BiomarkersTab"
import { FiltersSidebar } from "./FiltersSidebar"
import {
  ClassicAnalysisFiltersSidebar,
  FILTERABLE_ANALYSIS_SECTIONS,
  FindingsTab,
  type AnalysisFilterSection,
  type FindingSection,
} from "./FindingsTab"
import { FusionsTab } from "./FusionsTab"
import { OverviewTab } from "./OverviewTab"
import { PanelSummary } from "./PanelSummary"
import { ReportsTab } from "./ReportsTab"
import { RnaAnalysisTab } from "./RnaAnalysisTabs"
import { SampleDetailHero } from "./SampleDetailHero"
import { TranslocationsTab } from "./TranslocationsTab"
import { VariantsTab } from "./VariantsTab"

const TABS = [
  { id: "overview", label: "Overview" },
  { id: "snvs", label: "Somatic SNVs", analysis: "SNV", intent: "somatic" },
  { id: "germline-snvs", label: "Germline SNVs", analysis: "SNV", intent: "germline" },
  { id: "cnvs", label: "CNVs", analysis: "CNV" },
  { id: "fusions", label: "Fusions", analysis: "FUSION" },
  { id: "rna-analysis", label: "Expression & Classification", analysis: "RNA_ANALYSIS" },
  { id: "translocations", label: "Translocations", analysis: "TRANSLOCATION" },
  { id: "coverage", label: "Coverage", analysis: "COVERAGE" },
  { id: "biomarkers", label: "Biomarker analysis" },
  { id: "reports", label: "Reports" }
]

function visibleTabs(sample: any, context: any, modules?: any) {
  if (context?.overview_warning) return TABS.filter(tab => tab.id === "overview")
  const configured = new Set((context?.analysis_sections || []).map((item: string) => String(item).toUpperCase()))
  const hasCount = (key: string) => {
    return Object.entries(sample?.data_counts || {}).some(([candidate, value]) => (
      candidate.toLowerCase() === key.toLowerCase()
      && (value === true || Number(value || 0) > 0)
    ))
  }
  const hasAnalysis = (...keys: string[]) => keys.some((key) => configured.has(key))
  const omicsLayer = String(sample?.asp_category || "").toLowerCase()
  const analysisIntents = new Set(
    (context?.snv_filter_intents || [])
      .map((intent: unknown) => String(intent).toLowerCase()),
  )
  return TABS.filter((tab) => {
    if (tab.id === "reports") return moduleIsEnabled(modules, "reports")
    if (tab.id === "biomarkers") return omicsLayer === "dna" && moduleIsEnabled(modules, "dna_analysis") && hasAnalysis("HRD", "MSI", "TMB")
    if (["snvs", "germline-snvs", "cnvs", "translocations", "coverage"].includes(tab.id) && !moduleIsEnabled(modules, "dna_analysis")) return false
    if (["fusions", "rna-analysis"].includes(tab.id) && !moduleIsEnabled(modules, "rna_analysis")) return false
    if (tab.id === "coverage") {
      const isDna = String(sample?.asp_category || "").toLowerCase() === "dna"
      const hasResource = hasSampleFile(sample, "cov") || hasSampleFile(sample, "coverage") || hasCount("cov") || hasCount("coverage")
      const hasLegacyIntervals = usesLegacyIntervalCoverage(sample) && hasCount("coverage")
      return isDna && hasResource && (hasAnalysis("COVERAGE") || hasLegacyIntervals)
    }
    if (!("analysis" in tab)) return true
    if (tab.id === "snvs" || tab.id === "germline-snvs") {
      const hasResource = hasSampleFile(sample, "vcf_files") || hasCount("snvs")
      return (
        hasResource &&
        analysisIntents.has(tab.intent || "somatic") &&
        hasAnalysis("SNV", "SMALL_VARIANT")
      )
    }
    if (tab.id === "cnvs") {
      const hasResource = hasSampleFile(sample, "cnv") || hasCount("cnvs")
      return hasResource && hasAnalysis("CNV")
    }
    if (tab.id === "translocations") {
      const hasResource = hasSampleFile(sample, "transloc") || hasCount("transloc")
      return hasResource && hasAnalysis("TRANSLOCATION", "TRANSLOC")
    }
    if (tab.id === "fusions") {
      const hasResource = hasSampleFile(sample, "fusion_files") || hasCount("fusions")
      return omicsLayer === "rna" && hasResource && hasAnalysis("FUSION")
    }
    if (tab.id === "rna-analysis") {
      const hasExpression = (hasSampleFile(sample, "expression_path") || hasCount("rna_expression")) && hasAnalysis("EXPRESSION")
      const hasClassification = (hasSampleFile(sample, "classification_path") || hasCount("rna_classification")) && hasAnalysis("CLASSIFICATION")
      return omicsLayer === "rna" && (hasExpression || hasClassification)
    }
    return configured.has(String(tab.analysis).toUpperCase())
  }).map(tab => "intent" in tab && context?.snv_filter_mode === "shared"
    ? { ...tab, label: "SNVs" } : tab)
}

export function SampleDetail() {
  const { id } = useParams()
  const [filterRequest, setFilterRequest] = useState<{ section: string } | null>(null)
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const location = useLocation()
  const findingsRoute = useMatch("/findings/:id")
  const requestedTab = searchParams.get("tab") ?? (findingsRoute ? "findings" : null)
  const requestedIntent = searchParams.get("intent") === "germline" ? "germline" : "somatic"
  const modulesQuery = useApplicationModules()
  const currentUserQuery = useCurrentUserAccess()
  const updateUiSettings = useUpdateUiSettings()
  const { data, isLoading, error } = useQuery({
    queryKey: ['sample', sampleUrlKey(null, id)],
    queryFn: ({ signal }) => api.get(`${sampleDetailPath(null, id)}/edit-context?include_counts=false`, { signal }).then(res => res.data),
    staleTime: 0,
    refetchOnMount: "always",
    refetchOnWindowFocus: true,
  })
  const sample = data?.sample || {}
  const sampleRouteKey = sampleUrlKey(sample, id)
  const sampleReportType: "dna" | "rna" =
    String(sample?.asp_category || "").toLowerCase() === "rna" ? "rna" : "dna"
  const tabs = useMemo(() => visibleTabs(data?.sample || {}, data, modulesQuery.data), [data, modulesQuery.data])
  const analysisLayout = analysisLayoutForUser(currentUserQuery.data)
  const modernViewTried = analysisModernViewTriedForUser(currentUserQuery.data)
  const findingSections = useMemo<FindingSection[]>(
    () => tabs.flatMap((tab) => (
      isFindingSection(tab.id)
        ? [{ id: tab.id, label: tab.label }]
        : []
    )),
    [tabs],
  )
  const classicFilterSections = useMemo<AnalysisFilterSection[]>(
    () => tabs
      .filter((tab) => FILTERABLE_ANALYSIS_SECTIONS.has(tab.id))
      .map((tab) => ({ id: tab.id, label: tab.label })),
    [tabs],
  )
  const navigationTabs = useMemo(() => {
    if (analysisLayout === "modern") return tabs
    const compactTabs = tabs.filter((tab) => ["overview", "coverage", "biomarkers", "reports"].includes(tab.id))
    if (findingSections.length > 0) {
      compactTabs.splice(1, 0, { id: "findings", label: "Findings" })
    }
    return compactTabs
  }, [analysisLayout, findingSections.length, tabs])
  const modernDefaultTab = sampleReportType === "rna" && tabs.some((tab) => tab.id === "fusions")
    ? "fusions"
    : tabs.some((tab) => tab.id === "snvs") ? "snvs" : "overview"
  const modernFindingsTab = modernDefaultTab === "overview" ? findingSections[0]?.id ?? "overview" : modernDefaultTab
  const defaultTab = analysisLayout === "modern" ? modernDefaultTab : (findingSections.length ? "findings" : "overview")
  let canonicalRequestedTab = requestedTab || defaultTab
  if (requestedTab === "findings" && analysisLayout === "modern") canonicalRequestedTab = modernFindingsTab
  if (requestedTab === "snvs" && requestedIntent === "germline") canonicalRequestedTab = "germline-snvs"
  if (requestedTab === "expression" || requestedTab === "classification") canonicalRequestedTab = "rna-analysis"
  const requestedFindingTab = findingSections.some(section => section.id === canonicalRequestedTab) ? canonicalRequestedTab : null
  const activeTab = analysisLayout === "classic" && requestedFindingTab
    ? "findings"
    : navigationTabs.some((tab) => tab.id === canonicalRequestedTab) ? canonicalRequestedTab : "overview"
  const filterTab = activeTab
  const viewingFindings = activeTab === "findings" || isFindingSection(activeTab)
  const activeIntent = filterTab === "germline-snvs" ? "germline" : "somatic"
  const showComments = activeTab === "findings" || ["snvs", "germline-snvs", "cnvs", "fusions", "translocations"].includes(activeTab)
  const modernFilterTab = ["snvs", "germline-snvs", "cnvs", "fusions", "translocations", "coverage"].includes(activeTab)
  const showClassicAnalysisFilters = analysisLayout === "classic"
    && ["findings", "coverage"].includes(activeTab)
    && classicFilterSections.length > 0
  const showFilters = analysisLayout === "modern" && modernFilterTab
  const suggestionPath = String(sample?.asp_category || "").toLowerCase() === "rna"
    ? `/samples/${sampleRouteKey}/fusions/comment-suggestion`
    : `/samples/${sampleRouteKey}/small-variants/comment-suggestion`
  const commentSuggestion = useQuery({
    queryKey: ["sample-comment-suggestion", sampleRouteKey, sample?.asp_category, activeIntent],
    queryFn: () => api.get(`${suggestionPath}?intent=${activeIntent}`).then((res) => res.data),
    enabled: false,
    staleTime: 0,
  })
  const requestCommentSuggestion = async () => {
    if (!data || !showComments || !sampleRouteKey) return ""
    const result = await commentSuggestion.refetch()
    return String(result.data?.suggested_text || "")
  }
  useEffect(() => {
    if (!id || !data || currentUserQuery.isLoading || modulesQuery.isLoading) return
    const tab = requestedTab === "findings" && findingSections.length ? "findings" : activeTab
    const canonical = sampleWorkspacePath(sampleRouteKey, tab, searchParams)
    if (location.pathname + location.search !== canonical) {
      navigate(canonical + location.hash, { replace: true, state: location.state })
    }
  }, [activeTab, currentUserQuery.isLoading, data, findingSections.length, id, location, modulesQuery.isLoading, navigate, requestedTab, sampleRouteKey, searchParams])

  const selectTab = (tabId: string) => {
    navigate(sampleWorkspacePath(sampleRouteKey, tabId, searchParams), { replace: true })
  }

  const selectAnalysisLayout = (layout: AnalysisLayout) => {
    if (layout === analysisLayout || updateUiSettings.isPending) return
    updateUiSettings.mutate({
      analysis_layout: layout,
      ...(layout === "modern" ? { analysis_modern_view_tried: true } : {}),
    })
    setSearchParams((current) => {
      const params = new URLSearchParams(current)
      if (layout === "classic" && isFindingSection(activeTab)) {
        params.set("tab", "findings")
        params.delete("intent")
      } else if (layout === "modern" && activeTab === "findings") {
        params.set("tab", modernFindingsTab)
        if (modernFindingsTab === "germline-snvs") params.set("intent", "germline")
        else params.delete("intent")
      }
      return params
    }, { replace: true })
  }

  if (isLoading) {
    return <AppLoader label="Loading sample" />
  }

  if (error) {
    return (
      <div className="p-8 text-destructive">
        <h2 className="text-2xl font-bold mb-4">Error loading sample</h2>
        <p>{displayError(error, "No usable response was received. Reload this view to try again.")}</p>
      </div>
    )
  }

  return (
    <PageFrame className="flex-1">
      <SampleDetailHero sample={sample} context={data} />

      <nav className="sample-workspace-navigation" aria-label="Sample workspace">
        <div className="sample-workspace-tab-scroll">
          <SegmentedControl
            ariaLabel="Sample analysis views"
            className="sample-workspace-tabs min-w-max"
            value={activeTab}
            onValueChange={selectTab}
            items={navigationTabs.map((tab) => {
              const Icon = tab.id === "overview" ? icon.layoutDashboard
                : tab.id === "coverage" ? icon.chartNoAxesCombined
                : tab.id === "reports" ? icon.fileText : icon.microscope
              return { value: tab.id, label: <><Icon className="size-4" aria-hidden="true" />{tab.label}</> }
            })}
          />
        </div>
        {!data?.overview_warning && activeTab !== "reports" && (
          <div className="sample-workspace-layout">
            <SegmentedControl
              ariaLabel="Analysis layout"
              className="min-w-[190px]"
              value={analysisLayout}
              onValueChange={selectAnalysisLayout}
              items={[
                { value: "classic", label: "Classic" },
                { value: "modern", label: "Modern" },
              ]}
            />
          </div>
        )}
      </nav>

      <div className="flex items-start gap-1.5">
          {/* Main Content Area */}
          <div className="flex-1 min-w-0">
            <div className={activeTab === "overview" || viewingFindings ? undefined : "rounded-xl overflow-clip"}>
              {!data?.overview_warning && activeTab !== "reports" && analysisLayout === "classic" && !modernViewTried && (
                <div className="mb-1.5">
                  <LayoutDiscoveryBanner onTryModern={() => selectAnalysisLayout("modern")} />
                </div>
              )}

              <div className="space-y-1.5">
                {viewingFindings && (
                  <PanelSummary sample={sample} context={data} />
                )}

                {activeTab === "overview" && (
                  <OverviewTab key={sampleRouteKey} sampleId={sampleRouteKey} sample={sample} context={data} />
                )}
                {activeTab === "snvs" && <VariantsTab sampleId={sampleRouteKey} intent="somatic" />}
                {activeTab === "germline-snvs" && (
                  <VariantsTab sampleId={sampleRouteKey} intent="germline" />
                )}
                {activeTab === "findings" && (
                  <FindingsTab key={sampleRouteKey}
                    onFilters={section => setFilterRequest({ section })}
                    sampleId={sampleRouteKey}
                    cnvProfileName={sampleFileName(sample, "cnvprofile")}
                    sections={findingSections}
                  />
                )}
                {activeTab === "cnvs" && <CNVTab sampleId={sampleRouteKey} workspaceProfileName={sampleFileName(sample, "cnvprofile")} />}
                {activeTab === "fusions" && <FusionsTab sampleId={sampleRouteKey} />}
                {activeTab === "rna-analysis" && <RnaAnalysisTab sampleId={sampleRouteKey} />}
                {activeTab === "translocations" && <TranslocationsTab sampleId={sampleRouteKey} />}
                {activeTab === "coverage" && <CoverageTab sampleId={sampleRouteKey} sample={sample} />}
                {activeTab === "biomarkers" && <BiomarkersTab sampleId={sample.name || id || sample._id} production={sample.environment === "production"} />}
                {activeTab === "reports" && (
                  <ReportsTab sampleId={sampleRouteKey} reportType={sampleReportType} />
                )}
              </div>
            </div>
            {showComments && (
              <div className="mt-1.5">
                <CommentsPanel
                  sampleId={sampleRouteKey}
                  title="Sample Comments"
                  comments={data?.comments || sample?.comments || []}
                  queryKeys={[["sample", id]]}
                  allowGlobal={false}
                  onRequestSuggestion={requestCommentSuggestion}
                />
              </div>
            )}
          </div>

          {showClassicAnalysisFilters && (
            <ClassicAnalysisFiltersSidebar key={sampleRouteKey}
              request={filterRequest}
              sampleId={sampleRouteKey}
              sample={sample}
              context={data}
              sections={classicFilterSections}
            />
          )}

          {showFilters && (
            <FiltersSidebar
              sampleId={sampleRouteKey}
              sample={sample}
              context={data}
              activeTab={filterTab || "overview"}
              intent={activeIntent}
              collapsedLabel={`${tabs.find((tab) => tab.id === filterTab)?.label || "Filters"} filters`}
            />
          )}
      </div>
    </PageFrame>
  )
}
