// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { useEffect } from "react"
import { useLocation, useNavigate, useParams } from "react-router-dom"
import { useQuery } from "@tanstack/react-query"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { api } from "@/lib/api"
import { VariantActionButtons } from "@/components/detail/VariantActionButtons"
import { ClassificationsCard } from "@/components/detail/FindingDetailCards"
import { FindingCommentComposer, FindingCommentLists } from "@/components/comments/FindingComments"
import {
  SearchableEvidenceTable,
  DetailMetricTable,
  ExternalLinksCard,
} from "@/components/detail/DetailEvidenceCards"
import { Badge } from "@/components/ui/badge"
import { percentValue } from "@/lib/detail-formatters"
import { cnvCopyNumber, cnvRatio } from "@/lib/cnv-metrics"
import { ArtefactFrequencyBadges, CallerBadges, CopyNumberBadge, FilterFlagBadges, StatusBadges } from "@/lib/variant-ui"
import {
  DetailCard,
  DetailField,
  FindingDetailShell,
  FindingError,
  FindingCallerMeta,
  FindingDetailHero,
  FindingIdentityCard,
  FindingLoading,
  FindingMainGrid,
} from "@/components/detail/FindingDetailLayout"
import { sampleDetailPath, sampleDetailTabPath, sampleFindingPath, sampleUrlKey } from "@/lib/sample-routing"
import { cbioportalOncoprintUrl, igvAlignmentLinks } from "@/lib/external-links"
import { CosmicKnowledgeBlock, FindingKnowledgebases } from "@/components/detail/VariantKnowledgebase"

function cnvRegion(cnv: any) {
  if (!cnv) return "-"
  return `${cnv.chr || cnv.CHROM}:${cnv.start ?? cnv.POS}-${cnv.end ?? cnv.INFO?.END}`
}

function cnvSize(cnv: any) {
  const size = Number(cnv?.size ?? ((cnv?.end ?? cnv?.INFO?.END) - (cnv?.start ?? cnv?.POS)))
  return Number.isFinite(size) ? `${Math.abs(size).toLocaleString()} bp` : "-"
}

function copyNumber(cnv: any) {
  return cnvCopyNumber(cnv)?.toFixed(2) ?? "-"
}

type OverlappingGene = { gene?: string; name?: string; class?: string; effect?: string; cnv_type?: string }

function structuralEvidenceMetrics(cnv: any) {
  return [
    { label: "PR", value: cnv?.PR ?? cnv?.pr ?? cnv?.INFO?.PR, monospace: true },
    { label: "SR", value: cnv?.SR ?? cnv?.sr ?? cnv?.INFO?.SR, monospace: true },
    { label: "Left region", value: cnv?.left_region || cnv?.INFO?.LEFT_REGION, monospace: true },
    { label: "Right region", value: cnv?.right_region || cnv?.INFO?.RIGHT_REGION, monospace: true },
    { label: "Callers", value: cnv?.callers || cnv?.INFO?.variant_callers },
  ]
}

export function CNVDetail() {
  const access = useCurrentUserAccess()
  const { id, varId } = useParams()
  const navigate = useNavigate()
  const location = useLocation()
  const { data: filterFlagMetadata } = useQuery({
    queryKey: ["filter-flag-metadata"],
    queryFn: () => api.get("/public/filter-flags/metadata").then(res => res.data),
    staleTime: 10 * 60 * 1000,
  })

  const endpoint = `/samples/${encodeURIComponent(id || "")}/cnvs/${encodeURIComponent(varId || "")}`
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ["cnv", id, varId],
    queryFn: ({ signal }) => api.get(`${endpoint}?include_cosmic=false`, { signal }).then(res => res.data),
  })
  const routeSample = data?.sample
  const cosmic = useQuery({
    queryKey: ["cnv-cosmic", id, varId],
    queryFn: ({ signal }) => api.get(`${endpoint}/cosmic`, { signal, errorNotice: "inline" }).then(res => res.data),
    enabled: Boolean(id && varId),
  })
  useEffect(() => {
    if (routeSample?.name && id && varId && id !== routeSample.name) {
      navigate(sampleFindingPath(routeSample, id, "cnv", varId), {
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
        title="Error loading CNV"
        message={displayError(error, "No usable response was received. Reload this view to try again.")}
        backTo={sampleDetailPath(null, id)}
      />
    )
  }

  const { cnv, sample, latest_classification } = data
  const genes: OverlappingGene[] = Array.isArray(cnv?.genes) ? cnv.genes : []
  const panelGenes = genes.filter(gene => gene.class)
  const primaryGenes = panelGenes.map(gene => gene.gene || gene.name || "")
  const region = cnvRegion(cnv)
  const type = String(cnv?.type || cnv?.cnv_type || "").toLowerCase()
  const callers = cnv?.callers || cnv?.INFO?.variant_callers
  const sampleRouteKey = sampleUrlKey(sample, id)
  const sampleHref = sampleDetailTabPath(sample, id, "cnvs")
  const previousSampleHref = typeof location.state === "object" && location.state && "from" in location.state
    ? String((location.state as { from?: string }).from || sampleHref)
    : sampleHref

  return (
    <FindingDetailShell>
      <FindingDetailHero
        backTo={previousSampleHref}
        genes={primaryGenes}
        identity={`${type ? type.toUpperCase() : "CNV"} · ${region}`}
        sampleHref={sampleHref}
        sample={sample}
        status={<StatusBadges finding={cnv} />}
        callers={
          <FindingCallerMeta>
            <CallerBadges value={callers} />
          </FindingCallerMeta>
        }
        actions={
          <VariantActionButtons
            sampleId={sampleRouteKey}
            resourceType="cnv"
            variant={cnv}
            onUpdate={() => refetch()}
          />
        }
        statLabel="Copy Number"
        statValue={<CopyNumberBadge value={type} label={copyNumber(cnv)} />}
      />

      <FindingMainGrid
        className="cnv-review"
        main={
          <>
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
              <FindingIdentityCard title="CNV Identity">
                <DetailField label="Region">{region}</DetailField>
                <DetailField label="Filter flags"><FilterFlagBadges value={cnv?.FILTER} metadata={filterFlagMetadata} analysis="cnv" callers={callers} /></DetailField>
                <DetailField label="Size" valueClassName="text-primary/80">{cnvSize(cnv)}</DetailField>
                <DetailField label="Type"><CopyNumberBadge value={type} /></DetailField>
                <DetailField label="Ratio (log2)">{cnvRatio(cnv)?.toFixed(4) ?? "-"}</DetailField>
                <DetailField label="Copy number"><CopyNumberBadge value={type} label={copyNumber(cnv)} /></DetailField>
                <DetailField label="Artefact evidence"><ArtefactFrequencyBadges finding={cnv} /></DetailField>
              </FindingIdentityCard>

              <FindingCommentComposer
                sampleId={sampleRouteKey}
                resourceType="cnv"
                resource={cnv}
                assayGroup={data.assay_group}
                diagnosis={data.diagnosis}
                queryKeys={[["cnv", id, varId]]}
              />
            </div>
            <FindingCommentLists
              sampleId={sampleRouteKey}
              resourceType="cnv"
              resource={cnv}
              queryKeys={[["cnv", id, varId]]}
              findingLabel="CNV"
              sampleComments={cnv?.comments || []}
              globalComments={data.annotations || []}
            />

            <div className="finding-support-row">
              <ExternalLinksCard
                links={[
                  ...(hasPermission(access.data, "igv:view") ? igvAlignmentLinks(data.bam_id, region, data.design_bed_paths) : []),
                  primaryGenes[0]
                    ? { label: `cBioPortal ${primaryGenes[0]}`, value: primaryGenes[0], href: cbioportalOncoprintUrl(primaryGenes[0]) }
                    : null,
                ].filter(Boolean) as any[]}
              />
              <DetailCard title="Artefact Signatures" tone="info">
                <div className="space-y-2">
                  {Object.keys(cnv || {}).filter(k => k.startsWith('AFRQ_')).map(k => (
                    <div key={k} className="flex justify-between items-center text-sm">
                      <span className="text-muted-foreground uppercase">{k.split('_')[1]}</span>
                      <span className="font-bold">{percentValue(cnv[k], 1)}</span>
                    </div>
                  ))}
                  {!Object.keys(cnv || {}).some(k => k.startsWith('AFRQ_')) && (
                    <p className="text-sm text-muted-foreground">No artefact signature fields available.</p>
                  )}
                </div>
              </DetailCard>
            </div>
          </>
        }
        aside={
          <>
            <ClassificationsCard
              latest={latest_classification}
              other={data.other_classifications || []}
              sampleId={sampleRouteKey}
              resourceType="cnv"
              resourceId={varId}
              onUpdate={() => refetch()}
            />

            <DetailCard title="Structural Evidence" tone="success">
              <DetailMetricTable metrics={structuralEvidenceMetrics(cnv)} dense />
            </DetailCard>
            <DetailCard title="Overlapping Genes" tone="info" className="xl:grow">
              <SearchableEvidenceTable key={cnv._id} rows={[...panelGenes, ...genes.filter(gene => !gene.class)]}
                searchLabel="Search overlapping genes" searchText={row => row.gene || row.name || ""}
                empty="No genes overlap this CNV."
                columns={[
                  { key: "gene", header: "Gene", render: row => <span className="inline-flex flex-wrap items-center gap-1">
                    <span className="font-semibold">{row.gene || row.name || "-"}</span>
                    {row.class && <Badge variant="success" className="type-label min-h-0 px-1 py-0 leading-tight">In panel</Badge>}
                  </span> },
                  { key: "class", header: "Class", render: row => row.class || "-" },
                  { key: "effect", header: "Effect", render: row => <CopyNumberBadge value={row.effect || row.cnv_type || type} /> },
                ]}
              />
            </DetailCard>
          </>
        }
      >
        <FindingKnowledgebases sampleVersions={sample?.database_versions}>
          {cosmic.isPending ? (
            <p role="status" className="type-body-sm text-muted-foreground">Loading COSMIC evidence…</p>
          ) : cosmic.isError ? (
            <div role="alert" className="flex items-center gap-2 type-body-sm">
              COSMIC evidence could not be loaded. {displayError(cosmic.error, "")}
              <button type="button" className="text-link underline" onClick={() => cosmic.refetch()}>Retry</button>
            </div>
          ) : <CosmicKnowledgeBlock evidence={cosmic.data} />}
        </FindingKnowledgebases>
      </FindingMainGrid>
    </FindingDetailShell>
  )
}
