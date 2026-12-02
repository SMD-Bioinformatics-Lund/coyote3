// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { QueryClient } from "@tanstack/react-query"

export function invalidateSampleQueries(queryClient: QueryClient, sampleId: string) {
  // The workspace can be opened by name or ObjectId. Refresh both cached aliases.
  const sampleRefresh = queryClient.invalidateQueries({ queryKey: ["sample"], predicate: query => {
    const record = (query.state.data as { sample?: { name?: string; _id?: string } } | undefined)?.sample
    return query.queryKey[1] === sampleId || [record?.name, record?._id].some(id => id && encodeURIComponent(id) === sampleId)
  } })
  for (const key of [
    "sample-variants",
    "sample-cnvs",
    "sample-fusions",
    "sample-translocations",
    "sample-coverage",
    "sample-comment-suggestion",
    "report-preview",
  ]) {
    queryClient.invalidateQueries({ queryKey: [key, sampleId] })
  }
  queryClient.invalidateQueries({ queryKey: ["samples"] })
  return sampleRefresh
}
