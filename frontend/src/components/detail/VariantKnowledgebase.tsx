// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Surface } from "@/components/ui/surface"
import { Notice } from "@/components/ui/notice"

/* eslint-disable react/only-export-components -- this module intentionally colocates knowledgebase renderers with their pure presentation helpers. */

import { createContext, type ReactNode, useContext, useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api"
import { knowledgebaseSourceDetails, type KnowledgebaseStatusPayload, type KnowledgebaseRelease } from "@/lib/knowledgebase-status"
import { icon } from "@/lib/assets"
import {
  DetailDataTable,
  EvidenceBadge,
} from "@/components/detail/DetailEvidenceCards"
import { ExpandableText } from "@/components/detail/ExpandableText"
import { SearchInput } from "@/components/ui/search-input"
import { AnalysisIntentBadges, CopyNumberBadge } from "@/lib/variant-ui"
import { CosmicCensusTierBadge } from "@/components/knowledgebase/CosmicCensusTierBadge"
import { isPresent } from "@/lib/detail-formatters"
import {
  cbioportalOncoprintUrl,
  clinvarSearchUrl,
  cosmicSearchUrl,
  dbsnpUrl,
  igvAlignmentLinks,
  litvarSearchUrl,
  oncokbGeneUrl,
  pubmedArticleUrl,
} from "@/lib/external-links"
import { DatabaseBrand } from "@/components/knowledgebase/DatabaseBrand"

export type KnowledgebaseSource =
  | "brca-exchange"
  | "civic"
  | "clinpgx"
  | "cosmic"
  | "hpa"
  | "iarc-tp53"
  | "oncokb"


const KnowledgebaseSearchContext = createContext("")

function matchesKnowledgebaseSearch(value: unknown, search: string) {
  const query = search.trim().toLocaleLowerCase()
  return !query || JSON.stringify(value ?? "").toLocaleLowerCase().includes(query)
}

type SourceVersions = {
  releases: KnowledgebaseRelease[]
  sample?: Record<string, string>
  registryState?: string
}
const SourceVersionContext = createContext<SourceVersions>({ releases: [] })

export function FindingKnowledgebases({ sampleVersions, children }: {
  sampleVersions?: Record<string, string>
  children: ReactNode
}) {
  const registry = useQuery({
    queryKey: ["knowledgebase-status"],
    queryFn: () => api.get<KnowledgebaseStatusPayload>("/public/knowledgebases/status").then(res => res.data),
    staleTime: 60_000,
  })
  return <SourceVersionContext.Provider value={{
    releases: registry.data?.releases || [],
    sample: sampleVersions,
    registryState: registry.data ? undefined : registry.isError ? "Unavailable" : "Loading…",
  }}>
    {registry.isError && <output className="block type-meta text-muted-foreground">Release information could not be refreshed. {displayError(registry.error, "")}</output>}
    <KnowledgebaseExplorer>{children}</KnowledgebaseExplorer>
  </SourceVersionContext.Provider>
}

const cosmicProductLabels: Record<string, string> = {
  cosmic: "Genome screens", cosmic_actionability: "Actionability", cosmic_cancer_gene_census: "Cancer Gene Census",
  cosmic_cgc_hallmarks: "CGC hallmarks", cosmic_mutation_census: "Cancer Mutation Census",
  cosmic_census_gene_mutations: "Census gene mutations", cosmic_signature_sbs: "SBS signatures",
  cosmic_signature_dbs: "DBS signatures", cosmic_signature_sv: "SV signatures",
}

function useProductReleases(source: KnowledgebaseSource) {
  const { releases } = useContext(SourceVersionContext)
  return releases.filter(row => row.status === "active" && knowledgebaseSourceDetails(row.source).key === source.replaceAll("-", "_"))
}

function productLabel(source: string) {
  const { family, product } = knowledgebaseSourceDetails(source)
  return cosmicProductLabels[source] || (product === "reference" ? family : product[0].toUpperCase() + product.slice(1))
}

function releaseLabel(release: string) {
  return release && release !== "unknown" ? release : "Release unknown"
}

function SourceReleaseBadges({ source }: { source: KnowledgebaseSource }) {
  const { sample, registryState } = useContext(SourceVersionContext)
  const products = useProductReleases(source)
  const groups = new Map<string, { family: string; version: string; names: string[] }>()
  for (const row of products) {
    const name = productLabel(row.source)
    const family = row.source.startsWith("cosmic_signature_") ? "Mutational signatures"
      : source === "cosmic" && row.source !== "cosmic_actionability" ? "COSMIC data products" : name
    const version = releaseLabel(row.release)
    const key = `${family}/${version}`
    const group = groups.get(key) ?? { family, version, names: [] }
    group.names.push(name)
    groups.set(key, group)
  }
  const sampleVersion = sample?.[source.replaceAll("-", "_")]
  return <>
    {groups.size > 0 && <span className="type-meta text-muted-foreground">Installed</span>}
    {groups.size ? Array.from(groups, ([key, group]) => (
      <span key={key} title={group.names.join(", ")}>
        <EvidenceBadge tone="info">{group.names.length === 1 ? group.names[0] : group.family}: {group.version}</EvidenceBadge>
      </span>
    )) : <span className="type-meta text-muted-foreground">{registryState || "No active product release"}</span>}
    {sampleVersion && <span className="type-meta text-muted-foreground">Sample annotation: {sampleVersion}</span>}
  </>
}

function InstalledProducts({ products }: { products: KnowledgebaseRelease[] }) {
  if (products.length < 2) return null
  return <details className="mb-2 rounded-md border border-border px-2 py-1">
    <summary className="cursor-pointer type-meta font-semibold">Installed products ({products.length})</summary>
    <dl className="mt-1 grid gap-x-4 sm:grid-cols-2 lg:grid-cols-3">
      {products.map(row => <div key={row.source} className="flex items-baseline justify-between gap-2 border-t border-border py-1 text-sm">
        <dt>{productLabel(row.source)}</dt><dd className="font-semibold">{releaseLabel(row.release)}</dd>
      </div>)}
    </dl>
  </details>
}

export function KnowledgebaseExplorer({ children }: { children: ReactNode }) {
  const [search, setSearch] = useState("")
  return (
    <KnowledgebaseSearchContext.Provider value={search}>
      <Surface as="section" aria-label="Knowledgebases" className="finding-knowledgebases space-y-2 p-3">
        <div className="finding-knowledge-heading flex flex-wrap items-center justify-between gap-2">
          <h3 className="type-card-title">Knowledgebases</h3>
          <SearchInput value={search} onChange={(event) => setSearch(event.target.value)}
            placeholder="Search all knowledgebase evidence" aria-label="Search all knowledgebase evidence" />
        </div>
        {children}
        {search.trim() && <p className="knowledge-search-empty type-body-sm text-muted-foreground">No matching knowledgebase evidence.</p>}
      </Surface>
    </KnowledgebaseSearchContext.Provider>
  )
}

export function objectMetrics(
  value: any,
  fields: Array<{ label: string; keys: string[] }>,
) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return []
  return fields.map(({ label, keys }) => ({
    label,
    value: keys.map((key) => value[key]).find(isPresent) ?? "-",
  }))
}

export function hpaExpressionRows(expression: any) {
  if (!expression || typeof expression !== "object" || Array.isArray(expression)) return []

  return Object.entries(expression)
    .filter(([, values]) => values && typeof values === "object" && !Array.isArray(values))
    .map(([transcript, values]) => {
      const tissues = Object.entries(values as Record<string, unknown>)
        .filter((entry): entry is [string, number] => typeof entry[1] === "number" && Number.isFinite(entry[1]) && entry[1] >= 0)
        .sort(([a, left], [b, right]) => right - left || a.localeCompare(b))
      return { transcript, tissues }
    })
}

export function oncokbApiSummary(payload: any, response: any) {
  const query = payload?.query || {}
  const mutationEffect = response?.mutationEffect || {}
  return [
    { label: "Reference genome", value: query?.referenceGenome || "-" },
    { label: "Genomic location", value: query?.genomicLocation || "-", monospace: true },
    { label: "Data version", value: response?.dataVersion || "-" },
    { label: "Gene exists", value: response?.geneExist == null ? "-" : String(Boolean(response.geneExist)) },
    { label: "Variant exists", value: response?.variantExist == null ? (response?.alleleExist == null ? "-" : String(Boolean(response.alleleExist))) : String(Boolean(response.variantExist)) },
    { label: "Oncogenic", value: response?.oncogenic || "-" },
    { label: "Mutation effect", value: mutationEffect?.knownEffect || mutationEffect?.description || "-" },
    { label: "Diagnostic level", value: response?.highestDiagnosticImplicationLevel || "-" },
    { label: "Prognostic level", value: response?.highestPrognosticImplicationLevel || "-" },
    { label: "Gene summary", value: response?.geneSummary || "-" },
    { label: "Variant summary", value: response?.variantSummary || "-" },
  ]
}

export function oncokbPublicGeneMetrics(record: any) {
  if (!record) return []
  const cancerGene = record.public_cancer_gene || record
  const geneSummary = record.public_gene_summary || record
  return [
    { label: "Public cancer gene", value: record.public_cancer_gene || record.oncokb_annotated != null ? "Yes" : "-" },
    { label: "Gene type", value: cancerGene.gene_type || geneSummary.gene_type },
    { label: "Entrez", value: cancerGene.entrez_gene_id || geneSummary.entrez_gene_id, monospace: true },
    { label: "Setting", value: geneSummary.setting },
    { label: "Sensitive level", value: geneSummary.highest_sensitive_level || "-" },
    { label: "Resistance level", value: geneSummary.highest_resistance_level || "-" },
    { label: "GRCh38 RefSeq", value: geneSummary.grch38_refseq || cancerGene.grch38_refseq, monospace: true },
  ]
}

export function oncokbActionRows(value: any) {
  if (!value) return []
  return Array.isArray(value) ? value : [value]
}

export function clinpgxGeneMetrics(record: any) {
  if (!record) return []
  return [
    { label: "ClinPGx ID", value: record.pharmgkb_accession_id, monospace: true },
    { label: "HGNC", value: record.hgnc_id, monospace: true },
    { label: "VIP", value: record.is_vip == null ? "-" : String(Boolean(record.is_vip)) },
    { label: "Variant annotation", value: record.has_variant_annotation == null ? "-" : String(Boolean(record.has_variant_annotation)) },
    { label: "CPIC dosing guideline", value: record.has_cpic_dosing_guideline == null ? "-" : String(Boolean(record.has_cpic_dosing_guideline)) },
  ]
}

export function clinpgxApiSummary(payload: any) {
  const response = payload?.response || {}
  const gene = response?.gene || response || {}
  const counts = response?.counts || {}
  const flags = response?.flags || {}
  return [
    { label: "Status", value: payload?.status || "-" },
    { label: "ClinPGx ID", value: response?.clinpgx_id || gene?.id || payload?.query?.clinpgx_id || "-", monospace: true },
    { label: "Symbol", value: response?.symbol || gene?.symbol || payload?.query?.symbol || "-" },
    { label: "Name", value: response?.name || gene?.name || payload?.local_record?.name || "-" },
    { label: "VIP tier", value: flags?.vip_tier || response?.vip?.tier || "-" },
    { label: "CPIC gene", value: flags?.cpic_gene == null ? "-" : String(Boolean(flags.cpic_gene)) },
    { label: "Guidelines", value: counts?.guideline_annotations },
    { label: "Labels", value: counts?.label_annotations },
    { label: "Variant annotations", value: counts?.variant_annotations },
    { label: "Connected drugs", value: counts?.connected_chemicals },
    { label: "Pathways", value: counts?.pathways },
  ]
}

export function VariantKnowledgeBlock({
  source,
  title,
  badges,
  searchData,
  defaultOpen = false,
  children,
}: {
  source: KnowledgebaseSource
  title: string
  badges?: ReactNode
  searchData?: unknown
  defaultOpen?: boolean
  children: ReactNode
}) {
  const search = useContext(KnowledgebaseSearchContext)
  const products = useProductReleases(source)

  const [expanded, setExpanded] = useState(defaultOpen)
  const [openedBefore, setOpenedBefore] = useState(defaultOpen)
  const [collapsedQuery, setCollapsedQuery] = useState<string | null>(null)
  const query = search.trim()
  const open = query ? query !== collapsedQuery : expanded
  if (!matchesKnowledgebaseSearch({ source, title, data: searchData }, search)) return null

  return (
    <details
      open={open}
      data-knowledgebase={source}
      className="knowledgebase-block group rounded-lg border"
    >
      <summary onClick={event => {
        event.preventDefault()
        setOpenedBefore(true)
        if (query) setCollapsedQuery(open ? query : null)
        else setExpanded(!expanded)
      }} className="knowledgebase-block-header flex cursor-pointer list-none items-center justify-between gap-3 px-3 py-2">
        <span className="flex min-w-0 flex-wrap items-center gap-2">
          <DatabaseBrand source={source} label={title} className="type-card-title text-foreground" logoClassName="h-8 w-20" />
          <SourceReleaseBadges source={source} />
          {badges}
        </span>
        <span className="rounded-md bg-muted px-2 py-0.5 type-label font-semibold uppercase text-muted-foreground group-open:hidden">Expand</span>
        <span className="hidden rounded-md bg-muted px-2 py-0.5 type-label font-semibold uppercase text-muted-foreground group-open:inline">Collapse</span>
      </summary>
      {(open || openedBefore) && <div className="border-t border-border px-3 py-3">
        <InstalledProducts products={products} />
        {children}
      </div>}
    </details>
  )
}

function cosmicRecordId(row: any) {
  return row?.id || row?.cosmic_fusion_id || row?.cosmic_structural_id
    || (Array.isArray(row?.cosmic_ids) ? row.cosmic_ids[0] : undefined)
}

function cosmicFinding(row: any) {
  if (row?.gene || row?.gene_symbol) {
    return [row.gene || row.gene_symbol, row.hgvsp || row.hgvsc || row.type]
      .filter(Boolean)
      .join(" · ")
  }
  if (row?.five_prime_gene_symbol || row?.three_prime_gene_symbol) {
    return [row.five_prime_gene_symbol, row.three_prime_gene_symbol].filter(Boolean).join("::")
  }
  if (row?.chrom_from || row?.chrom_to) {
    return `${row.chrom_from || "?"}:${row.location_from_min || "?"} · ${row.chrom_to || "?"}:${row.location_to_min || "?"}`
  }
  return row?.hgvsg || row?.type || "-"
}

const cosmicMatchPresentation: Record<string, { label: string; description: string }> = {
  small_variant: {
    label: "Exact variant",
    description: "Matched to the reported genomic allele or its stored COSMIC identifier.",
  },
  copy_number: {
    label: "Interval and gene",
    description: "Matched COSMIC copy-number records overlap the reported interval and affected genes.",
  },
  fusion: {
    label: "Gene pair",
    description: "Matched COSMIC fusion records contain the reported gene pair in either orientation.",
  },
  translocation: {
    label: "Breakpoint overlap",
    description: "Matched COSMIC structural records overlap one or both reported breakpoints.",
  },
}

function filterKnowledgebaseRows(rows: any[], search: string) {
  const query = search.trim().toLocaleLowerCase()
  if (!query) return rows
  return rows.filter((row) => JSON.stringify(row).toLocaleLowerCase().includes(query))
}

function evidenceValues(value: unknown) {
  const rawValues = Array.isArray(value) ? value : value == null ? [] : [value]
  return rawValues
    .flatMap((item) => String(item).split(/\s*[,;|]\s*/))
    .map((item) => item.trim())
    .filter((item) => item && item !== "-")
}

function EvidenceValues({
  value,
  tone = "info",
}: {
  value: unknown
  tone?: "neutral" | "success" | "warning" | "danger" | "info"
}) {
  const values = evidenceValues(value)
  if (!values.length) return <span className="text-muted-foreground">-</span>

  return (
    <div className="flex max-w-full flex-wrap gap-1">
      {values.map((item) => <EvidenceBadge key={item} tone={tone}>{item}</EvidenceBadge>)}
    </div>
  )
}

export function CosmicKnowledgeBlock({ evidence }: { evidence: any }) {
  const search = useContext(KnowledgebaseSearchContext)
  const normalizedSearch = search.trim().toLocaleLowerCase()
  const sourceNameMatches = Boolean(normalizedSearch) && "cosmic".includes(normalizedSearch)
  const rowSearch = sourceNameMatches ? "" : search
  const records = Array.isArray(evidence?.records) ? evidence.records : []
  const geneCensus = Array.isArray(evidence?.gene_census) ? evidence.gene_census : []
  const classifications = Array.isArray(evidence?.classifications) ? evidence.classifications : []
  const hallmarks = Array.isArray(evidence?.hallmarks) ? evidence.hallmarks : []
  const resistance = Array.isArray(evidence?.resistance) ? evidence.resistance : []
  const actionability = Array.isArray(evidence?.actionability) ? evidence.actionability : []
  const structuralVariants = Array.isArray(evidence?.structural_variants) ? evidence.structural_variants : []
  const visibleRecords = filterKnowledgebaseRows(records, rowSearch)
  const visibleClassifications = filterKnowledgebaseRows(classifications, rowSearch)
  const visibleGeneCensus = filterKnowledgebaseRows(geneCensus, rowSearch)
  const visibleHallmarks = filterKnowledgebaseRows(hallmarks, rowSearch)
  const visibleActionability = filterKnowledgebaseRows(actionability, rowSearch)
  const visibleResistance = filterKnowledgebaseRows(resistance, rowSearch)
  const visibleStructuralVariants = filterKnowledgebaseRows(structuralVariants, rowSearch)
  const visibleResultCount = [
    visibleRecords,
    visibleClassifications,
    visibleGeneCensus,
    visibleHallmarks,
    visibleActionability,
    visibleResistance,
    visibleStructuralVariants,
  ].reduce((total, rows) => total + rows.length, 0)
  const matchPresentation = cosmicMatchPresentation[evidence?.kind] || {
    label: "Relevant evidence",
    description: "Matched COSMIC evidence for this finding.",
  }
  const unavailable = Object.entries(evidence?.availability || {})
    .filter(([, available]) => available === false)
    .map(([product]) => ({
      product,
      label: ({
        actionability: "Actionability",
        breakpoints: "Breakpoints",
        cancer_gene_census: "Cancer Gene Census",
        classifications: "Tumour Classifications",
        census_gene_mutations: "Census Genes Mutations",
        copy_number: "Copy Number Analysis",
        fusions: "Fusions",
        cgc_hallmarks: "Hallmarks of Cancer",
        mutation_census: "Cancer Mutation Census",
        resistance_mutations: "Resistance Mutations",
        structural_variants: "Structural Variants",
        targeted_variants: "Targeted Screens Mutants",
      } as Record<string, string>)[product] || product,
    }))

  if (normalizedSearch && !sourceNameMatches && visibleResultCount === 0) return null

  return (
    <VariantKnowledgeBlock
      source="cosmic"
      title="COSMIC"
      defaultOpen={visibleResultCount > 0 || unavailable.length > 0 || Object.values(evidence?.coordinate_matching || {}).includes(false)}
      searchData={evidence}
      badges={evidence?.match_count ? <EvidenceBadge tone="info">{evidence.match_count} {evidence.kind === "copy_number" ? "observations" : evidence.match_count === 1 ? "matched record" : "matched records"}</EvidenceBadge> : null}
    >
      <div className="space-y-3">
        {Object.values(evidence?.coordinate_matching || {}).some(value => value === false) && (
          <p role="status" className="rounded-md border border-warn/30 bg-warn/10 p-2 text-sm text-warn">
            Coordinate matching is unavailable for products without a confirmed matching genome build.
            Identifier matches and gene-level context remain available.
          </p>
        )}
        {rowSearch ? (
          <span className="type-meta text-muted-foreground">
            {visibleResultCount} matching {visibleResultCount === 1 ? "row" : "rows"}
          </span>
        ) : null}
        <div className="knowledge-text-pair">
          {records.length ? (
            <Notice tone="success" className="flex items-start gap-2">
              <icon.target className="mt-0.5 size-4 shrink-0 text-pass" aria-hidden="true" />
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="type-body-sm font-semibold text-foreground">Relevant match</span>
                  <EvidenceBadge tone="success">{matchPresentation.label}</EvidenceBadge>
                </div>
                <p className="mt-0.5 type-meta text-muted-foreground">{matchPresentation.description}</p>
              </div>
            </Notice>
          ) : null}
          {unavailable.length ? (
            <Notice tone="warning" className="flex items-start gap-2 type-body-sm text-foreground">
              <icon.alertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
              <span>
                Not configured: {unavailable.map(({ label }) => label).join(", ")}.
              </span>
            </Notice>
          ) : null}
        </div>
        <div className="space-y-3">
          <div className="min-w-0">
            <h5 className="mb-1 type-section-title">Matched records</h5>
            <DetailDataTable
              rows={visibleRecords}
              initialRows={10}
              empty={rowSearch ? "No COSMIC records match this search." : "No matching COSMIC records are available for this finding."}
              columns={[
            {
              key: "id",
              header: "COSMIC record",
              render: (row: any) => {
                const identifier = cosmicRecordId(row)
                return identifier ? (
                  <a className="link-text" href={cosmicSearchUrl(String(identifier))} target="_blank" rel="noreferrer">
                    {identifier}
                  </a>
                ) : "-"
              },
            },
            {
              key: "finding",
              header: "Finding",
              render: (row: any) => (
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="font-semibold text-foreground">{cosmicFinding(row)}</span>
                  {evidence?.kind === "copy_number" && row.type ? (
                    <CopyNumberBadge value={row.type} />
                  ) : null}
                </div>
              ),
            },
            {
              key: "source",
              header: "Product",
              render: (row: any) => <EvidenceBadge>{row.source_product || "COSMIC"}</EvidenceBadge>,
            },
            {
              key: "evidence",
              header: "Evidence",
              render: (row: any) => {
                if (row.observations) {
                  return (
                    <EvidenceBadge tone="success">
                      {Number(row.observations).toLocaleString()} observations
                    </EvidenceBadge>
                  )
                }
                if (row.cosmic_sample_mutated != null) {
                  const mutated = Number(row.cosmic_sample_mutated).toLocaleString()
                  const tested = row.cosmic_sample_tested == null
                    ? null
                    : Number(row.cosmic_sample_tested).toLocaleString()
                  const sampleCount = tested ? `${mutated} / ${tested} samples` : `${mutated} samples`
                  return (
                    <div className="flex flex-wrap items-center gap-1.5">
                      {row.mutation_significance_tier ? (
                        <EvidenceBadge tone="warning">{row.mutation_significance_tier}</EvidenceBadge>
                      ) : null}
                      <span className="font-medium text-foreground">{sampleCount}</span>
                    </div>
                  )
                }
                const summary = row.mutation_significance_tier
                  || row.mutation_somatic_status
                  || row.primary_histology
                  || row.so_term
                  || row.mutation_type
                  || row.tier
                  || "-"
                return <span className="font-medium text-foreground">{summary}</span>
              },
            },
              ]}
            />
          </div>

          {classifications.length ? (
          <div className="min-w-0">
            <h5 className="mb-1 type-section-title">Tumour classifications</h5>
            <DetailDataTable
              rows={visibleClassifications}
              initialRows={10}
              empty="No tumour classifications match this search."
              columns={[
                { key: "id", header: "COSMIC phenotype", render: (row: any) => row.cosmic_phenotype_id || "-" },
                { key: "site", header: "Primary site", render: (row: any) => row.primary_site || "-" },
                { key: "histology", header: "Histology", render: (row: any) => row.primary_histology || "-" },
                { key: "subtype", header: "Subtype", render: (row: any) => row.histology_subtype_1 || row.histology_subtype_2 || "-" },
              ]}
            />
          </div>
          ) : null}

          {geneCensus.length ? (
          <div className="min-w-0">
            <h5 className="mb-1 type-section-title">Cancer Gene Census</h5>
            <DetailDataTable
              rows={visibleGeneCensus}
              initialRows={10}
              empty="No Cancer Gene Census records match this search."
              columns={[
                { key: "gene", header: "Gene", render: (row: any) => row.gene_symbol || "-" },
                { key: "tier", header: "CGC tier", render: (row: any) => <CosmicCensusTierBadge tier={row.tier} /> },
                { key: "role", header: "Role", render: (row: any) => row.role_in_cancer || "-" },
                { key: "origin", header: "Origin", render: (row: any) => <AnalysisIntentBadges somatic={row.somatic} germline={row.germline} /> },
                { key: "types", header: "Mutation types", render: (row: any) => row.mutation_types || "-" },
              ]}
            />
          </div>
          ) : null}

          {hallmarks.length ? (
          <div className="min-w-0">
            <h5 className="mb-1 type-section-title">Cancer Gene Census hallmarks</h5>
            <DetailDataTable
              rows={visibleHallmarks}
              initialRows={10}
              empty="No cancer hallmark records match this search."
              columns={[
                { key: "gene", header: "Gene", render: (row: any) => row.gene_symbol || "-" },
                { key: "hallmark", header: "Hallmark", render: (row: any) => row.hallmark || row.impact || "-" },
                { key: "description", header: "Description", render: (row: any) => <ExpandableText text={row.description || "-"} maxLength={120} /> },
              ]}
            />
          </div>
          ) : null}
        </div>

        {actionability.length ? (
          <div>
            <h5 className="mb-1 type-section-title">Actionability</h5>
            <DetailDataTable
              rows={visibleActionability}
              tableLayout="fixed"
              initialRows={10}
              empty="No actionability records match this search."
              columns={[
                {
                  key: "selection",
                  header: "Mutation selection",
                  className: "w-[40%]",
                  render: (row: any) => (
                    <ExpandableText
                      text={row.mutation_remark || row.mutation_selectivity || "-"}
                      maxLength={180}
                      className="text-foreground"
                    />
                  ),
                },
                { key: "disease", header: "Disease", className: "w-[24%]", render: (row: any) => <EvidenceValues value={evidenceValues(row.disease).flatMap(term => term.split(/\s*\/\s*/))} /> },
                { key: "drug", header: "Drug", className: "w-[24%]", render: (row: any) => <EvidenceValues value={row.drug_combination} /> },
                {
                  key: "evidence",
                  header: "Evidence",
                  className: "w-[12%]",
                  render: (row: any) => (
                    <EvidenceValues
                      value={row.actionability_rank_description || row.development_status || row.actionability_rank}
                    />
                  ),
                },
              ]}
            />
          </div>
        ) : null}

        {resistance.length ? (
          <div>
            <h5 className="mb-1 type-section-title">Resistance Mutations</h5>
            <DetailDataTable
              rows={visibleResistance}
              initialRows={10}
              empty="No resistance records match this search."
              columns={[
                { key: "finding", header: "Finding", render: (row: any) => row.hgvsp || row.mutation_aa || row.hgvsc || row.mutation_cds || "-" },
                { key: "drug", header: "Drug", render: (row: any) => row.drug_name || "-" },
                { key: "response", header: "Response", render: (row: any) => row.drug_response || "-" },
              ]}
            />
          </div>
        ) : null}

        {structuralVariants.length ? (
          <div>
            <h5 className="mb-1 type-section-title">Structural variant context</h5>
            <DetailDataTable
              rows={visibleStructuralVariants}
              initialRows={10}
              empty="No structural variant records match this search."
              columns={[
                { key: "id", header: "COSMIC record", render: (row: any) => row.cosmic_structural_id || "-" },
                { key: "type", header: "Type", render: (row: any) => <EvidenceBadge tone="info">{row.mutation_type || "Structural"}</EvidenceBadge> },
                { key: "description", header: "Description", render: (row: any) => <ExpandableText text={row.description || "-"} maxLength={120} /> },
              ]}
            />
          </div>
        ) : null}
      </div>
    </VariantKnowledgeBlock>
  )
}

function identifierValues(value: unknown): string[] {
  const values = Array.isArray(value) ? value : value ? [value] : []
  return listUnique(values.map(String).map((item) => item.trim()).filter(Boolean))
}

function listUnique(values: string[]) {
  return [...new Set(values)]
}

function IdentifierRow({
  label,
  values,
  href,
}: {
  label: string
  values: string[]
  href: (value: string) => string
}) {
  return (
    <div className="min-w-0 rounded-md border border-border/70 bg-background/45 px-2 py-1.5">
      <div className="detail-field-label mb-1">{label}</div>
      {values.length ? (
        <div className="flex flex-wrap gap-1.5">
          {values.map((value) => (
            <a
              key={value}
              className="inline-flex min-w-0 items-center gap-1 rounded-md border border-border bg-background px-2 py-1 type-badge text-primary hover:bg-primary/10"
              href={href(value)}
              target="_blank"
              rel="noreferrer"
            >
              <span className="break-all">{value}</span>
              <icon.externalLink className="size-3 shrink-0" />
            </a>
          ))}
        </div>
      ) : (
        <span className="type-body-sm text-muted-foreground">Not available</span>
      )}
    </div>
  )
}

export function VariantIdentifierLinks({ variant }: { variant: any }) {
  const cosmicIds = identifierValues(variant?.cosmic_ids)
  const dbsnpIds = identifierValues(variant?.dbsnp_ids ?? variant?.dbsnp_id)
  const pubmedIds = identifierValues(variant?.pubmed_ids)

  return (
    <div>
      <h4 className="mb-1.5 type-label font-semibold uppercase text-muted-foreground">Stored identifiers</h4>
      <div className="variant-identifier-blocks">
        <IdentifierRow label="COSMIC" values={cosmicIds} href={cosmicSearchUrl} />
        <IdentifierRow label="dbSNP" values={dbsnpIds} href={dbsnpUrl} />
        <IdentifierRow label="PubMed" values={pubmedIds} href={pubmedArticleUrl} />
      </div>
    </div>
  )
}

export function clinpgxEvidenceRows(payload: any, key: string) {
  const response = payload?.response || {}
  return Array.isArray(response?.[key]) ? response[key] : []
}

export function clinpgxEvidenceColumns(kind: "annotation" | "object") {
  if (kind === "object") {
    return [
      { key: "name", header: "Name", render: (row: any) => <span className="font-semibold">{row.name || "-"}</span> },
      { key: "type", header: "Type", render: (row: any) => row.type || "-" },
      { key: "connections", header: "Connections", render: (row: any) => Array.isArray(row.connection_types) && row.connection_types.length ? row.connection_types.join(", ") : "-" },
    ]
  }
  return [
    { key: "name", header: "Annotation", render: (row: any) => <span className="font-semibold">{row.name || row.id || "-"}</span> },
    { key: "type", header: "Type", render: (row: any) => row.type || "-" },
    {
      key: "summary",
      header: "Summary",
      render: (row: any) => <ExpandableText text={row.sentence || row.description || row.significance || "-"} maxLength={96} className="max-w-xl text-xs leading-5 text-muted-foreground" />,
    },
  ]
}

export function externalVariantLinks(variant: any, csq: any, data: any, canOpenIgv: boolean) {
  const gene = csq?.SYMBOL
  const hgvsp = csq?.HGVSp
  const clinvar = variant?.INFO?.CLNACC
  const position = variant?.CHROM && variant?.POS ? `${variant.CHROM}:${variant.POS}` : ""

  return [
    ...(canOpenIgv ? igvAlignmentLinks(data?.bam_id, position, data?.design_bed_paths) : []),
    clinvar ? { label: `ClinVar ${clinvar}`, value: clinvar, href: clinvarSearchUrl(clinvar) } : null,
    gene ? { label: `cBioPortal ${gene}`, value: gene, href: cbioportalOncoprintUrl(gene) } : null,
    gene ? { label: `OncoKB ${gene}`, value: gene, href: oncokbGeneUrl(gene) } : null,
    gene && hgvsp ? { label: "LitVar", value: `${gene} ${hgvsp}`, href: litvarSearchUrl(`${gene} ${hgvsp}`) } : null,
  ].filter(Boolean) as any[]
}
