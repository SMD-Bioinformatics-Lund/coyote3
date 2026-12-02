// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import { FindingCommentComposer, FindingCommentLists } from "@/components/comments/FindingComments"
import {
  DetailDataTable,
  DetailMetricTable,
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
  VariantIdentifierLinks
} from "@/components/detail/VariantKnowledgebase"
import { GeneWithOncoKbBadge } from "@/components/knowledgebase/OncoKbGeneBadge"
import { VepVersionBadge } from "@/components/ui/vep-version-badge"
import { api } from "@/lib/api"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { displayValue, percentValue } from "@/lib/detail-formatters"
import { notifyActionError } from "@/lib/notifications"
import { sampleDetailPath, sampleDetailTabPath, sampleFindingPath, sampleUrlKey } from "@/lib/sample-routing"
import { CallerBadges, ConsequenceBadges, FilterFlagBadges, ImpactBadge, PredictionBadge, StatusBadges, TierBadge } from "@/lib/variant-ui"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useEffect, useState } from "react"
import { Link, useLocation, useNavigate, useParams } from "react-router-dom"
import { caseVaf, clinicalSig, ponRows, variantLocation } from "./variant-detail-presentation"
import { VariantEvidencePanel } from "./VariantEvidencePanel"

export function VariantDetail() {
  const { id, varId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const queryClient = useQueryClient()
  const access = useCurrentUserAccess()
  const [commentDraft, setCommentDraft] = useState("")
  const variantQueryKey = ['variant', id, varId]

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: variantQueryKey,
    queryFn: () => api.get(`/samples/${encodeURIComponent(id || "")}/small-variants/${encodeURIComponent(varId || "")}`).then(res => res.data)
  })
  const { data: filterFlagMetadata } = useQuery({
    queryKey: ["filter-flag-metadata"],
    queryFn: () => api.get("/public/filter-flags/metadata").then(res => res.data),
    staleTime: 10 * 60 * 1000,
  })
  const transcriptSelection = useMutation({
    mutationFn: (featureId: string) =>
      api.patch(`${sampleDetailPath(null, id)}/small-variants/${encodeURIComponent(varId || "")}/selected-transcript`, { feature_id: featureId }).then(res => res.data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: variantQueryKey })
      queryClient.invalidateQueries({ queryKey: ["sample-comment-suggestion", sampleUrlKey(data?.sample, id)] })
      refetch()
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
        message={error instanceof Error ? error.message : "Unknown error"}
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
  const callers = variant?.INFO?.variant_callers || variant?.callers || []

  const titleVariantId = csq.HGVSp && csq.HGVSp !== "-" ? csq.HGVSp : (csq.HGVSc || variant?.ALT?.[0] || "")

  return (
    <FindingDetailShell>
      <FindingDetailHero
        backTo={previousSampleHref}
        genes={[String(displayGene || resolvedGene || "")]}
        identity={titleVariantId}
        sampleHref={sampleHref}
        sampleName={sample?.name || id}
        callers={
          <FindingCallerMeta>
            <CallerBadges value={callers} />
            <StatusBadges finding={variant} />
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
        className="xl:grid-cols-[minmax(0,1fr)_27rem]"
        main={
          <>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              <FindingIdentityCard title="Variant Identity">
                <DetailField label="Gene">
                  <GeneWithOncoKbBadge
                    gene={resolvedGene}
                    displayGene={displayGene}
                    resolvedGene={resolvedGene}
                    hgncId={csq.HGNC_ID}
                    record={data.oncokb_gene}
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
                <DetailField label="VAF">{vaf}</DetailField>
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

            <DetailCard title="Panel Of Normals Evidence" tone="info">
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

            <VariantEvidencePanel data={data} geneSymbol={csq.SYMBOL} id={id} varId={varId} />

            <DetailCard title="Transcript Consequences">
              <div className="mb-2"><VepVersionBadge version={sample?.database_versions?.vep} /></div>
              <TranscriptConsequencesTable
                rows={data.transcripts}
                selectedFeature={selectedFeature}
                consequenceTranslations={data.vep_conseq_translations}
                selecting={transcriptSelection.isPending}
                onSelectTranscript={(featureId) => transcriptSelection.mutate(featureId)}
              />
            </DetailCard>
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
              <div className="space-y-2">
                {genotypes.map((gt, i) => (
                  <div
                    key={i}
                    className="paper-inset flex min-w-0 items-center justify-between gap-3 rounded-lg px-3 py-1.5"
                  >
                    <div className="min-w-0">
                      <span className="detail-field-label">Sample</span>
                      <EvidenceBadge tone="info">{gt.type || "Unknown"}</EvidenceBadge>
                    </div>
                    <div className="text-right">
                      <span className="detail-field-label">Genotype</span>
                      <span className="type-body-sm font-semibold text-foreground">{displayValue(gt.GT)}</span>
                    </div>
                  </div>
                ))}
                {!variant?.GT?.length ? <p className="type-body-sm text-muted-foreground">No genotype data available.</p> : null}
              </div>
            </DetailCard>

            <DetailCard title="Prediction and Clinical Signals">
              <div className="space-y-2.5">
                <div className="grid grid-cols-2 gap-2">
                  <Surface variant="inset" className="min-w-0  p-2.5">
                    <span className="detail-field-label">CADD</span>
                    <span className="type-body font-semibold text-foreground">{displayValue(csq.CADD_PHRED)}</span>
                  </Surface>
                  <Surface variant="inset" className="min-w-0  p-2.5">
                    <span className="detail-field-label">ClinVar</span>
                    <ExpandableText
                      text={displayValue(clinicalSig(csq, variant))}
                      maxLength={18}
                      className="type-body-sm font-semibold text-foreground"
                    />
                  </Surface>
                </div>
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
            </DetailCard>

            <ExternalLinksCard
              title="External Evidence and Identifiers"
              links={externalVariantLinks(variant, csq, data)}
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

            <DetailCard title="Seen In Other Samples" tone="info">
              <DetailDataTable
                rows={data.in_other_samples || data.in_other || []}
                tableLayout="fixed"
                empty="No matching variants found in other samples."
                columns={[
                  {
                    key: "sample",
                    header: "Sample",
                    render: (row: any) => {
                      const sampleName = row.sample_name || row.sample || row.SAMPLE || row.name
                      return sampleName ? (
                        <Link to={sampleDetailPath(row, sampleName)} className="link-text [overflow-wrap:anywhere]">
                          {sampleName}
                        </Link>
                      ) : "-"
                    },
                  },
                  { key: "assay_group", header: "Assay group", className: "w-[22%] [overflow-wrap:anywhere]", render: (row: any) => row.assay_group || "-" },
                  { key: "vaf", header: "VAF", className: "w-16 whitespace-nowrap", render: (row: any) => <span className="type-allele-frequency">{percentValue(row.vaf, 1)}</span> },
                  { key: "tier", header: "Tier", className: "w-12", render: (row: any) => <TierBadge tier={row.classification?.class ?? row.class ?? row.tier} /> },
                ]}
              />
            </DetailCard>
          </>
        }
      />
    </FindingDetailShell>
  )
}
