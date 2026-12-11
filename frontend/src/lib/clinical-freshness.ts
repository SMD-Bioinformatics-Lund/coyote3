// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { Query, QueryClient } from "@tanstack/react-query"

// PDF previews are keyed by the reviewed fingerprint. Saved report artifacts are immutable.
const clinicalReads = new Set([
  "samples", "sample-navigation-counts", "sample", "sample-variants", "sample-cnvs",
  "sample-fusions", "sample-translocations", "sample-coverage", "coverage-blacklisted",
  "sample-biomarkers", "sample-rna-analysis", "sample-comment-suggestion",
  "sample-configuration-preview", "variant", "cnv", "cnv-cosmic", "fusion", "translocation",
  "saved-report-library", "saved-report-context", "report-preview", "tiered-variant-search", "tiered-variant-context",
  "gene-cohort",
])

export function configureClinicalQueries(client: QueryClient) {
  for (const key of clinicalReads) {
    client.setQueryDefaults([key], { staleTime: 0, refetchOnWindowFocus: true, refetchOnReconnect: true })
  }
}

/** Refresh active, authorized reads after a commit. Never cancel a slow read to start another. */
export function subscribeClinicalQueries(client: QueryClient, source: EventTarget | null, onDegraded: (degraded: boolean) => void) {
  let stopped = false
  let online = false
  const running = new Map<Query, { dirty: boolean }>()
  const visible = () => document.visibilityState !== "hidden" && navigator.onLine
  const predicate = (query: Query) => clinicalReads.has(String(query.queryKey[0]))
    // Finalization can make a previously unavailable saved artifact readable.
    || (query.queryKey[0] === "saved-report-html" && query.state.status !== "success")

  async function refresh(query: Query) {
    const current = running.get(query)
    if (current) { current.dirty = true; return }
    const job = { dirty: true }
    running.set(query, job)
    try {
      // A commit can arrive during the very first fetch. React Query normally
      // deduplicates against it, even when that read predates the commit.
      if (query.state.fetchStatus === "fetching") await query.promise?.catch(() => undefined)
      while (job.dirty && !stopped && visible() && query.isActive()) {
        job.dirty = false
        await client.refetchQueries({ type: "active", predicate: candidate => candidate === query }, { cancelRefetch: false })
      }
    } finally { running.delete(query) }
  }

  function changed() {
    if (stopped) return
    // A later navigation must not paint an already-invalidated, unobserved page.
    client.removeQueries({ predicate: query => predicate(query) && query.getObserversCount() === 0 })
    void client.invalidateQueries({ predicate, refetchType: "none" })
    if (visible()) {
      for (const query of client.getQueryCache().findAll({ type: "active", predicate })) void refresh(query)
    }
  }

  function ready() { online = true; onDegraded(false); changed() }
  function offline() { online = false; onDegraded(true) }
  // Focus/reconnect use query defaults. On visibility return explicitly catch
  // up even if focus management was suspended while the tab was in background.
  const resume = () => { if (!document.hidden) changed() }
  const fallback = window.setInterval(() => {
    if (!online && visible()) { onDegraded(true); changed() }
  }, 5000)
  if (!source) offline()
  source?.addEventListener("clinical", changed)
  source?.addEventListener("clinical-ready", ready)
  source?.addEventListener("clinical-offline", offline)
  source?.addEventListener("error", offline)
  document.addEventListener("visibilitychange", resume)
  window.addEventListener("offline", offline)
  window.addEventListener("online", changed)
  return () => {
    stopped = true
    window.clearInterval(fallback)
    document.removeEventListener("visibilitychange", resume)
    window.removeEventListener("offline", offline)
    window.removeEventListener("online", changed)
    source?.removeEventListener("clinical", changed)
    source?.removeEventListener("clinical-ready", ready)
    source?.removeEventListener("clinical-offline", offline)
    source?.removeEventListener("error", offline)
  }
}
