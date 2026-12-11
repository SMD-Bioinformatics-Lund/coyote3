// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { useMemo } from "react"
import { useInfiniteQuery } from "@tanstack/react-query"
import { api } from "@/lib/api"
import { FINDING_BATCH_SIZE } from "@/lib/defaults"
import { CLINICAL_TABLE_CACHE_MS, useClinicalTableState } from "./useClinicalTableState"

type Kind = "variants" | "cnvs" | "fusions" | "translocations"
const prefixes = { variants: "snv", cnvs: "cnv", fusions: "fusion", translocations: "transloc" }

/** Append rows and their page-specific evidence dictionaries in server sort order. */
function combinePages(kind: Kind, pages: Record<string, any>[]) {
  if (pages.length < 2) return pages[0]
  const combined = { ...pages[0] }
  const rows = pages.flatMap(page => (kind === "variants" ? page.display_sections_data?.snvs : page[kind]) ?? [])
  if (kind === "variants") combined.display_sections_data = { ...combined.display_sections_data, snvs: rows }
  else combined[kind] = rows
  for (const key of ["oncokb_gene_map", "oncokb_actionable_gene_map", "clinpgx_gene_map", "cosmic_cancer_gene_map", "vep_conseq_translations", "snpeff_conseq_translations"]) {
    if (pages.some(page => page[key])) combined[key] = Object.assign({}, ...pages.map(page => page[key]))
  }
  return combined
}

export function useFindingResults(sampleId: string, kind: Kind, intent?: "somatic" | "germline") {
  const tab = kind === "variants" ? (intent === "germline" ? "germline-snvs" : "snvs") : kind
  const state = useClinicalTableState({
    prefix: intent ? `snv-${intent}` : prefixes[kind], tab, defaultPerPage: 0, maxPerPage: FINDING_BATCH_SIZE,
  })
  const { page, perPage, debouncedSearchText, sortParam } = state
  const searchReady = state.searchText.trim() === debouncedSearchText
  const all = perPage === 0
  const start = all ? 1 : page
  const query = useInfiniteQuery({
    queryKey: [`sample-${kind}`, sampleId, "pages", start, perPage, debouncedSearchText, sortParam, intent],
    initialPageParam: start,
    enabled: searchReady,
    meta: { backgroundIndicator: false },
    queryFn: async ({ pageParam, signal }) => {
      const params = new URLSearchParams({ page: String(pageParam), per_page: String(perPage || FINDING_BATCH_SIZE) })
      if (debouncedSearchText) params.set("q", debouncedSearchText)
      if (sortParam) params.set("sort", sortParam)
      if (intent) params.set("intent", intent)
      const endpoint = kind === "variants" ? "small-variants" : kind
      return (await api.get(`/samples/${sampleId}/${endpoint}?${params}`, { signal, errorNotice: pageParam > start && all ? "inline" : "toast" })).data
    },
    getNextPageParam: (last, _pages, previousPage) => all && last.meta?.has_next ? previousPage + 1 : undefined,
    staleTime: 0,
    gcTime: CLINICAL_TABLE_CACHE_MS,
  })
  const data = useMemo(() => query.data && combinePages(kind, query.data.pages), [kind, query.data])
  return { ...state, data, error: searchReady && !query.isFetchNextPageError ? query.error : null,
    tableProps: {
      ...state.tableProps,
      loading: !searchReady || query.isPending,
      findingPageSizes: true,
      emptyMessage: "No findings match the current filters.",
      progressive: all ? {
        hasMore: query.hasNextPage, busy: query.isFetching, failed: query.isFetchNextPageError,
        errorMessage: query.isFetchNextPageError ? displayError(query.error, "Unable to load more findings.") : undefined,
        load: () => { void query.fetchNextPage({ cancelRefetch: false }) },
      } : undefined,
    },
  }
}
