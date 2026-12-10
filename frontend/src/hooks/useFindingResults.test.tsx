// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { PropsWithChildren } from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, renderHook, waitFor } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, expect, it, vi } from "vitest"
import { api } from "@/lib/api"
import { useFindingResults } from "./useFindingResults"

vi.mock("@/lib/api", () => ({ api: { get: vi.fn() } }))

beforeEach(() => { vi.mocked(api.get).mockReset() })

it("retries a failed All batch without losing rows, sort order or earlier evidence", async () => {
  const firstRows = Array.from({ length: 200 }, (_, id) => ({ id }))
  const first = { cnvs: firstRows, meta: { has_next: true }, cosmic_cancer_gene_map: { A: true } }
  const last = { cnvs: [{ id: 200 }], meta: { has_next: false }, cosmic_cancer_gene_map: { B: true } }
  const get = vi.mocked(api.get)
  get.mockResolvedValueOnce({ status: 200, data: first }).mockResolvedValueOnce({ status: 200, data: first })
    .mockRejectedValueOnce(new Error("Connection interrupted")).mockResolvedValueOnce({ status: 200, data: last })
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/?cnv_q=gain&cnv_sort=region:asc"]}>{children}</MemoryRouter>
    </QueryClientProvider>
  )
  const { result } = renderHook(() => useFindingResults("sample", "cnvs"), { wrapper })
  await waitFor(() => expect(result.current.data?.cnvs).toEqual(firstRows))
  act(() => result.current.tableProps.onPerPageChange(0))
  await waitFor(() => expect(result.current.tableProps.progressive?.hasMore).toBe(true))
  act(() => result.current.tableProps.progressive?.load())
  await waitFor(() => expect(result.current.tableProps.progressive?.failed).toBe(true))
  expect(result.current.data?.cnvs).toEqual(firstRows)
  act(() => result.current.tableProps.progressive?.load())
  await waitFor(() => expect(result.current.tableProps.progressive?.hasMore).toBe(false))
  expect(result.current.data?.cnvs).toEqual([...firstRows, ...last.cnvs])
  expect(result.current.data?.cosmic_cancer_gene_map).toEqual({ A: true, B: true })
  const requestedPages = get.mock.calls.map(([url]) => {
    const params = new URL(String(url), "http://localhost").searchParams
    expect(params.get("per_page")).toBe("200")
    expect(params.get("q")).toBe("gain")
    expect(params.get("sort")).toBe("region:asc")
    return params.get("page")
  })
  expect(requestedPages).toEqual(["1", "1", "2", "2"])
})

it("opens SNVs when a preceding visit cached the single-page response", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const payload = { display_sections_data: { snvs: [{ _id: "synthetic" }] }, meta: { has_next: false } }
  client.setQueryData(["sample-variants", "sample", 1, 200, "", "", "somatic"], payload)
  vi.mocked(api.get).mockResolvedValueOnce({ status: 200, data: payload })
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={client}><MemoryRouter>{children}</MemoryRouter></QueryClientProvider>
  )
  const { result } = renderHook(() => useFindingResults("sample", "variants", "somatic"), { wrapper })
  await waitFor(() => expect(result.current.data?.display_sections_data.snvs).toEqual(payload.display_sections_data.snvs))
})

it("keeps the active search results when a previous search finishes late", async () => {
  const get = vi.mocked(api.get)
  let finishFirst!: () => void
  const response = (gene: string) => ({
    status: 200, data: { cnvs: [{ gene }], meta: { has_next: false } },
  })
  get.mockImplementationOnce(() => new Promise(resolve => {
    finishFirst = () => resolve(response("FIRST"))
  })).mockResolvedValueOnce(response("SECOND"))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const wrapper = ({ children }: PropsWithChildren) => (
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/?cnv_q=FIRST"]}>{children}</MemoryRouter>
    </QueryClientProvider>
  )
  const { result } = renderHook(() => useFindingResults("synthetic", "cnvs"), { wrapper })
  await waitFor(() => expect(get).toHaveBeenCalledTimes(1))
  const firstSignal = get.mock.calls[0][1]?.signal
  act(() => result.current.tableProps.onSearchChange("SECOND"))
  await waitFor(() => expect(result.current.data?.cnvs).toEqual([{ gene: "SECOND" }]))
  expect(new URL(String(get.mock.calls[1][0]), "http://localhost").searchParams.get("q")).toBe("SECOND")
  expect(firstSignal?.aborted).toBe(true)
  await act(async () => { finishFirst() })
  expect(result.current.data?.cnvs).toEqual([{ gene: "SECOND" }])
})
