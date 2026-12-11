// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useQuery } from "@tanstack/react-query"
import { api } from "@/lib/api"

type AssessmentValue = "HIGH" | "MODERATE" | "LOW"
type Assessment = { value: AssessmentValue | null; revision: number; assessed_by: string; assessed_at: string }
export type Measurement = {
  clinical_assessment?: Assessment | null
  sum?: number; tai?: number; hrd?: number; lst?: number
  per?: number; som?: number; tot?: number; value?: number; unit?: string
}
export type BiomarkerRecord = { _id: string; name: string } & Partial<Record<"HRD" | "MSIS" | "MSIP" | "TMB", Measurement>>
export type SampleBiomarkerPayload = { biomarkers: BiomarkerRecord[]; analysis_types: string[] }

export function useSampleBiomarkers(sampleId: string) {
  return useQuery({
    queryKey: ["sample-biomarkers", sampleId],
    queryFn: ({ signal }) => api.get<SampleBiomarkerPayload>(`/samples/${encodeURIComponent(sampleId)}/biomarkers`, { signal }).then(({ data }) => data),
    enabled: Boolean(sampleId),
    retry: false,
  })
}
