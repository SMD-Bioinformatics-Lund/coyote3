// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { LoadingIndicator } from "@/components/ui/loading-indicator"
import { useState, type ReactNode } from "react"
import { createPortal } from "react-dom"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { icon } from "@/lib/assets"
import { Button } from "@/components/ui/button"
import { SearchInput } from "@/components/ui/search-input"
import { Surface } from "@/components/ui/surface"
import { api } from "@/lib/api"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { notifyActionError, notifySuccess } from "@/lib/notifications"
import { isGermlineOnly, sampleFilterSection, type FilterSection } from "@/lib/sample-shape"
import { StatusPill } from "./OverviewStatusPill"
import { invalidateSampleQueries } from "./sample-queries"

function geneInputCount(value: string) {
  return new Set(value.split(/[,\s]+/).filter(Boolean)).size
}

export function SettingsCard({ title, children, className = "" }: { title: string; children: ReactNode; className?: string }) {
  return (
    <Surface as="section" className={`p-3 ${className}`}>
      <h2 className="type-card-title mb-2.5 text-foreground">{title}</h2>
      {children}
    </Surface>
  )
}

function targetOptions(sample: any, germlineOnly: boolean): { value: FilterSection; label: string }[] {
  const omics = String(sample?.asp_category || "").toLowerCase()
  if (germlineOnly) {
    return [{ value: "snv", label: "SNV gene lists" }]
  }
  return omics === "rna"
    ? [{ value: "fusion", label: "Fusion lists" }]
    : [
        { value: "snv", label: "SNV gene lists" },
        { value: "cnv", label: "CNV gene lists" },
        { value: "translocation", label: "DNA fusion / translocation lists" },
      ]
}

function filterKeyForTarget(target: string) {
  if (target === "cnv") return "cnvlists"
  if (target === "fusion" || target === "translocation") return "fusionlists"
  return "snvlists"
}

export function SampleGeneSettings({ sampleId, sample, context }: { sampleId: string; sample: any; context?: any }) {
  const queryClient = useQueryClient()
  const access = useCurrentUserAccess()
  const configured = Boolean(context && !context.overview_warning)
  const mayEdit = configured && hasPermission(access.data, "sample:edit:own")
  const sampleName = String(sample?.name || sample?.case_id || sampleId)
  const germlineOnly = isGermlineOnly(sample)
  const options = targetOptions(sample, germlineOnly)
  const [requestedTarget, setTarget] = useState<FilterSection>("snv")
  const target = options.find(option => option.value === requestedTarget)?.value ?? options[0].value
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [adhocLabel, setAdhocLabel] = useState("adhoc")
  const [adhocGenes, setAdhocGenes] = useState("")
  const [listPickerOpen, setListPickerOpen] = useState(false)
  const [listSearch, setListSearch] = useState("")
  const intent = germlineOnly ? "germline" : "somatic"

  const [editingAdhoc, setEditingAdhoc] = useState(false)
  const [showGenes, setShowGenes] = useState(false)
  const [geneSearch, setGeneSearch] = useState("")
  const profile = sampleFilterSection(sample, target, intent)
  const savedIds: string[] = profile?.[filterKeyForTarget(target)] || []
  const savedAdhoc: string[] = profile?.adhoc_genes?.genes || []
  const invalidateSampleSettings = () => {
    invalidateSampleQueries(queryClient, sampleId)
  }

  const saveLists = useMutation({
    mutationFn: () => api.put(`/samples/${sampleId}/genelists/selection?target=${target}`, { isgl_ids: selectedIds, list_type: target }),
    onSuccess: () => {
      invalidateSampleSettings()
      notifySuccess(
        "Gene lists applied",
        `${selectedIds.length} ${target.toUpperCase()} list(s) applied to ${sampleName}.`,
        "Sample overview",
        { type: "sample", id: sampleId, name: sampleName, sampleName }
      )
    },
    onError: (error) => {
      notifyActionError("Unable to apply gene lists", error, "Sample overview", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
  })
  const saveAdhoc = useMutation({
    mutationFn: () => api.put(`/samples/${sampleId}/adhoc-genes?target=${target}`, { label: adhocLabel, genes: adhocGenes, list_type: target }),
    onSuccess: (result) => {
      setEditingAdhoc(false)
      invalidateSampleSettings()
      notifySuccess(
        "Ad-hoc genes saved",
        `${result?.data?.gene_count ?? geneInputCount(adhocGenes)} ${target.toUpperCase()} gene(s) saved for ${sampleName}.`,
        "Sample overview",
        { type: "sample", id: sampleId, name: sampleName, sampleName }
      )
    },
    onError: (error) => {
      notifyActionError("Unable to save ad-hoc genes", error, "Sample overview", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
  })
  const clearAdhoc = useMutation({
    mutationFn: () => api.delete(`/samples/${sampleId}/adhoc-genes?target=${target}`),
    onSuccess: () => {
      invalidateSampleSettings()
      setEditingAdhoc(false)
      notifySuccess(
        "Ad-hoc genes cleared",
        `${target.toUpperCase()} ad-hoc genes were cleared for ${sampleName}.`,
        "Sample overview",
        { type: "sample", id: sampleId, name: sampleName, sampleName }
      )
    },
    onError: (error) => {
      notifyActionError("Unable to clear ad-hoc genes", error, "Sample overview", {
        type: "sample",
        id: sampleId,
        name: sampleName,
        sampleName,
      })
    },
  })

  const available = target === "snv" ? context?.snv_genelist_options
    : target === "cnv" ? context?.cnvlist_options : context?.fusionlist_options
  const items = available || []
  const panel = context?.selected_gene_panels?.[target]
  const effective: string[] = panel?.effective_genes || []
  const assayCoveredCount = context?.asp?.covered_genes?.length
  const outsideCoverage = Array.from(new Set<string>((panel?.lists || []).flatMap((list: { uncovered?: string[] }) => list.uncovered || [])))
  const isPending = saveLists.isPending || saveAdhoc.isPending || clearAdhoc.isPending
  const selectedSet = new Set(selectedIds)
  const listedGenes = showGenes ? effective.filter(gene => gene.toLowerCase().includes(geneSearch.trim().toLowerCase())) : []
  const filteredItems = items.filter((item: any) => {
    const needle = listSearch.trim().toLowerCase()
    if (!needle) return true
    return [item.name, item.isgl_id, item.description, item.diagnosis]
      .filter(Boolean)
      .some((value) => String(value).toLowerCase().includes(needle))
  })
  const toggleList = (id: string, checked: boolean) => {
    setSelectedIds((current) => {
      const currentSet = new Set(current)
      if (checked) currentSet.add(id)
      else currentSet.delete(id)
      return Array.from(currentSet)
    })
  }
  const applySelectedLists = () => saveLists.mutate(undefined, { onSuccess: () => setListPickerOpen(false) })

  return (
    <SettingsCard title="Sample Gene Settings" className="sample-meta-card">
      <div className="space-y-2">
        <div role="group" aria-label="Gene list analysis" className="flex w-fit max-w-full flex-wrap gap-0.5 rounded-lg border border-border bg-muted p-0.5">
          {options.map((option) => (
            <Button
              key={option.value}
              type="button"
              variant="ghost"
              size="xs"
              aria-pressed={target === option.value}
              disabled={isPending}
              onClick={() => { setTarget(option.value); setEditingAdhoc(false); setShowGenes(false); setGeneSearch("") }}
              className="h-auto min-h-7 max-w-full rounded-md py-1 text-start whitespace-normal text-muted-foreground aria-pressed:border-genelist aria-pressed:bg-genelist/25 aria-pressed:text-foreground focus-visible:border-genelist focus-visible:ring-genelist/50"
            >
              <icon.layers className="size-3" aria-hidden="true" />
              {option.label}
            </Button>
          ))}
        </div>

        <dl className="sample-meta-fields overview-genes">
          <div>
            <dt>Selected lists</dt>
            <dd>
              <span>{Array.isArray(available) && configured ? `${savedIds.length} of ${items.length} selected` : `${savedIds.length} selected`}</span>
              {savedIds.map(id => {
                const item = configured && items.find((option: any) => option.isgl_id === id)
                return <StatusPill key={id} tone="green">{item?.name || id}{item?.version ? ` v${item.version}` : ""}
                  {item?.gene_count != null && ` · ${item.gene_count} genes`}</StatusPill>
              })}
              {mayEdit && <Button size="xs" variant="outline" className="ml-auto" disabled={!Array.isArray(available)}
                onClick={() => { setSelectedIds([...savedIds]); setListSearch(""); setListPickerOpen(true) }}>Choose lists</Button>}
            </dd>
          </div>
          <div>
            <dt>Ad-hoc genes</dt>
            <dd>
              {profile?.adhoc_genes?.label && <strong>{profile.adhoc_genes.label}</strong>}
              <span>{savedAdhoc.length} genes</span>
              {savedAdhoc.map(gene => <StatusPill key={gene}>{gene}</StatusPill>)}
              {mayEdit && !editingAdhoc && <Button size="icon-xs" variant="ghost" className="ml-auto" aria-label="Edit ad-hoc genes"
                onClick={() => {
                  setAdhocLabel(profile?.adhoc_genes?.label || "adhoc")
                  setAdhocGenes(savedAdhoc.join("\n"))
                  setEditingAdhoc(true)
                }}><icon.pencilLine /></Button>}
              {mayEdit && editingAdhoc && <div className="w-full space-y-1">
                <input aria-label="Ad-hoc list name" className="w-full rounded border border-input bg-background px-2 py-1"
                  value={adhocLabel} onChange={event => setAdhocLabel(event.target.value)} />
                <textarea aria-label="Ad-hoc genes" placeholder="One gene per line, or separated by spaces/commas"
                  className="w-full rounded border border-input bg-background px-2 py-1" rows={3}
                  value={adhocGenes} onChange={event => setAdhocGenes(event.target.value)} />
                <div className="flex flex-wrap gap-1">
                  <Button size="xs" disabled={isPending} onClick={() => saveAdhoc.mutate()}>Save</Button>
                  <Button size="xs" variant="outline" disabled={isPending || !savedAdhoc.length} onClick={() => clearAdhoc.mutate()}>Clear saved genes</Button>
                  <Button size="xs" variant="ghost" disabled={isPending} onClick={() => setEditingAdhoc(false)}>Cancel</Button>
                </div>
              </div>}
            </dd>
          </div>
          <div>
            <dt>Effective genes</dt>
            <dd>
              {configured && Array.isArray(panel?.effective_genes) ? <>
                <strong>{effective.length} effective genes</strong>
                {assayCoveredCount != null && <span>· {assayCoveredCount} genes covered by assay</span>}
                {outsideCoverage.length > 0 && <StatusPill tone="yellow">{outsideCoverage.length} outside assay coverage</StatusPill>}
                {(effective.length > 0 || outsideCoverage.length > 0) && <Button variant="outline" size="xs" className="ml-auto" aria-expanded={showGenes}
                  onClick={() => { setShowGenes(!showGenes); setGeneSearch("") }}>{showGenes ? "Hide genes" : "View genes"}</Button>}
              </> : "Unavailable"}
            </dd>
          </div>
        </dl>
        {showGenes && configured && Array.isArray(panel?.effective_genes) && <section aria-label="Effective gene list" className="paper-inset space-y-2 rounded-lg p-2">
          <div className="flex flex-wrap items-center gap-2">
            <SearchInput aria-label="Search effective genes" placeholder="Search genes" value={geneSearch}
              onChange={event => setGeneSearch(event.target.value)} />
            <span className="type-meta">{listedGenes.length} of {effective.length} genes</span>
          </div>
          <div className="flex flex-wrap gap-1">{listedGenes.map(gene => <StatusPill key={gene} tone="green">{gene}</StatusPill>)}
            {!listedGenes.length && <span>No matching genes.</span>}
          </div>
          {outsideCoverage.length > 0 && <div>
            <h4 className="type-label mb-1">Selected genes outside assay coverage</h4>
            <div className="flex flex-wrap gap-1">
              {outsideCoverage.filter(gene => gene.toLowerCase().includes(geneSearch.trim().toLowerCase()))
                .map(gene => <StatusPill key={gene} tone="yellow">{gene}</StatusPill>)}
            </div>
          </div>}
        </section>}

          {mayEdit && listPickerOpen && createPortal(
            <div className="fixed inset-0 z-[9999] flex items-center justify-center bg-foreground/35 p-4">
              <div role="dialog" aria-modal="true" aria-label="Choose gene lists" className="flex max-h-[calc(100vh-2rem)] w-full max-w-xl flex-col overflow-hidden rounded-2xl border border-border bg-card shadow-lg">
                <div className="flex items-start justify-between gap-3 border-b border-border px-4 py-3">
                  <div>
                    <h3 className="text-sm font-semibold uppercase tracking-wide text-foreground">Choose {target.toUpperCase()} gene lists</h3>
                    <p className="mt-0.5 text-xs text-muted-foreground">{selectedIds.length} selected from {items.length} available lists</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => setListPickerOpen(false)}
                    className="rounded-lg p-1.5 text-muted-foreground hover:bg-muted hover:text-foreground"
                    aria-label="Close list picker"
                  >
                    <icon.x className="h-4 w-4" />
                  </button>
                </div>

                <div className="min-h-0 flex-1 space-y-3 overflow-hidden p-4">
                  <div className="flex flex-wrap items-center gap-2">
                      <SearchInput className="flex-1"
                        value={listSearch}
                        onChange={(event) => setListSearch(event.target.value)}
                        placeholder="Search lists..."
                      />
                    <button
                      type="button"
                      onClick={() => setSelectedIds(items.map((item: any) => String(item.isgl_id)))}
                      className="rounded-lg border border-border px-3 py-2 text-xs font-bold hover:bg-muted"
                    >
                      Select all
                    </button>
                    <button
                      type="button"
                      onClick={() => setSelectedIds([])}
                      className="rounded-lg border border-border px-3 py-2 text-xs font-bold hover:bg-muted"
                    >
                      Clear
                    </button>
                  </div>

                  <div className="max-h-[min(22rem,calc(100vh-18rem))] overflow-auto rounded-xl border border-border bg-background">
                    {filteredItems.length ? filteredItems.map((item: any) => {
                      const id = String(item.isgl_id)
                      const checked = selectedSet.has(id)
                      return (
                        <label
                          key={id}
                          className={`flex cursor-pointer items-start gap-3 border-b border-border px-3 py-2.5 last:border-b-0 hover:bg-muted/60 ${checked ? "bg-genelist/10" : ""}`}
                        >
                          <input
                            type="checkbox"
                            checked={checked}
                            onChange={(event) => toggleList(id, event.target.checked)}
                            className="mt-0.5 h-4 w-4"
                          />
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-sm font-semibold text-foreground">{item.name || id}</span>
                            <span className="mt-0.5 block text-xs text-muted-foreground">
                              {item.gene_count ?? 0} genes{item.version ? `, v${item.version}` : ""}{item.diagnosis ? `, ${item.diagnosis}` : ""}
                            </span>
                          </span>
                        </label>
                      )
                    }) : (
                      <div className="px-3 py-8 text-center text-sm text-muted-foreground">No lists match this search.</div>
                    )}
                  </div>
                </div>

                <div className="flex items-center justify-between gap-3 border-t border-border bg-muted/40 px-4 py-3">
                  <button
                    type="button"
                    onClick={() => setListPickerOpen(false)}
                    className="rounded-lg border border-border bg-background px-3 py-2 text-xs font-bold hover:bg-muted"
                  >
                    Cancel
                  </button>
                  <button
                    type="button"
                    onClick={applySelectedLists}
                    disabled={isPending}
                    className="inline-flex items-center gap-2 rounded-lg bg-primary px-4 py-2 text-xs font-bold text-primary-foreground shadow-sm disabled:opacity-50"
                  >
                    {saveLists.isPending ? <LoadingIndicator className="h-3.5 w-3.5" /> : <icon.save className="h-3.5 w-3.5" />}
                    Apply lists
                  </button>
                </div>
              </div>
            </div>,
            document.body,
          )}
      </div>
    </SettingsCard>
  )
}
