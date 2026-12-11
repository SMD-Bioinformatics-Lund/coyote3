// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, expect, it, vi } from "vitest"
import { api } from "@/lib/api"
import { downloadText } from "@/lib/browser-download"
import { renderWithRouter } from "@/test/render"
import { Samples } from "./Samples"

vi.mock("@/lib/api", () => ({ api: { get: vi.fn() } }))
vi.mock("@/lib/browser-download", () => ({ downloadText: vi.fn() }))

const calls: URLSearchParams[] = []
function show(layout: "classic" | "modern") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  client.setQueryData(["whoami"], { username: "analyst", roles: ["user"], ui_settings: { sample_list_layout: layout } })
  vi.mocked(api.get).mockImplementation(async path => {
    const params = new URL(path, "http://localhost").searchParams
    calls.push(params)
    const section = params.get("section")
    const result = params.get("result")
    const live = { _id: "L", name: "Live fixture", environment: "testing" }
    const done = { _id: "R", name: "Reported fixture", environment: "testing" }
    const data = {
      live_total: 45, done_total: 1, has_next_live: true,
      live_samples: result === "export" ? [{ ...live, biomarker_values: { "MSI.per": 0 } }] : section !== "reported" && result === "table" ? [live] : [],
      done_samples: (result === "export" || section !== "live" && result === "table") ? [done] : [],
    }
    return { data } as never
  })
  return renderWithRouter(<QueryClientProvider client={client}><Samples /></QueryClientProvider>,
    "/samples?assay=panel&profile_scope=all&search_str=fixture")
}

beforeEach(() => {
  calls.length = 0
  vi.clearAllMocks()
})

it("loads both independently paginated classic tables with one filtered request", async () => {
  show("classic")
  expect(await screen.findByRole("link", { name: "Live fixture" })).toBeVisible()
  expect(screen.getByRole("link", { name: "Reported fixture" })).toBeVisible()
  expect(calls).toHaveLength(1)
  expect(Object.fromEntries(calls[0])).toMatchObject({
    section: "both", result: "table", live_page: "1", done_page: "1",
    live_sort: "added:desc", reported_sort: "latest_reported:desc", assay: "panel",
  })
})

it("paginates only the visible section, counts the hidden tab and enriches CSV on demand", async () => {
  const user = userEvent.setup()
  show("modern")
  await screen.findByRole("link", { name: "Live fixture" })
  const hidden = calls.filter(p => p.get("section") === "reported")
  expect(hidden).toHaveLength(1)
  expect(hidden[0].get("result")).toBe("count")
  expect(hidden[0].has("done_page")).toBe(false)
  await user.click(screen.getByRole("button", { name: "Next" }))
  await waitFor(() => expect(calls.some(p => p.get("live_page") === "2")).toBe(true))
  expect(calls.filter(p => p.get("section") === "reported")).toHaveLength(1)
  expect(calls.some(p => p.get("result") === "export")).toBe(false)
  await user.click(await screen.findByRole("button", { name: "Export to CSV" }))
  await waitFor(() => expect(downloadText).toHaveBeenCalledOnce())
  const [csv, filename] = vi.mocked(downloadText).mock.calls[0]
  expect(filename).toBe("live_samples.csv")
  expect(csv).toContain('"MSI.per"')
  expect(csv).toContain('"0"')
  expect(csv).not.toContain("Reported fixture")
  await user.click(screen.getByRole("tab", { name: /Reported samples/ }))
  await screen.findByRole("link", { name: "Reported fixture" })
  expect(calls.some(p => p.get("section") === "reported" && p.get("result") === "table")).toBe(true)
  for (const query of calls) {
    expect(query.get("assay")).toBe("panel")
    expect(query.get("profile_scope")).toBe("all")
    expect(query.get("search_str")).toBe("fixture")
  }
})
