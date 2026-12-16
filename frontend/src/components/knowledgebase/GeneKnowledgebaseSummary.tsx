// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import { icon } from "@/lib/assets"
import { TableBadge } from "@/components/ui/table-badge"
import { DatabaseBrand } from "@/components/knowledgebase/DatabaseBrand"
import { AnalysisIntentBadges } from "@/lib/variant-ui"
import { CosmicCensusTierBadge } from "@/components/knowledgebase/CosmicCensusTierBadge"

type CosmicGeneCensusRecord = {
  cosmic_gene_id?: string
  role_in_cancer?: string
  tier?: string | number
  somatic?: string | boolean | null
  germline?: string | boolean | null
  tumour_types_somatic?: string | string[] | null
  tumour_types_germline?: string | string[] | null
  mutation_types?: string | string[] | null
}

type CosmicGeneEvidence = {
  availability?: Record<string, boolean>
  gene_census?: CosmicGeneCensusRecord[]
  hallmarks?: Array<Record<string, unknown>>
}

export type GeneKnowledgebasePayload = {
  gene?: Record<string, unknown> | null
  available_sources?: string[]
  sources?: Record<string, unknown>
}

const sourceLabels: Record<string, string> = {
  brca_exchange: "BRCA Exchange",
  civic_gene: "CIViC",
  clinpgx_public: "ClinPGx",
  cosmic: "COSMIC",
  iarc_tp53: "IARC TP53",
  oncokb_actionable_local: "OncoKB Actionable",
  oncokb_local: "OncoKB",
  oncokb_public: "OncoKB Public",
}

const sourceFactFields: Record<string, Array<[string, string]>> = {
  civic_gene: [["Entrez", "entrez_id"], ["Reviewed", "last_review_date"]],
  clinpgx_public: [["ClinPGx", "pharmgkb_accession_id"], ["VIP", "is_vip"], ["Variant annotations", "has_variant_annotation"], ["CPIC dosing", "has_cpic_dosing_guideline"]],
  oncokb_actionable_local: [["Level", "Level"], ["Cancer type", "Cancer Type"], ["Alteration", "Alteration"]],
  oncokb_local: [["Entrez", "entrezGeneId"], ["Type", "type"]],
  oncokb_public: [["Type", "gene_type"], ["OncoKB annotated", "oncokb_annotated"], ["Data version", "data_version"], ["Occurrences", "occurrence_count"]],
}

function sourceFacts(source: string, value: unknown) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return []
  const record = value as Record<string, unknown>
  return (sourceFactFields[source] || [])
    .map(([label, key]) => ({ label, value: record[key] }))
    .filter(({ value }) => value !== undefined && value !== null && value !== "")
}

function displayFact(value: unknown) {
  if (typeof value === "boolean") return value ? "Yes" : "No"
  if (Array.isArray(value)) return value.map(String).join(", ")
  return String(value)
}

export function GeneKnowledgebaseSummary({ payload }: { payload?: GeneKnowledgebasePayload }) {
  const sources = payload?.sources || {}
  const cosmic = (
    sources.cosmic && typeof sources.cosmic === "object" ? sources.cosmic : {}
  ) as CosmicGeneEvidence
  const census = Array.isArray(cosmic.gene_census) ? cosmic.gene_census : []
  const hallmarks = Array.isArray(cosmic.hallmarks) ? cosmic.hallmarks : []
  const availableSources = (payload?.available_sources || []).filter((source: string) => {
    const sourceValue = sources[source]
    if (source === "brca_exchange" || source === "iarc_tp53") {
      return Boolean(
        sourceValue
        && typeof sourceValue === "object"
        && "applies_to_gene" in sourceValue
        && sourceValue.applies_to_gene,
      )
    }
    if (source === "cosmic") return Object.values(cosmic.availability || {}).some(Boolean)
    return true
  })

  if (!availableSources.length && !census.length && !hallmarks.length) return null

  const hallmarkLabels = Array.from(new Set(hallmarks.flatMap((record) => {
    const value = record.hallmark || record.impact
    return Array.isArray(value) ? value.map(String) : value ? [String(value)] : []
  })))
  const mutationTypes = Array.from(new Set(census.flatMap((record) => {
    const value = record.mutation_types
    if (Array.isArray(value)) return value.map(String)
    return value ? String(value).split(",").map((item) => item.trim()).filter(Boolean) : []
  })))

  return (
    <Surface as="section" variant="panel" className="p-4" aria-labelledby="gene-knowledgebase-heading">
      <div className="surface-panel-heading flex items-center gap-2">
        <icon.database className="size-4 text-primary" />
        <div>
          <h2 id="gene-knowledgebase-heading" className="type-card-title">Knowledgebase context</h2>
          <p className="type-caption text-muted-foreground">
            Gene-level reference evidence. Finding-specific evidence remains on each finding page.
          </p>
        </div>
      </div>
      <div className="mb-2 flex flex-wrap items-center gap-2 type-body-sm">
        <span className="font-semibold">{availableSources.length} {availableSources.length === 1 ? "source" : "sources"}</span>
        {!!(census.length || hallmarks.length) && (
          <span className="text-muted-foreground">{census.length} census and {hallmarks.length} hallmark records</span>
        )}
      </div>
      <div className="grid gap-2 grid-cols-[repeat(auto-fit,minmax(min(100%,14rem),1fr))]">
        {availableSources.map((source) => {
          const facts = sourceFacts(source, sources[source])
          return (
            <div key={source} className="content-item min-w-0 p-2.5">
              <div className="flex items-center gap-2">
                <DatabaseBrand source={source} label={sourceLabels[source] || source}
                  className="type-body-sm text-foreground" />
              </div>
              {facts.length ? (
                <dl className="mt-2 flex flex-wrap gap-1">
                  {facts.map((fact) => (
                    <div key={fact.label} className="rounded-md bg-muted px-1.5 py-1 type-label text-muted-foreground">
                      <dt className="inline">{fact.label}: </dt>
                      <dd className="inline text-foreground">{displayFact(fact.value)}</dd>
                    </div>
                  ))}
                </dl>
              ) : (
                <p className="mt-1 type-body-sm text-muted-foreground">
                  {source === "iarc_tp53" ? "Available for individual variants by coding HGVS description."
                    : source === "brca_exchange" ? "Available for individual variants by genomic coordinates."
                    : "No gene-level summary is available."}
                </p>
              )}
            </div>
          )
        })}
      </div>
      {(census.length > 0 || hallmarks.length > 0) && (
        <div className="mt-3 columns-1 gap-3 lg:columns-2">
          <div className="mb-3 inline-block w-full break-inside-avoid content-item p-3 align-top">
            <div className="mb-3 flex items-center gap-2">
              <icon.dna className="size-4 text-primary" />
              <p className="type-section-title">Cancer Gene Census</p>
            </div>
            <div className="space-y-2">
              {census.map((record, index) => (
                <Surface variant="inset" key={record.cosmic_gene_id || index} className="p-2.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    {record.role_in_cancer ? <span className="type-body-sm text-foreground">{record.role_in_cancer}</span> : null}
                    {record.tier ? <CosmicCensusTierBadge tier={record.tier} /> : null}
                    <AnalysisIntentBadges somatic={record.somatic} germline={record.germline} showEmpty={false} />
                  </div>
                </Surface>
              ))}
              {mutationTypes.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {mutationTypes.map((mutationType) => (
                    <TableBadge key={mutationType} className="badge-gene-annotation">{mutationType}</TableBadge>
                  ))}
                </div>
              )}
              {!census.length && <p className="type-body-sm text-muted-foreground">No Cancer Gene Census record.</p>}
            </div>
          </div>
          <div className="mb-3 inline-block w-full break-inside-avoid content-item p-3 align-top">
            <div className="mb-3 flex items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <icon.sparkles className="size-4 text-primary" />
                <p className="type-section-title">Cancer hallmarks</p>
              </div>
              <span className="flex size-9 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
                {hallmarks.length}
              </span>
            </div>
            <div className="flex flex-wrap gap-1.5">
              {hallmarkLabels.map((label) => (
                <TableBadge key={label} className="badge-gene-annotation">{label}</TableBadge>
              ))}
              {!hallmarkLabels.length && <span className="type-body-sm text-muted-foreground">No hallmark records.</span>}
            </div>
          </div>
          <div className="mb-3 inline-block w-full break-inside-avoid content-item p-3 align-top">
            <div className="flex items-center gap-2">
              <icon.activity className="size-4 text-primary" />
              <div>
                <p className="type-section-title">Interpretation scope</p>
                <p className="type-caption text-muted-foreground">
                  Gene-level context; variant actionability remains finding-specific.
                </p>
              </div>
            </div>
          </div>
        </div>
      )}
    </Surface>
  )
}
