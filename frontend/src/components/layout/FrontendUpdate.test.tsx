// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"
import { FrontendUpdate } from "./FrontendUpdate"

vi.mock("@/lib/runtime-config", () => ({ runtimeConfig: { scriptName: "/review" } }))

const current = "a".repeat(64)
const replacement = "b".repeat(64)

function showApp() {
  const client = new QueryClient()
  render(<QueryClientProvider client={client}><FrontendUpdate /></QueryClientProvider>)
  return client
}

describe("Frontend update", () => {
  const marker = document.createElement("meta")
  beforeEach(() => {
    marker.name = "coyote-build"
    marker.content = current
    document.head.appendChild(marker)
  })
  afterEach(() => { marker.remove() })

  it("ignores unavailable or invalid builds, then detects a deployment under the configured prefix", async () => {
    const fetch = vi.fn()
      .mockRejectedValueOnce(new Error("Offline"))
      .mockResolvedValueOnce(new Response("<html>Sign in</html>"))
      .mockResolvedValueOnce(Response.json({ build: "invalid" }))
      .mockResolvedValueOnce(Response.json({ build: current }))
      .mockResolvedValueOnce(Response.json({ build: replacement }))
    vi.stubGlobal("fetch", fetch)
    const client = showApp()
    await waitFor(() => expect(client.isFetching()).toBe(0))
    expect(fetch).toHaveBeenCalledWith("/review/build.json", expect.objectContaining({ cache: "no-store" }))
    for (let check = 0; check < 4; check++) {
      expect(screen.queryByRole("status")).not.toBeInTheDocument()
      await act(async () => { await client.refetchQueries() })
    }
    expect(await screen.findByRole("status")).toHaveTextContent(/update/i)
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument()
  })

  it("allows cancellation, blocks reload while saving and only dismisses the current update", async () => {
    let build = replacement
    vi.stubGlobal("fetch", async () => Response.json({ build }))
    const client = showApp()
    fireEvent.click(await screen.findByRole("button", { name: /reload/i }))
    const dialog = within(screen.getByRole("alertdialog"))
    let finishSave!: () => void
    const save = new Promise<void>(resolve => { finishSave = resolve })
    const mutation = client.getMutationCache().build(client, { mutationFn: () => save })
    const pending = mutation.execute(undefined)
    await waitFor(() => expect(dialog.getByRole("button", { name: "Reload" })).toBeDisabled())
    finishSave()
    await pending
    await waitFor(() => expect(dialog.getByRole("button", { name: "Reload" })).toBeEnabled())
    fireEvent.click(dialog.getByRole("button", { name: "Cancel" }))
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Later" }))
    await act(async () => { await client.refetchQueries() })
    expect(screen.queryByRole("status")).not.toBeInTheDocument()
    build = "c".repeat(64)
    await act(async () => { await client.refetchQueries() })
    expect(await screen.findByRole("status")).toBeVisible()
  })
})
