// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Surface } from "@/components/ui/surface"
import { FindingCommentComposer, FindingCommentLists } from "@/components/comments/FindingComments"
import {
  DetailDataTable,
  DetailMetricTable,
  SearchableEvidenceTable,
  EvidenceBadge,
  ExternalLinksCard,
} from "@/components/detail/DetailEvidenceCards"
import { ExpandableText } from "@/components/detail/ExpandableText"
import { ClassificationsCard } from "@/components/detail/FindingDetailCards"
import {
  DetailCard,
  DetailField,
  FindingCallerMeta,
  FindingDetailHero,
  FindingDetailShell,
  FindingError,
  FindingIdentityCard,
  FindingLoading,
  FindingMainGrid,
} from "@/components/detail/FindingDetailLayout"
import { HotspotIndicator } from "@/components/detail/HotspotIndicator"
import { TranscriptConsequencesTable } from "@/components/detail/TranscriptConsequencesTable"
import { VariantActionButtons } from "@/components/detail/VariantActionButtons"
import {
  externalVariantLinks,
  oncokbActionRows,
  VariantIdentifierLinks
} from "@/components/detail/VariantKnowledgebase"
import { GeneWithOncoKbBadge } from "@/components/knowledgebase/OncoKbGeneBadge"
import { VepVersionBadge } from "@/components/ui/vep-version-badge"
import { api } from "@/lib/api"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { displayValue, localDate, percentValue } from "@/lib/detail-formatters"
import { notifyActionError } from "@/lib/notifications"
import { sampleDetailPath, sampleDetailTabPath, sampleFindingPath, sampleUrlKey } from "@/lib/sample-routing"
import { CallerBadges, ConsequenceBadges, FilterFlagBadges, ImpactBadge, PredictionBadge, StatusBadges, TierBadge } from "@/lib/variant-ui"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router-dom"
import { caseVaf, clinicalSig, describeGenotype, ponRows, variantLocation } from "./variant-detail-presentation"
import { VariantEvidencePanel } from "./VariantEvidencePanel"

const genotypeColor = {
  neutral: "text-muted-foreground",
  reference: "text-foreground",
  heterozygous: "text-info",
  alternate: "text-primary",
  incomplete: "text-warn",
}

function ClinVarTerms({ value }: { value: unknown }) {
  const [expanded, setExpanded] = useState(false)
  const values = Array.isArray(value) ? value : [value]
  const terms = [...new Set(values.flatMap(term => typeof term === "string"
    ? term.split(/[,;|&]+|\band\b/i).map(text => text.trim().replaceAll("_", " ")).filter(text => text && text !== "-")
    : []))]
  if (!terms.length) return <span>-</span>
  return <div className="flex flex-wrap items-center gap-1">
    {(expanded ? terms : terms.slice(0, 5)).map(term => <EvidenceBadge key={term}>{term}</EvidenceBadge>)}
    {terms.length > 5 && <button type="button" className="link-text type-meta" aria-expanded={expanded}
      onClick={() => setExpanded(!expanded)}>{expanded ? "Show less" : `Show ${terms.length - 5} more`}</button>}
  </div>
}

export function VariantDetail() {
  const { id, varId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const access = useCurrentUserAccess()
  const [commentDraft, setCommentDraft] = useState("")
  const variantQueryKey = ['variant', id, varId]

  const endpoint = `/samples/${encodeURIComponent(id || "")}/small-variants/${encodeURIComponent(varId || "")}`
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: variantQueryKey,
    queryFn: ({ signal }) => api.get(`${endpoint}/review`, { signal }).then(res => res.data),
  })
  const canonicalReview = Boolean(data?.variant && (!data.sample?.name || data.sample.name === id))
  const source = location.state
  const fromTable = source?.finding === varId && typeof source?.transcript === "string"
  const transcript = data ? data.variant?.INFO?.selected_CSQ?.Feature ?? "" : source?.transcript
  const transcriptQuery = transcript === undefined ? "" : `?transcript=${encodeURIComponent(transcript)}`
  const evidenceEnabled = data ? canonicalReview : fromTable
  const knowledge = useQuery({
    queryKey: [...variantQueryKey, "knowledge", transcript],
    queryFn: ({ signal }) => api.get(`${endpoint}/knowledge${transcriptQuery}`, { signal, errorNotice: "inline" }).then(res => res.data),
    enabled: evidenceEnabled,
  })
  const occurrences = useQuery({
    queryKey: [...variantQueryKey, "occurrences", transcript],
    queryFn: ({ signal }) => api.get(`${endpoint}/occurrences${transcriptQuery}`, { signal, errorNotice: "inline" }).then(res => res.data),
    enabled: evidenceEnabled,
  })
  const retryEvidence = (query: typeof knowledge) => {
    if (query.error && "status" in query.error && query.error.status === 409) void refetch()
    else void query.refetch()
  }
  const { data: filterFlagMetadata } = useQuery({
    queryKey: ["filter-flag-metadata"],
    queryFn: () => api.get("/public/filter-flags/metadata").then(res => res.data),
    staleTime: 10 * 60 * 1000,
  })
  const transcriptSelection = useMutation({
    mutationFn: (featureId: string) =>
      api.patch(`${sampleDetailPath(null, id)}/small-variants/${encodeURIComponent(varId || "")}/selected-transcript`, { feature_id: featureId }).then(res => res.data),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: variantQueryKey, refetchType: "none" })
      void refetch()
      queryClient.invalidateQueries({ queryKey: ["sample-comment-suggestion", sampleUrlKey(data?.sample, id)] })
    },
    onError: (err) => notifyActionError("Unable to select transcript", err, "Transcript selection"),
  })
  const routeSample = data?.sample
  useEffect(() => {
    if (routeSample?.name && id && varId && id !== routeSample.name) {
      navigate(sampleFindingPath(routeSample, id, "variant", varId), {
        replace: true,
        state: location.state,
      })
    }
  }, [id, location.state, navigate, routeSample, routeSample?.name, varId])

  if (isLoading) {
    return <FindingLoading />
  }

  if (error || !data) {
    return (
      <FindingError
        title="Error loading variant"
        message={displayError(error, "No usable response was received. Reload this view to try again.")}
        backTo={sampleDetailPath(null, id)}
      />
    )
  }

  const { variant, sample, latest_classification } = data
  const genotypes: { type?: string; sample?: string; GT?: string; AF?: number; VD?: number; DP?: number }[] = variant?.GT || []
  const vaf = caseVaf(genotypes)
  const sampleRouteKey = sampleUrlKey(sample, id)
  const sampleHref = sampleDetailTabPath(sample, id, "snvs")
  const previousSampleHref = typeof location.state === "object" && location.state && "from" in location.state
    ? String((location.state as { from?: string }).from || sampleHref)
    : sampleHref
  const csq = variant?.INFO?.selected_CSQ || {}
  const displayGene = csq.display_symbol || csq.SYMBOL
  const resolvedGene = csq.SYMBOL
  const selectedFeature = String(csq?.Feature || "").trim()
  const transcriptHgnc = csq.HGNC_ID || (selectedFeature && data.transcripts?.find(
    (row: { Feature?: string }) => row.Feature === selectedFeature,
  )?.HGNC_ID)
  const hgncNumber = /^(?:HGNC:)?(\d+)$/i.exec(String(transcriptHgnc || "").trim())?.[1]
  const callers = variant?.INFO?.variant_callers || variant?.callers || []

  const titleVariantId = csq.HGVSp && csq.HGVSp !== "-" ? csq.HGVSp : (csq.HGVSc || variant?.ALT?.[0] || "")

  return (
    <FindingDetailShell>
      <FindingDetailHero
        backTo={previousSampleHref}
        genes={[String(displayGene || resolvedGene || "")]}
        identity={titleVariantId}
        sampleHref={sampleHref}
        sample={sample}
        status={<StatusBadges finding={variant} gene={resolvedGene}
          hasOncoKbCancerGene={Boolean(knowledge.data?.oncokb_gene?.public_cancer_gene)}
          hasOncoKbActionable={oncokbActionRows(knowledge.data?.oncokb_action).length > 0}
          cosmicCancerGenes={(knowledge.data?.cosmic?.gene_census || [])
            .filter((row: { gene_symbol?: string }) => row.gene_symbol === resolvedGene)
            .map((row: { gene_symbol: string }) => row.gene_symbol)}
          hasClinPgxGene={Boolean(knowledge.data?.clinpgx_gene)} clinPgxRecord={knowledge.data?.clinpgx_gene} />}
        callers={
          <FindingCallerMeta>
            <CallerBadges value={callers} />
          </FindingCallerMeta>
        }
        actions={
          <VariantActionButtons
            canRemoveAssayBlacklist={hasPermission(access.data, "snv.blacklist:remove")}
            sampleId={sampleRouteKey}
            resourceType="small_variant"
            variant={variant}
            onUpdate={() => refetch()}
          />
        }
        statLabel="VAF"
        statValue={vaf}
      />

      <FindingMainGrid
        className="snv-review [--finding-aside-width:27rem]"
        main={
          <>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              <FindingIdentityCard title="Variant Identity">
                <DetailField label="Gene">
                  <GeneWithOncoKbBadge
                    gene={resolvedGene}
                    displayGene={displayGene}
                    resolvedGene={resolvedGene}
                    hgncId={hgncNumber}
                    record={knowledge.data?.oncokb_gene}
                    showOncoKbBadge={false}
                  />
                </DetailField>
                <DetailField label="Canonical transcript" valueClassName="text-primary/80">{csq.Feature}</DetailField>
                <DetailField label="Consequence">
                  <ConsequenceBadges value={csq.Consequence} translations={data.vep_conseq_translations} />
                </DetailField>
                <DetailField label="Impact"><ImpactBadge value={csq.IMPACT} /></DetailField>
                <DetailField label="Variant class">{data.vep_var_class_translations?.[variant?.variant_class]?.display_name || variant?.variant_class || csq.VARIANT_CLASS || "-"}</DetailField>
                <DetailField label="Hotspot"><HotspotIndicator variant={variant} showLabel /></DetailField>
                <DetailField label="Position"><ExpandableText text={variantLocation(variant)} maxLength={24} /></DetailField>
                <DetailField label="Filter flags"><FilterFlagBadges value={variant?.FILTER} metadata={filterFlagMetadata} analysis="snv" callers={callers} /></DetailField>
                <DetailField label="cDNA"><ExpandableText text={csq.HGVSc || "-"} maxLength={24} /></DetailField>
                <DetailField label="Protein"><ExpandableText text={csq.HGVSp || "-"} maxLength={24} /></DetailField>
                <DetailField label="Exon">{csq.EXON || "-"}</DetailField>
                <DetailField label="Intron">{csq.INTRON || "-"}</DetailField>
                <DetailField label="Indel size">{variant?.INFO?.SVLEN || variant?.indel_size || "-"}</DetailField>
                <DetailField label="HGNC ID">{hgncNumber
                  ? <Link to={`/public/gene/${hgncNumber}/info`} className="link-text">HGNC:{hgncNumber}</Link>
                  : "-"}</DetailField>
                {genotypes.map((gt, index) => <DetailField key={index} label={`${gt.type || gt.sample || "Sample"} frequency (alt / depth)`}>
                  {percentValue(gt.AF, 1)} ({displayValue(gt.VD)} / {displayValue(gt.DP)})
                </DetailField>)}
              </FindingIdentityCard>

              <FindingCommentComposer
                sampleId={sampleRouteKey}
                resourceType="small_variant"
                resource={variant}
                assayGroup={data.assay_group}
                diagnosis={data.diagnosis}
                queryKeys={[["variant", id, varId]]}
                draftText={commentDraft}
                onDraftChange={setCommentDraft}
              />
            </div>

            <FindingCommentLists
              sampleId={sampleRouteKey}
              resourceType="small_variant"
              resource={variant}
              queryKeys={[["variant", id, varId]]}
              findingLabel="Variant"
              sampleComments={variant?.comments || []}
              globalComments={data.annotations || variant?.global_annotations || []}
              onUseAsDraft={setCommentDraft}
            />

            <DetailCard className="finding-pon" title="Panel Of Normals Evidence" tone="info">
              <DetailDataTable
                rows={ponRows(data.pon)}
                tableLayout="fixed"
                empty="No panel-of-normals evidence available."
                columns={[
                  { key: "caller", header: "Tool", className: "w-1/5 [overflow-wrap:anywhere]", render: (row) => row.caller },
                  { key: "detected", header: "Count (frequency %)", className: "w-1/4", render: (row) => row.detected },
                  { key: "frequencies", header: "Latest 20 frequencies (%)", render: (row) => row.frequencies.length ? (
                    <div className="flex flex-wrap gap-1">
                      {row.frequencies.map((frequency, index) => <EvidenceBadge key={index}>{frequency}</EvidenceBadge>)}
                    </div>
                  ) : "-" },
                ]}
              />
            </DetailCard>

            <div className="finding-review-references">
              <ExternalLinksCard
                title="External Evidence and Identifiers"
                links={externalVariantLinks(variant, csq, data, hasPermission(access.data, "igv:view"))}
              >
                <VariantIdentifierLinks variant={variant} />
              </ExternalLinksCard>

              <DetailCard title="Population Frequencies" tone="info">
                <DetailMetricTable
                  metrics={[
                    { label: "gnomAD", value: percentValue(variant?.gnomad_frequency, 4) },
                    { label: "gnomAD max", value: percentValue(variant?.gnomad_max, 4) },
                    { label: "ExAC", value: percentValue(variant?.exac_frequency, 4) },
                    { label: "1000G", value: percentValue(variant?.thousandG_frequency, 4) },
                  ]}
                  dense
                />
              </DetailCard>
            </div>
          </>
        }
        aside={
          <>
            <ClassificationsCard
              latest={latest_classification}
              other={data.other_classifications || variant?.additional_classifications || []}
              sampleId={sampleRouteKey}
              resourceType="small_variant"
              resourceId={String(variant?._id || "")}
              onUpdate={() => refetch()}
            />

            <DetailCard title="Sample Genotype" tone="success">
              <div className="grid grid-cols-[auto_minmax(0,1fr)_auto] gap-x-3 gap-y-2">
                {genotypes.map((gt, i) => {
                  const { label, phase, tone } = describeGenotype(gt.GT)
                  return <div
                    key={i}
                    className="paper-inset col-span-full grid min-w-0 grid-cols-subgrid items-center rounded-lg px-3 py-1.5"
                  >
                    <div className="min-w-0">
                      <span className="detail-field-label">Sample</span>
                      <EvidenceBadge tone="info">{gt.type || "Unknown"}</EvidenceBadge>
                    </div>
                    <strong className={`text-center text-lg font-semibold leading-tight tabular-nums [overflow-wrap:anywhere] ${genotypeColor[tone]}`}>
                      {displayValue(gt.GT)}
                    </strong>
                    <div className="text-right leading-tight">
                      <div className="type-body-sm font-medium">{label}</div>
                      {phase && <div className="type-meta text-muted-foreground">{phase}</div>}
                    </div>
                  </div>
                })}
                {!genotypes.length && <p className="col-span-full type-body-sm text-muted-foreground">No genotype data available.</p>}
              </div>
            </DetailCard>

            <DetailCard title="Prediction and Clinical Signals">
              <div className="space-y-2.5">
                <Surface variant="inset" className="min-w-0 p-2.5">
                  <span className="detail-field-label">CADD</span>
                  <span className="type-body font-semibold">{displayValue(csq.CADD_PHRED)}</span>
                </Surface>
                <Surface variant="inset" className="min-w-0 p-2.5">
                  <span className="detail-field-label">ClinVar</span>
                  <ClinVarTerms key={variant._id} value={clinicalSig(csq, variant)} />
                </Surface>
                <div className="grid grid-cols-2 gap-2">
                  <Surface variant="inset" className="min-w-0 overflow-hidden  p-2.5">
                    <span className="detail-field-label">SIFT</span>
                    <PredictionBadge value={csq.SIFT} />
                  </Surface>
                  <Surface variant="inset" className="min-w-0 overflow-hidden  p-2.5">
                    <span className="detail-field-label">PolyPhen</span>
                    <PredictionBadge value={csq.PolyPhen} />
                  </Surface>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <Surface variant="inset" className="min-w-0  p-2.5">
                    <span className="detail-field-label">Called by</span>
                    <div className="min-w-0 overflow-hidden"><CallerBadges value={callers} /></div>
                  </Surface>
                  <Surface variant="inset" className="min-w-0  p-2.5">
                    <span className="detail-field-label">Transcript selected by</span>
                    <ExpandableText
                      text={displayValue(variant?.INFO?.selected_CSQ_criteria)}
                      maxLength={32}
                      className="type-body-sm text-foreground"
                    />
                  </Surface>
                </div>
              </div>
            </DetailCard>

            <DetailCard className="finding-seen" title="Seen In Other Samples" tone="info">
              {occurrences.isError ? <p role="alert">Other samples could not be loaded. {displayError(occurrences.error, "")} <button className="link-text" onClick={() => retryEvidence(occurrences)}>Retry</button></p>
                : !occurrences.data ? <p role="status">Loading other samples…</p>
                : <SearchableEvidenceTable key={variant._id}
                rows={occurrences.data}
                searchLabel="Search samples or assay groups"
                searchPlaceholder="Search"
                searchText={(row: any) => [row.sample_name || row.sample || row.SAMPLE || row.name, row.assay_group].join(" ")}
                tableLayout="fixed"
                empty="No matching variants found in other samples."
                columns={[
                  {
                    key: "sample",
                    header: "Sample",
                    render: (row: any) => {
                      const sampleName = row.sample_name || row.sample || row.SAMPLE || row.name
                      return <div>
                        {sampleName ? <ExpandableText href={sampleDetailPath(row, sampleName)} text={sampleName} maxLength={14} /> : "-"}
                        {row.time_added && <span className="block type-meta text-muted-foreground">{localDate(row.time_added)}</span>}
                      </div>
                    },
                  },
                  { key: "assay_group", header: "Assay group", className: "w-[27%] [overflow-wrap:anywhere]", render: (row: any) => row.assay_group || "-" },
                  { key: "vaf", header: "VAF", className: "w-16 whitespace-nowrap", render: (row: any) => <span className="type-allele-frequency">{percentValue(row.vaf, 1)}</span> },
                  { key: "tier", header: "Tier", className: "w-12", render: (row: any) => <TierBadge tier={row.classification?.class ?? row.class ?? row.tier} /> },
                ]}
              />}
            </DetailCard>
          </>
        }
      >
        {knowledge.isError ? <DetailCard title="Knowledge Bases"><p role="alert">Knowledgebase evidence could not be loaded. {displayError(knowledge.error, "")} <button className="link-text" onClick={() => retryEvidence(knowledge)}>Retry</button></p></DetailCard>
          : knowledge.data ? <VariantEvidencePanel key={variant._id} selectedTranscript={selectedFeature} data={{ ...knowledge.data, sample }} geneSymbol={csq.SYMBOL} id={id} varId={varId} />
          : <DetailCard title="Knowledge Bases"><p role="status">Loading knowledgebase evidence…</p></DetailCard>}

        <DetailCard className="clear-both" title={<>
          Transcript Consequences <span className="type-meta text-muted-foreground">{data.transcripts?.length ?? 0}</span>
          <VepVersionBadge version={sample?.database_versions?.vep} />
        </>}>
          <TranscriptConsequencesTable
            rows={data.transcripts ?? []}
            selectedFeature={selectedFeature}
            consequenceTranslations={data.vep_conseq_translations}
            selecting={transcriptSelection.isPending}
            onSelectTranscript={(featureId) => transcriptSelection.mutate(featureId)}
          />
        </DetailCard>
      </FindingMainGrid>
    </FindingDetailShell>
  )
}
