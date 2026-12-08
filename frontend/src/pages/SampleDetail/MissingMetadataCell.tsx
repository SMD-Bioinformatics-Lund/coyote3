// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { useState, type ReactNode } from "react"
import { useMutation, useQueryClient } from "@tanstack/react-query"
import { api, ApiClientError } from "@/lib/api"
import { icon } from "@/lib/assets"
import { Button } from "@/components/ui/button"
import type { SampleMetadataCompletion } from "@/lib/generated/types.gen"
import { invalidateSampleQueries } from "./sample-queries"

type Props = {
  sampleId: string
  version: number
  mayEdit: boolean
  section: SampleMetadataCompletion["section"]
  field: SampleMetadataCompletion["field"]
  label: string
  value: unknown
  children?: ReactNode
}

export function MissingMetadataCell({ sampleId, version, mayEdit, section, field, label, value, children }: Props) {
  const [revision, edit] = useState<number | null>(null)
  const [input, setInput] = useState("")
  const queryClient = useQueryClient()
  const name = section === "sample" ? label : `${section === "case" ? "Case" : "Control"} ${label}`
  const save = useMutation({
    mutationFn: () => {
      const typed = field === "ffpe" ? input === "true"
        : field === "reads" ? Number(input)
        : field === "purity" ? Number(input) / 100
        : field === "sequencing_run" ? input.split("\n").map(run => run.trim()).filter(Boolean)
        : input.trim()
      return api.patch(`/samples/${sampleId}/metadata`, { section, field, value: typed, expected_version: revision }, { errorNotice: "inline" })
    },
    onSuccess: () => { edit(null); invalidateSampleQueries(queryClient, sampleId) },
    onError: (error) => {
      if ((error as ApiClientError).status === 409) invalidateSampleQueries(queryClient, sampleId)
    },
  })
  const missing = value == null || (typeof value === "string" && !value.trim()) || (Array.isArray(value) && !value.length)
  if (!missing || !mayEdit || !version) return <>{children ?? "-"}</>
  if (revision === null) return <span className="inline-flex items-center gap-1">
    {children ?? "-"}
    <Button size="icon" variant="ghost" className="size-6" aria-label={`Edit ${name}`} title={`Edit ${name}`}
      onClick={() => { setInput(""); save.reset(); edit(version) }}><icon.pencilLine className="size-3.5" /></Button>
  </span>
  const common = { autoFocus: true, required: true, "aria-label": name, value: input, disabled: save.isPending,
    className: "w-full min-w-0 rounded border border-input bg-background px-1.5 py-1 text-sm" }
  return <form className="min-w-0 grow space-y-1" onSubmit={event => {
    event.preventDefault()
    if (input.trim() && !save.isPending) save.mutate()
  }}>
    {field === "ffpe" ? <select {...common} onChange={event => setInput(event.target.value)}>
      <option value="">Select…</option><option value="true">Yes</option><option value="false">No</option>
    </select> : field === "sequencing_run" ? <textarea {...common} placeholder="One run per line" onChange={event => setInput(event.target.value)} />
    : <input {...common} type={field === "reads" || field === "purity" ? "number" : "text"}
      min={0} max={field === "purity" ? 100 : undefined} step={field === "purity" ? "any" : 1}
      placeholder={field === "purity" ? "0–100%" : undefined} onChange={event => setInput(event.target.value)} />}
    {save.isError && <p role="alert" className="text-xs text-fail">{displayError(save.error, "The operation failed.")}</p>}
    <div className="flex flex-wrap gap-1">
      <Button type="submit" size="xs" disabled={save.isPending || !input.trim()}>Save</Button>
      <Button type="button" size="xs" variant="ghost" disabled={save.isPending} onClick={() => edit(null)}>Cancel</Button>
    </div>
  </form>
}
