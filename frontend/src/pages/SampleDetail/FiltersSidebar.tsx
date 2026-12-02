// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { fitFindingFilters } from "./fit-finding-filters"
import { Button } from "@/components/ui/button"
import { ConfirmationDialog } from "@/components/ui/confirmation-dialog"
import { Surface } from "@/components/ui/surface"
import { LoadingIndicator } from "@/components/ui/loading-indicator"
import { useEffect, useMemo, useState } from "react"
import type { ReactNode } from "react"
import { icon } from "@/lib/assets"
import { invalidateSampleQueries } from "./sample-queries"
import { ConfigurationApplyButton, type ConfigurationApplication } from "./ConfigurationApplyButton"
import { useIsMutating, useMutation, useQueryClient } from "@tanstack/react-query"
import { api } from "@/lib/api"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { useDocumentEditor } from "@/hooks/useDocumentEditor"
import { DocumentEditorNotice } from "@/components/admin/DocumentEditorNotice"
import { activeFilterSectionForTab, mergeSampleFilterSection } from "@/lib/sample-shape"
import { notifyActionError, notifySuccess } from "@/lib/notifications"

interface FiltersSidebarProps {
  sampleId: string
  sample: any
  context?: any
  activeTab?: string
  intent?: "somatic" | "germline"
  inline?: boolean
  sectionHeading?: string
  showConfigurationUpdate?: boolean
  onClose?: () => void
  collapsedLabel?: string
  editor?: ReturnType<typeof useDocumentEditor>
}

export function CollapsedFiltersRail({
  label,
  onExpand,
  ariaLabel = "Expand filters",
}: {
  label: string
  onExpand: () => void
  ariaLabel?: string
}) {
  return (
    <aside
      className="sticky top-1 flex w-7 shrink-0 overflow-hidden rounded-md border border-primary/10 bg-gradient-to-b from-dna/10 via-card/80 to-rna/10 text-muted-foreground shadow-sm"
      aria-label={label}
    >
      <button
        type="button"
        onClick={onExpand}
        className="flex min-h-24 w-full flex-1 items-center justify-center px-0.5 py-2 transition-colors hover:bg-primary/5 hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
        title={ariaLabel}
        aria-label={ariaLabel}
      >
        <span className="type-label whitespace-nowrap font-medium uppercase tracking-wide [writing-mode:vertical-rl]">
          {label}
        </span>
      </button>
    </aside>
  )
}

const consequences = [
  ["vep_splicing", "Splicing"],
  ["vep_stop_gained", "Stop gained"],
  ["vep_stop_lost", "Stop lost"],
  ["vep_start_lost", "Start lost"],
  ["vep_frameshift", "Frameshift"],
  ["vep_inframe_indel", "Inframe indel"],
  ["vep_missense", "Missense"],
  ["vep_other_coding", "Other coding"],
  ["vep_synonymous", "Synonymous"],
  ["vep_UTR", "UTR"],
  ["vep_non_coding", "Non-coding"],
  ["vep_intronic", "Intronic"],
  ["vep_intergenic", "Intergenic"],
  ["vep_regulatory", "Regulatory"],
  ["vep_feature_elon_trunc", "Feature elongation/truncation"],
  ["vep_transcript_structure", "Transcript structure"],
  ["vep_miRNA", "miRNA"],
  ["vep_NMD", "NMD"],
] as const

const cnvEffects = [
  ["loss", "Loss"],
  ["gain", "Gain"],
] as const

const fusionEffects = [
  ["in-frame", "In-frame"],
  ["out-of-frame", "Out-of-frame"],
] as const

function optionLabel(option: any) {
  if (option?.isgl_id) return option.name || option.display_name || option.displayname || option.isgl_id
  return option?.display_name || option?.displayname || option?.name || option?.label || option?.isgl_id || option?.id || option?._id || String(option)
}

function optionId(option: any) {
  return String(option?.id || option?.isgl_id || option?._id || option?.name || option?.display_name || option)
}

function includesType(option: any, type: string) {
  const listTypes = Array.isArray(option?.list_types) ? option.list_types : []
  const rawTypes = Array.isArray(option?.list_type) ? option.list_type : [option?.list_type]
  const value = [...listTypes, ...rawTypes, option?.type, option?.category, option?.name]
    .filter(Boolean)
    .join(" ")
    .toLowerCase()
  return value.includes(type)
}

function FilterInput({
  label,
  value,
  step,
  onChange,
}: {
  label: string
  value: any
  step?: string
  onChange: (value: number) => void
}) {
  return (
    <label className="space-y-1">
      <span className="type-meta font-semibold uppercase tracking-wider text-muted-foreground">{label}</span>
      <input
        type="number"
        step={step}
        value={value ?? ""}
        onChange={(event) => onChange(event.target.value === "" ? "" as any : Number(event.target.value))}
        className="w-full rounded-md border border-input bg-background px-2 py-1.5 text-xs outline-none focus:ring-2 focus:ring-primary/35"
      />
    </label>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <Surface as="section" variant="inset" className="p-2.5">
      <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-foreground">
        <icon.filter className="h-3.5 w-3.5 text-primary" />
        {title}
      </h4>
      <div className="space-y-2">{children}</div>
    </Surface>
  )
}

function CheckboxList({
  options,
  values,
  onChange,
  empty = "No configured lists.",
}: {
  options: any[]
  values: string[]
  onChange: (values: string[]) => void
  empty?: string
}) {
  if (!options.length) {
    return <p className="rounded-md border border-dashed border-border p-2 text-xs text-muted-foreground">{empty}</p>
  }
  return (
    <div className="filter-options max-h-44 space-y-1 overflow-y-auto pr-1">
      {options.map((option) => {
        const id = optionId(option)
        return (
          <label key={id} className="flex cursor-pointer items-start gap-2 rounded-md px-1.5 py-1 text-xs hover:bg-muted/70">
            <input
              type="checkbox"
              checked={values.includes(id)}
              onChange={(event) => onChange(event.target.checked ? [...values, id] : values.filter((value) => value !== id))}
              className="mt-0.5 rounded border-border text-primary focus:ring-primary"
            />
            <span className="min-w-0 truncate" title={option?.display_name || option?.displayname || optionLabel(option)}>{optionLabel(option)}</span>
          </label>
        )
      })}
    </div>
  )
}

function FusionDescriptionList({
  metadata,
  values,
  onChange,
}: {
  metadata: Record<string, string[]>
  values: string[]
  onChange: (values: string[]) => void
}) {
  const groups = [
    {
      key: "relevant",
      label: "Relevant evidence",
      description: "Include fusions carrying any selected clinically relevant annotation.",
      badgeClass: "badge-fusion-relevant",
      terms: Array.from(new Set(metadata.important || [])),
    },
    {
      key: "exclusion",
      label: "Artifact and exclusion evidence",
      description: "Include fusions carrying any selected context or artifact annotation.",
      badgeClass: "badge-fusion-artifact",
      terms: Array.from(new Set([...(metadata.context || []), ...(metadata.not_important || [])])),
    },
  ]

  if (!groups.some(({ terms }) => terms.length > 0)) {
    return <p className="rounded-md border border-dashed border-border p-2 text-xs text-muted-foreground">No configured description terms.</p>
  }

  return (
    <div className="filter-options max-h-72 space-y-3 overflow-y-auto pr-1">
      {groups.map(({ key, label, description, badgeClass, terms }) => {
        if (!terms.length) return null
        return (
          <fieldset key={key} className="space-y-1.5">
            <p className="type-label font-semibold uppercase tracking-wider text-muted-foreground">{label}</p>
            <p className="type-label leading-4 text-muted-foreground">{description}</p>
            <div className="space-y-1">
              {terms.map((term) => (
                <label key={term} className="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 hover:bg-muted/70">
                  <input
                    type="checkbox"
                    checked={values.includes(term)}
                    onChange={(event) => onChange(
                      event.target.checked
                        ? Array.from(new Set([...values, term]))
                        : values.filter((value) => value !== term),
                    )}
                    className="shrink-0 rounded border-border text-primary focus:ring-primary"
                  />
                  <span
                    className={`${badgeClass} type-badge inline-flex min-h-5 min-w-0 items-center rounded-md border px-2`}
                  >
                    {term}
                  </span>
                </label>
              ))}
            </div>
          </fieldset>
        )
      })}
    </div>
  )
}

export function ResetSampleFilters({ sampleId, sampleName, editor, disabled, onClose }: {
  sampleId: string; sampleName: string; editor: ReturnType<typeof useDocumentEditor>; disabled: boolean; onClose?: () => void
}) {
  const queryClient = useQueryClient()
  const [confirming, setConfirming] = useState(false)
  const mutationKey = ["sample-filters", sampleId]
  const busy = useIsMutating({ mutationKey }) > 0
  const resetFilters = useMutation({
    mutationKey,
    mutationFn: () => api.delete(`/samples/${sampleId}/filters`, editor.options()).then((res) => res.data),
    onSuccess: async () => {
      await invalidateSampleQueries(queryClient, sampleId)
      setConfirming(false)
      onClose?.()
      notifySuccess("Filters reset", `Default assay configuration filters were restored for ${sampleName}.`, "Sample filters", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
    onError: (error) => {
      notifyActionError("Unable to reset filters", error, "Sample filters", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
  })

  return <>
    <Button type="button" variant="outline" size="icon-sm" className="rounded-full"
      title="Reset all sample filters" aria-label="Reset all sample filters" aria-haspopup="dialog"
      disabled={disabled || busy} onClick={() => setConfirming(true)}>
      <icon.rotateCcw className="size-4" aria-hidden="true" />
    </Button>
    <ConfirmationDialog open={confirming} title="Reset all sample filters" confirmLabel="Confirm reset"
      description="Restore assay defaults for every analysis on this sample?"
      isPending={resetFilters.isPending} confirmDisabled={disabled || busy}
      onConfirm={() => resetFilters.mutate()} onCancel={() => setConfirming(false)} />
  </>
}

export function FiltersSidebar({
  sampleId,
  sample,
  context,
  activeTab = "overview",
  intent = "somatic",
  inline = false,
  sectionHeading,
  showConfigurationUpdate = true,
  collapsedLabel,
  onClose,
  editor: sharedEditor,
}: FiltersSidebarProps) {
  const [isCollapsed, setIsCollapsed] = useState(!inline)
  const access = useCurrentUserAccess()
  const mayEdit = hasPermission(access.data, "sample:edit:own")
  const localEditor = useDocumentEditor("sample-filters", sampleId, !sharedEditor && !isCollapsed && mayEdit)
  const documentEditor = sharedEditor || localEditor
  const canEdit = mayEdit && documentEditor.owned
  const activeSection = activeFilterSectionForTab(activeTab)
  const filterLabel = activeSection === "snv" && context?.snv_filter_mode === "shared"
    ? "SNVs" : `${intent} ${activeTab}`
  const sampleName = String(sample?.name || sample?.case_id || sampleId)
  const stored = activeSection ? (sample?.filters ?? sample)?.[intent]?.[activeSection] : null
  const [filters, setFilters] = useState<Record<string, any>>(stored ?? {})
  const queryClient = useQueryClient()

  useEffect(() => {
    setFilters(stored ?? {})
  }, [stored, sampleId, activeSection, intent])

  const listOptions = useMemo(() => {
    const all = [
      ...(context?.assay_panels || []),
      ...(context?.panel_options || []),
      ...(context?.genelist_options || []),
      ...(context?.sample?.assay_panels || []),
    ]
    const fusion = [...(context?.fusionlist_options || []), ...all.filter((option) => includesType(option, "fusion"))]
    const cnv = [...(context?.cnvlist_options || []), ...all.filter((option) => includesType(option, "cnv"))]
    const snv = [...(context?.snv_genelist_options || []), ...all.filter((option) => includesType(option, "snv"))]
    const unique = (items: any[]) => Array.from(new Map(items.map((item) => [optionId(item), item])).values())
    return { snv: unique(snv), cnv: unique(cnv), fusion: unique(fusion) }
  }, [context])

  const mutationKey = ["sample-filters", sampleId]
  const busy = useIsMutating({ mutationKey }) > 0
  const updateFilters = useMutation({
    mutationKey,
    mutationFn: (newFilters: any) => {
      const payload = activeSection ? mergeSampleFilterSection(sample, activeSection, newFilters, intent) : newFilters
      return api.put(`/samples/${sampleId}/filters`, { filters: payload }, documentEditor.options()).then((res) => res.data)
    },
    onSuccess: async () => {
      await invalidateSampleQueries(queryClient, sampleId)
      onClose?.()
      notifySuccess("Filters applied", `${activeTab || "Sample"} filters were saved for ${sampleName}.`, "Sample filters", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
    onError: (error) => {
      notifyActionError("Unable to apply filters", error, "Sample filters", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
  })

  const applyLatestAspc = useMutation({
    mutationKey,
    mutationFn: (request: ConfigurationApplication) => api.post(`/samples/${sampleId}/aspc/apply-latest`, request, documentEditor.options()).then((res) => res.data),
    onSuccess: async (result) => {
      await invalidateSampleQueries(queryClient, sampleId)
      const applied = result?.meta?.applied_aspc
      notifySuccess(
        "Latest assay configuration applied",
        `${sampleName} now uses ${applied?.aspc_id || "the latest assay configuration"}${applied?.version ? ` v${applied.version}` : ""}.`,
        "Assay configuration",
        { type: "sample", id: sampleId, name: sampleName, sampleName },
      )
    },
    onError: (error) => notifyActionError("Unable to apply latest assay configuration", error, "Assay configuration", {
      type: "sample", id: sampleId, name: sampleName, sampleName,
    }),
  })

  const setValue = (key: string, value: any) => setFilters((current: any) => ({ ...current, [key]: value }))
  const values = (key: string) => Array.isArray(filters[key]) ? filters[key].map(String) : []
  const consequenceValues = Array.isArray(filters.vep_consequences) ? filters.vep_consequences.map(String) : []
  if (!inline && isCollapsed) {
    return (
      <CollapsedFiltersRail
        label={collapsedLabel || `${filterLabel} filters`}
        onExpand={() => setIsCollapsed(false)}
      />
    )
  }

  const controls = (
    <>
      {!sharedEditor && <DocumentEditorNotice editor={documentEditor} />}
      <fieldset disabled={!canEdit || busy} className={sectionHeading
        ? "min-w-0 space-y-2"
        : "min-w-0 space-y-3 p-2.5"}>
        {showConfigurationUpdate && context?.aspc_update?.available && (
          <section className="rounded-lg border border-primary/25 bg-primary/5 p-2.5">
            <p className="text-xs font-semibold text-foreground">A newer assay configuration is available.</p>
            <p className="mt-1 type-meta text-muted-foreground">
              {context.aspc_update.latest_aspc_id}{context.aspc_update.latest_version ? ` v${context.aspc_update.latest_version}` : ""}
            </p>
            <ConfigurationApplyButton sampleId={sampleId} pending={applyLatestAspc.isPending} apply={applyLatestAspc.mutateAsync} />
          </section>
        )}
        {(activeTab === "snvs" || activeTab === "germline-snvs") && (
          <>
            <Section title="Small Variant Thresholds">
              <FilterInput label="Min depth" value={filters.min_depth} onChange={(value) => setValue("min_depth", value)} />
              <FilterInput label="Min alt reads" value={filters.min_alt_reads} onChange={(value) => setValue("min_alt_reads", value)} />
              <FilterInput label="Min VAF" step="0.001" value={filters.min_freq} onChange={(value) => setValue("min_freq", value)} />
              <FilterInput label="Max VAF" step="0.001" value={filters.max_freq} onChange={(value) => setValue("max_freq", value)} />
              {intent === "somatic" && <FilterInput label="Max normal VAF" step="0.001" value={filters.max_control_freq} onChange={(value) => setValue("max_control_freq", value)} />}
              <FilterInput label="Max population freq" step="0.001" value={filters.max_popfreq} onChange={(value) => setValue("max_popfreq", value)} />
            </Section>
            <Section title="Consequences">
              <div className="filter-options max-h-56 space-y-1 overflow-y-auto pr-1">
                {consequences.map(([id, label]) => (
                  <label key={id} className="flex cursor-pointer items-center gap-2 rounded-md px-1.5 py-1 text-xs hover:bg-muted/70">
                    <input
                      type="checkbox"
                      checked={consequenceValues.includes(id.replace(/^vep_/, ""))}
                      onChange={(event) => {
                        const value = id.replace(/^vep_/, "")
                        setValue(
                          "vep_consequences",
                          event.target.checked
                            ? Array.from(new Set([...consequenceValues, value]))
                            : consequenceValues.filter((item: string) => item !== value),
                        )
                      }}
                    />
                    {label}
                  </label>
                ))}
              </div>
            </Section>
            <Section title="SNV Gene Lists">
              <CheckboxList options={listOptions.snv} values={values("snvlists")} onChange={(next) => setValue("snvlists", next)} />
            </Section>
            <Section title="Excluded filter flags">
              <p className="type-meta text-muted-foreground">
                Remove SNVs carrying any selected flag, including query-rule admissions.
                An empty selection excludes no flags. Hidden badges remain selectable.
              </p>
              <CheckboxList
                options={Array.from(new Set([...(context?.snv_flag_options || []), ...values("exclude_flags")]))}
                values={values("exclude_flags")}
                onChange={(next) => setValue("exclude_flags", next)}
                empty="No configured flags."
              />
            </Section>
          </>
        )}

        {activeTab === "cnvs" && (
          <>
            <Section title="CNV Thresholds">
              <FilterInput label="Min size" value={filters.min_cnv_size} onChange={(value) => setValue("min_cnv_size", value)} />
              <FilterInput label="Max size" value={filters.max_cnv_size} onChange={(value) => setValue("max_cnv_size", value)} />
              <FilterInput label="Gain cutoff" step="0.01" value={filters.cnv_gain_cutoff} onChange={(value) => setValue("cnv_gain_cutoff", value)} />
              <FilterInput label="Loss cutoff" step="0.01" value={filters.cnv_loss_cutoff} onChange={(value) => setValue("cnv_loss_cutoff", value)} />
            </Section>
            <Section title="CNV Gene Lists">
              <CheckboxList options={listOptions.cnv} values={values("cnvlists")} onChange={(next) => setValue("cnvlists", next)} />
            </Section>
            <Section title="CNV Effects">
              <CheckboxList options={cnvEffects.map(([id, label]) => ({ id, label }))} values={values("cnveffects")} onChange={(next) => setValue("cnveffects", next)} />
            </Section>
          </>
        )}

        {activeTab === "coverage" && (
          <Section title="Coverage Thresholds">
            <FilterInput
              label="Warning coverage"
              value={filters.warn_cov}
              onChange={(value) => setValue("warn_cov", value)}
            />
            <FilterInput
              label="Error coverage"
              value={filters.error_cov}
              onChange={(value) => setValue("error_cov", value)}
            />
            <p className="type-meta leading-4 text-muted-foreground">
              Regions below the warning threshold appear in the Coverage review. The error threshold identifies the most severe low-coverage regions.
            </p>
          </Section>
        )}

        {activeTab === "fusions" && (
          <>
            <Section title="Fusion Evidence">
              <FilterInput label="Min spanning pairs" value={filters.min_spanning_pairs} onChange={(value) => setValue("min_spanning_pairs", value)} />
              <FilterInput label="Min spanning reads" value={filters.min_spanning_reads} onChange={(value) => setValue("min_spanning_reads", value)} />
            </Section>
            <Section title="Fusion Lists">
              <CheckboxList options={listOptions.fusion} values={values("fusionlists")} onChange={(next) => setValue("fusionlists", next)} />
            </Section>
            <Section title="Callers">
              <CheckboxList
                options={(context?.fusion_caller_options || []).map((caller: string) => ({ id: caller, label: caller }))}
                values={values("fusion_callers")}
                onChange={(next) => setValue("fusion_callers", next)}
              />
            </Section>
            <Section title="Fusion Effects">
              <CheckboxList options={fusionEffects.map(([id, label]) => ({ id, label }))} values={values("fusion_effects")} onChange={(next) => setValue("fusion_effects", next)} />
            </Section>
            <Section title="Fusion Descriptions">
              <FusionDescriptionList
                metadata={context?.fusion_annotation_metadata || {}}
                values={values("fusion_descriptions")}
                onChange={(next) => setValue("fusion_descriptions", next)}
              />
            </Section>
          </>
        )}

        {activeTab === "translocations" && (
          <Section title="Fusion/Translocation Gene Lists">
            <CheckboxList
              options={listOptions.fusion}
              values={values("fusionlists")}
              onChange={(next) => setValue("fusionlists", next)}
            />
          </Section>
        )}
      </fieldset>
    </>
  )

  const Panel = sectionHeading ? "section" : "aside"
  return (
    <Panel ref={inline ? undefined : fitFindingFilters} aria-label={onClose ? undefined : sectionHeading} className={sectionHeading
      ? "space-y-2"
      : `flex ${inline ? "w-full" : "finding-filter-drawer sticky top-1 w-64 shrink-0"} flex-col overflow-hidden rounded-lg border border-primary/10 bg-card/95 shadow-sm`}>
      <div className={sectionHeading ? undefined : "flex shrink-0 items-center justify-between border-b border-primary/10 bg-gradient-to-r from-dna/10 via-card/80 to-rna/10 px-3 py-2"}>
        <div>
          {!onClose && !sectionHeading && <h3 className="text-sm font-semibold">Filters</h3>}
          {!sectionHeading && <p className="type-label font-semibold uppercase tracking-wider text-muted-foreground">{filterLabel}</p>}
          {context?.aspc_update?.current_aspc_id && (
            <p className="mt-0.5 type-label text-muted-foreground">
              Configuration: <span className="font-semibold text-foreground">{context.aspc_update.current_aspc_id}</span>
              {context.aspc_update.current_version ? ` v${context.aspc_update.current_version}` : ""}
            </p>
          )}
        </div>
        {!inline && (
          <button onClick={() => setIsCollapsed(true)} className="filter-collapse-button" title="Collapse filters" aria-label="Collapse filters">
            <icon.chevronRight className="size-5" />
          </button>
        )}
      </div>

      {inline ? controls : (
        <div role="region" aria-label="Filter controls" tabIndex={0}
          className="modern-filter-controls min-h-0 overflow-y-auto overscroll-contain">
          {controls}
        </div>
      )}
      <div className={sectionHeading ? "flex items-center gap-2" : "flex shrink-0 items-center gap-2 border-t border-border bg-card p-2"}>
        {(!sharedEditor || onClose) && <ResetSampleFilters sampleId={sampleId} sampleName={sampleName} editor={documentEditor}
          disabled={!canEdit || busy} onClose={onClose} />}
        <button type="button"
          onClick={() => updateFilters.mutate(filters)}
          disabled={!canEdit || busy}
          className="inline-flex flex-1 items-center justify-center gap-2 rounded-lg bg-primary px-3 py-1.5 text-xs font-semibold text-primary-foreground shadow-sm hover:bg-primary/90 disabled:opacity-50"
        >
          {updateFilters.isPending ? <LoadingIndicator className="h-4 w-4" /> : <icon.save className="h-4 w-4" />}
          {sectionHeading && !onClose ? `Apply ${sectionHeading} filters` : "Apply"}
        </button>
        {onClose && <button type="button" disabled={updateFilters.isPending}
          className="rounded border border-border px-2 text-xs" onClick={onClose}>Cancel</button>}
      </div>
    </Panel>
  )
}
