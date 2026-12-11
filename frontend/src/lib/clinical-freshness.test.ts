// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryObserver } from "@tanstack/react-query"
import { expect, it, vi } from "vitest"
import { configureClinicalQueries, subscribeClinicalQueries } from "./clinical-freshness"

it("refreshes the active filtered view after an older read finishes, coalescing a burst of commits", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  configureClinicalQueries(client)
  const source = new EventTarget()
  const finish: Array<(value: string) => void> = []
  const read = vi.fn(() => new Promise<string>(resolve => finish.push(resolve)))
  const observer = new QueryObserver(client, { queryKey: ["samples", "reader", "assay-A"], queryFn: read })
  const unwatch = observer.subscribe(() => {})
  const stop = subscribeClinicalQueries(client, source, vi.fn())
  const inactive = ["samples", "reader", "assay-B"]
  client.setQueryData(inactive, "unchanged page")
  const metadata = ["ui-preferences"]
  client.setQueryData(metadata, "preferences")

  try {
    source.dispatchEvent(new Event("clinical"))
    expect(read).toHaveBeenCalledTimes(1)
    finish.shift()!("old page")
    await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(2))
    for (let i = 0; i < 10; i++) source.dispatchEvent(new Event("clinical"))
    finish.shift()!("intermediate page")
    await vi.waitFor(() => expect(read).toHaveBeenCalledTimes(3))
    finish.shift()!("committed page")
    await vi.waitFor(() => expect(observer.getCurrentResult().data).toBe("committed page"))
    expect(client.getQueryData(inactive)).toBeUndefined()
    expect(client.getQueryState(metadata)?.isInvalidated).toBe(false)
    expect(read).toHaveBeenCalledTimes(3)
  } finally { stop(); unwatch(); client.clear() }
})

it("catches up on reconnect, rechecks during outages, and stays quiet while healthy or unsubscribed", async () => {
  vi.useFakeTimers()
  const client = new QueryClient()
  configureClinicalQueries(client)
  const source = new EventTarget()
  const degraded = vi.fn()
  const read = vi.fn(async () => "current")
  const observer = new QueryObserver(client, { queryKey: ["report-preview", "synthetic"], queryFn: read })
  const unwatch = observer.subscribe(() => {})
  const stop = subscribeClinicalQueries(client, source, degraded)
  try {
    await vi.advanceTimersByTimeAsync(0)
    source.dispatchEvent(new Event("clinical-ready"))
    await vi.advanceTimersByTimeAsync(12_000)
    expect(read).toHaveBeenCalledTimes(2)
    source.dispatchEvent(new Event("clinical-offline"))
    expect(degraded).toHaveBeenLastCalledWith(true)
    await vi.advanceTimersByTimeAsync(5_000)
    expect(read).toHaveBeenCalledTimes(3)
    source.dispatchEvent(new Event("clinical-ready"))
    await vi.advanceTimersByTimeAsync(12_000)
    expect(read).toHaveBeenCalledTimes(4)
    expect(degraded).toHaveBeenLastCalledWith(false)
    stop()
    source.dispatchEvent(new Event("clinical"))
    source.dispatchEvent(new Event("error"))
    await vi.advanceTimersByTimeAsync(10_000)
    expect(read).toHaveBeenCalledTimes(4)
    expect(degraded).toHaveBeenLastCalledWith(false)
  } finally { stop(); unwatch(); client.clear(); vi.useRealTimers() }
})

it("defers reads while the tab is hidden and fetches the latest finding when it becomes visible", async () => {
  const state = vi.spyOn(document, "visibilityState", "get")
  const hidden = vi.spyOn(document, "hidden", "get")
  const source = new EventTarget()
  const client = new QueryClient()
  configureClinicalQueries(client)
  let current = "first tier"
  const read = vi.fn(async () => current)
  const observer = new QueryObserver(client, { queryKey: ["variant", "sample", "finding"], queryFn: read })
  const unwatch = observer.subscribe(() => {})
  const stop = subscribeClinicalQueries(client, source, vi.fn())
  try {
    await vi.waitFor(() => expect(observer.getCurrentResult().data).toBe("first tier"))
    state.mockReturnValue("hidden")
    hidden.mockReturnValue(true)
    current = "revised tier"
    source.dispatchEvent(new Event("clinical"))
    expect(read).toHaveBeenCalledOnce()
    state.mockReturnValue("visible")
    hidden.mockReturnValue(false)
    document.dispatchEvent(new Event("visibilitychange"))
    await vi.waitFor(() => expect(observer.getCurrentResult().data).toBe("revised tier"))
    expect(read).toHaveBeenCalledTimes(2)
  } finally { stop(); unwatch(); state.mockRestore(); hidden.mockRestore(); client.clear() }
})

it("retries a saved report that was pending finalization and preserves the retrieved artifact", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const read = vi.fn<() => Promise<string>>()
    .mockRejectedValueOnce(new Error("Artifact pending"))
    .mockResolvedValue("<p>Synthetic signed report</p>")
  const source = new EventTarget()
  const observer = new QueryObserver(client, { queryKey: ["saved-report-html", "sample", "report"], queryFn: read })
  const unwatch = observer.subscribe(() => {})
  const stop = subscribeClinicalQueries(client, source, vi.fn())
  try {
    await vi.waitFor(() => expect(observer.getCurrentResult().isError).toBe(true))
    source.dispatchEvent(new Event("clinical"))
    await vi.waitFor(() => expect(observer.getCurrentResult().data).toContain("Synthetic signed report"))
    source.dispatchEvent(new Event("clinical"))
    expect(read).toHaveBeenCalledTimes(2)
  } finally { stop(); unwatch(); client.clear() }
})
