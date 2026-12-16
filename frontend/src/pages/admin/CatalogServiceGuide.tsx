// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Dialog } from "@base-ui/react/dialog"
import { useEffect, useMemo, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { MarkdownText } from "@/components/comments/MarkdownText"
import { icon } from "@/lib/assets"
import { offeringPrice } from "../catalog/offering-types"
import { CatalogAnalysisLists } from "./CatalogAnalysisLists"
import { Choices, PresentationFields } from "./CatalogFields"
import { CatalogOfferingFields } from "./CatalogOfferingFields"
import type { CatalogEditorTarget } from "./catalog-editor-navigation"
import type { Catalog, Category, Workspace } from "./catalog-types"
import { catalogPriceIssue, useCatalogDraftPreview } from "./useCatalogDraftPreview"

type Props = {
  catalog: Catalog
  workspace: Workspace
  disabled: boolean
  onAdd: (next: Catalog, target: CatalogEditorTarget) => void
}

const steps = ["Assay and diagnosis", "Analyses and gene lists", "Service details", "Public preview"]

export function CatalogServiceGuide(props: Props) {
  const [open, setOpen] = useState(false)
  return <Dialog.Root open={open} onOpenChange={setOpen}>
    <Dialog.Trigger render={<Button disabled={props.disabled} />}>
      <icon.plus /> Add service
    </Dialog.Trigger>
    <Dialog.Portal>
      <Dialog.Backdrop className="fixed inset-0 z-50 bg-background/80" />
      <Dialog.Popup className="fixed left-1/2 top-1/2 z-50 flex max-h-[92dvh] w-[min(48rem,95vw)] -translate-x-1/2 -translate-y-1/2 flex-col rounded-xl border border-border bg-card text-card-foreground shadow-lg">
        <ServiceSteps {...props} onAdd={(next, target) => { props.onAdd(next, target); setOpen(false) }} />
      </Dialog.Popup>
    </Dialog.Portal>
  </Dialog.Root>
}

function ServiceSteps({ catalog, workspace, onAdd, disabled }: Props) {
  const [step, setStep] = useState(0)
  const [key] = useState(() => crypto.randomUUID().replaceAll("-", "_"))
  const [entry, setEntry] = useState<Category>({ catalog_id: "entry_" + key, node_kind: "entry" })
  const [destination, setDestination] = useState<string>()
  const heading = useRef<HTMLHeadingElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const { sources, presets } = workspace
  const assay = sources.asps.find(item => item.asp_id === entry.asp_id)
  const configurations = sources.aspcs.filter(item => item.asp_id === assay?.asp_id)
  const linked = configurations.find(item => item.aspc_id === entry.aspc_id)
  const choices = linked?.service_choices
  const omics = assay?.category?.toLowerCase() || ""
  const sections = Object.entries(catalog.modalities).filter(([, item]) => !item.omics || item.omics === omics)
  const section = destination ?? sections.find(([, item]) => item.omics === omics)?.[0] ?? ""
  const target = { section: section || "section_" + key, entry: key }
  const analyses = entry.analysis || []
  const enabled = choices?.analyses?.filter(name => (presets.analysis_by_omics?.[omics] || presets.analysis).includes(name)) || []
  const unassigned = analyses.filter(name => !entry.no_gene_list?.includes(name)
    && !entry.gene_lists?.some(list => list.analysis?.includes(name)))
  const candidate = useMemo<Catalog>(() => ({
    header: catalog.header, description: catalog.description, layout: { order: [target.section] },
    modalities: { [target.section]: {
      ...(catalog.modalities[target.section] || { omics, label: omics.toUpperCase() }),
      categories: { [key]: entry },
    } },
  }), [catalog, target.section, omics, key, entry])
  const scopeIssue = !sources.asps.length ? "Activate an assay and its biological group before adding a service."
    : !assay ? "Choose an assay."
    : !["dna", "rna"].includes(omics) ? "Check the DNA or RNA category for this assay."
    : !configurations.length ? "Activate a production configuration for this assay."
    : !linked ? "Choose a diagnosis and production configuration."
    : !choices ? "Guided choices are unavailable. Refresh the workspace or use the catalog tree to edit the draft."
    : choices?.unavailable || (!enabled.length ? "Check the enabled analyses in the production configuration and assay." : "")
  const analysisIssue = !analyses.length ? "Choose at least one analysis."
    : analyses.some(name => !enabled.includes(name)) ? "Review the selected analyses for this configuration."
    : unassigned.length ? `Choose lists or No gene list for ${unassigned.join(", ")}.` : ""
  const detailsIssue = !entry.label?.trim() ? "Enter the public display name." : catalogPriceIssue(candidate)
  const issue = scopeIssue || (step >= 1 && analysisIssue) || (step >= 2 && detailsIssue)
  useEffect(() => {
    heading.current?.focus()
    if (body.current) body.current.scrollTop = 0
  }, [step])

  const changeScope = (aspId: string, configId?: string) => {
    const config = sources.aspcs.find(item => item.asp_id === aspId && item.aspc_id === configId)
    if (aspId !== entry.asp_id) setDestination(undefined)
    setEntry({ ...entry, asp_id: aspId, aspc_id: config?.aspc_id, diagnosis_id: config?.diagnosis_id || "base",
      analysis: [], gene_lists: [], no_gene_list: [] })
  }
  const add = () => {
    const parent = catalog.modalities[target.section]
    const modality = candidate.modalities[target.section]
    onAdd({ ...catalog,
      layout: parent ? catalog.layout : { ...catalog.layout, order: [...new Set([
        ...catalog.layout.order, ...Object.keys(catalog.modalities), target.section,
      ])] },
      modalities: { ...catalog.modalities, [target.section]: {
        ...modality, categories: { ...parent?.categories, [key]: entry },
      } },
    }, target)
  }

  return <>
    <div className="space-y-1 border-b border-border p-4">
      <Dialog.Title className="type-card-title">Add service</Dialog.Title>
      <Dialog.Description className="type-body-sm text-muted-foreground">
        Step {step + 1} of {steps.length} · Changes stay local until you save the draft.
      </Dialog.Description>
    </div>
    <div ref={body} className="min-h-0 space-y-4 overflow-auto p-4">
      <h3 ref={heading} tabIndex={-1} className="type-section-title">{steps[step]}</h3>
      {step === 0 && <>
        <label className="grid gap-1 type-label">Service assay
          <select className="form-control w-full rounded-lg p-2" value={entry.asp_id || ""}
            onChange={event => {
              const id = event.target.value
              const options = sources.aspcs.filter(item => item.asp_id === id && !item.service_choices?.unavailable)
              changeScope(id, options.length === 1 ? options[0].aspc_id : undefined)
            }}>
            <option value="">Select an assay</option>
            {sources.asps.map(item => <option key={item.asp_id} value={item.asp_id}>{item.label} · {item.asp_id}</option>)}
          </select>
        </label>
        {assay && <>
          <p className="type-body-sm">{omics.toUpperCase()} / {assay.family} / {assay.group_label || assay.group}</p>
          <label className="grid gap-1 type-label">Diagnosis and production configuration
            <select className="form-control w-full rounded-lg p-2" value={entry.aspc_id || ""}
              disabled={!configurations.length} onChange={event => changeScope(assay.asp_id, event.target.value)}>
              <option value="">Select a diagnosis</option>
              {configurations.map(item => <option key={item.aspc_id} value={item.aspc_id}>
                {item.diagnosis_label || (item.diagnosis_id && item.diagnosis_id !== "base" ? item.diagnosis_id : "General testing")} · {item.aspc_id}
              </option>)}
            </select>
          </label>
          <label className="grid gap-1 type-label">Catalog section
            <select className="form-control w-full rounded-lg p-2" value={section}
              onChange={event => setDestination(event.target.value)}>
              <option value="">Create a new {omics.toUpperCase()} section</option>
              {sections.map(([id, item]) => <option key={id} value={id}>{item.label || id}</option>)}
            </select>
          </label>
          <p className="type-body-sm text-muted-foreground">The linked resources determine the public hierarchy. Changing the assay or diagnosis clears analysis and gene list selections.</p>
        </>}
      </>}
      {step === 1 && <>
        <Choices label="Enabled analyses" presets={enabled} value={analyses} onChange={analysis => {
          setEntry({ ...entry, analysis, no_gene_list: entry.no_gene_list?.filter(name => analysis.includes(name)),
            gene_lists: entry.gene_lists?.flatMap(list => {
              const keep = list.analysis?.filter(name => analysis.includes(name))
              return keep?.length ? [{ ...list, analysis: keep }] : []
            }) })
        }} />
        {analyses.length > 0 && <CatalogAnalysisLists entry={entry} sources={sources}
          configuredLists={choices?.public_lists || {}} onChange={setEntry} />}
        <p className="type-body-sm text-muted-foreground">Only public lists selected in the production filters are available. Check the assay configuration if an expected list is missing.</p>
      </>}
      {step === 2 && <>
        <PresentationFields value={entry} presets={presets} showAnalysis={false} onChange={setEntry} />
        <CatalogOfferingFields value={entry} onChange={setEntry} />
      </>}
      {step === 3 && !issue && <ServiceReview document={candidate} disabled={disabled} add={add} />}
    </div>
    <div className="flex flex-wrap items-center gap-2 border-t border-border p-4">
      {issue && <output className="w-full type-body-sm text-muted-foreground">{issue}</output>}
      <Dialog.Close render={<Button variant="ghost" />}>Cancel</Dialog.Close>
      <div className="ml-auto flex flex-wrap gap-2">
        {step > 0 && <Button variant="outline" onClick={() => setStep(step - 1)}>Back</Button>}
        {step < 3 && <Button disabled={disabled || Boolean(issue)} onClick={() => setStep(step + 1)}>
          {step === 2 ? "Preview service" : "Continue"}
        </Button>}
      </div>
    </div>
  </>
}

function ServiceReview({ document, disabled, add }: { document: Catalog; disabled: boolean; add: () => void }) {
  const preview = useCatalogDraftPreview(document)
  const service = preview.data?.offerings?.[0]
  if (preview.pending) return <output>Checking service eligibility…</output>
  if (preview.issue || !service) return <div className="space-y-2">
    <p role="alert">{preview.issue || "No service was returned. Check your configuration and analysis selections."}</p>
    {preview.canRetry && <Button variant="outline" onClick={preview.retry}>Retry preview</Button>}
  </div>
  return <div className="space-y-3 break-words type-body-sm">
    <h4 className="type-card-title">{service.title}</h4>
    <p>{service.assay_label} · {service.diagnosis_label} · {service.analysis.join(", ")}</p>
    <MarkdownText text={service.description} />
    <p>{[service.input_material.join(", "), service.turnaround, offeringPrice(service)].filter(Boolean).join(" · ")}</p>
    {service.gene_scopes.map(scope => <p key={scope.analysis + scope.list_id}>
      {scope.analysis} · {scope.label} · {scope.genes.length} {scope.genes.length === 1 ? "gene" : "genes"} in scope · {scope.excluded_gene_count} outside coverage
    </p>)}
    <p>Check the full catalog after adding this service, then save the draft and choose an independent reviewer.</p>
    <Button disabled={disabled} onClick={add}>Add to draft</Button>
  </div>
}
