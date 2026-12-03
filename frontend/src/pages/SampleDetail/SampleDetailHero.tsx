// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { ReactNode } from "react"
import { DetailHero } from "@/components/detail/FindingDetailLayout"
import { SampleMetricBadges } from "@/components/detail/SampleMetricBadges"
import { TimeDisplay } from "@/components/ui/time-display"
import { Badge } from "@/components/ui/badge"
import { sampleReported } from "@/lib/sample-shape"

function StatusBadge({
  children,
  tone,
  appearanceClassName,
}: {
  children: ReactNode
  tone: "info" | "success" | "warning" | "danger" | "neutral"
  appearanceClassName?: string
}) {
  return <Badge variant={appearanceClassName ? "outline" : tone} className={appearanceClassName}>{children}</Badge>
}

function ingestStatusTone(status: string): "success" | "danger" | "neutral" {
  if (status === "ready") return "success"
  if (["failed", "error", "partial"].includes(status)) return "danger"
  return "neutral"
}

export function SampleDetailHero({ sample, context }: { sample: any; context: any }) {
  const status = String(sample?.ingest_status || "").toLowerCase()
  const caseId = sample?.case_id || sample?.case?.id
  const controlId = sample?.control_id || sample?.control?.id
  return (
    <DetailHero
      backTo="/samples"
      density="compact"
      eyebrow={[sample?.asp_id, sample?.diagnosis_id, sample?.environment].filter(Boolean).join(" • ")}
      title={sample?.name || sample?.case_id || sample?._id || "Sample"}
      chips={<SampleMetricBadges sample={sample} analyses={context?.analysis_sections}
        biomarkers={context?.display_sections_data?.biomarkers ?? context?.biomarkers} />}
      actions={
        <div className="flex min-w-0 max-w-full flex-col items-start gap-1.5 md:items-end">
          {(caseId || controlId) && (
            <dl className="grid max-w-full grid-cols-[auto_minmax(0,1fr)] items-baseline gap-x-2 gap-y-1">
              {caseId && <>
                <dt className="type-label text-muted-foreground">Case</dt>
                <dd className="type-body font-semibold text-foreground [overflow-wrap:anywhere]">{caseId}</dd>
              </>}
              {controlId && <>
                <dt className="type-label text-muted-foreground">Control</dt>
                <dd className="type-body font-semibold text-foreground [overflow-wrap:anywhere]">{controlId}</dd>
              </>}
            </dl>
          )}
          {sample?.time_added && (
            <p className="type-meta flex items-center gap-1.5 text-muted-foreground">
              Added <TimeDisplay value={sample.time_added} mode="full" />
            </p>
          )}

          <div className="flex flex-wrap items-center gap-1.5 md:justify-end">
            <StatusBadge tone={sample?.paired ? "success" : "warning"} appearanceClassName={sample?.paired ? "badge-paired" : "badge-unpaired"}>
              {sample?.paired ? "Paired" : "Unpaired"}
            </StatusBadge>

            {sample?.ingest_status && (
              <StatusBadge tone={ingestStatusTone(status)}>
                {sample.ingest_status}
              </StatusBadge>
            )}

            {sample?.archived && (
              <StatusBadge tone="danger" appearanceClassName="badge-archived">Archived</StatusBadge>
            )}

            <StatusBadge tone={sampleReported(sample) ? "info" : "warning"} appearanceClassName={sampleReported(sample) ? "badge-reported" : "badge-unreported"}>
              {sampleReported(sample) ? "Reported" : "Unreported"}
            </StatusBadge>
            {sample?.legacy === true && (
              <StatusBadge tone="neutral">
                {sample.legacy_source ? `Migrated from ${sample.legacy_source}` : "Migrated"}
              </StatusBadge>
            )}
          </div>
        </div>
      }
    />
  )
}
