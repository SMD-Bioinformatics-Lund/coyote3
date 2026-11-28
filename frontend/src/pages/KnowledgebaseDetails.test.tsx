// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { screen, within } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"

import { renderWithRouter } from "@/test/render"
import { KnowledgebaseDetails } from "./KnowledgebaseDetails"
import { KnowledgebaseStatus } from "@/components/knowledgebase/KnowledgebaseStatus"

const statusPayload = {
  releases: [
    {
      source: "cosmic_cancer_gene_census",
      release: "104",
      status: "active",
      records: 768,
      collections: [{ name: "cosmic_cancer_gene_census", records: 768 }],
    },
    { source: "civic", release: "2026-08", status: "active", records: 1200 },
  ],
  summary: { available_products: 2, total_records: 1968 },
}

it("distinguishes missing release counts from measured zero in the inventory and total", () => {
  const releases = [
    { source: "civic", release: "1", status: "active", records: null },
    { source: "hgnc", release: "2", status: "active", records: 0 },
  ]
  renderWithRouter(<KnowledgebaseStatus payload={{ releases }} />)
  const [, unknown, empty] = screen.getAllByRole("row")
  expect(within(unknown).getAllByRole("cell")[3]).toHaveTextContent("Count unavailable")
  expect(within(empty).getAllByRole("cell")[3]).toHaveTextContent(/^0$/)
  expect(screen.getAllByText("Count unavailable")).toHaveLength(2)
})

const censusPayload = {
  available: true,
  total_genes: 768,
  tiers: [{ name: "Tier 1", value: 592 }, { name: "Tier 2", value: 176 }],
  origins: [{ name: "Somatic only", value: 657 }],
  roles: [{ name: "Tumour suppressor", value: 193 }],
  mutation_types: [],
  molecular_genetics: [],
  hallmarks: [],
  hallmark_records: 0,
}

const statisticsPayload = {
  sources: [{ key: "oncokb", name: "OncoKB", available: true, total: 42, unit: "genes", distribution: [], metrics: [] }],
}

vi.mock("@tanstack/react-query", () => ({
  useQuery: ({ queryKey }: { queryKey: string[] }) => ({
    data: queryKey[0] === "knowledgebase-status"
      ? statusPayload
      : queryKey[0] === "knowledgebase-statistics"
        ? statisticsPayload
        : censusPayload,
    isLoading: false,
    error: null,
  }),
}))

vi.mock("@/components/knowledgebase/CancerGeneCensusChart", () => ({
  CancerGeneCensusChart: ({ data }: { data: typeof censusPayload }) => (
    <div>Census chart for {data.total_genes} genes</div>
  ),
}))
vi.mock("@/components/knowledgebase/KnowledgebaseStatisticsCharts", () => ({
  KnowledgebaseStatisticsCharts: () => <div>Knowledgebase source charts</div>,
}))

describe("Knowledgebase Details page", () => {
  it("shows grouped sources, product statistics, and available census content", async () => {
    renderWithRouter(<KnowledgebaseDetails />)

    expect(screen.getByRole("heading", { name: "Knowledgebase Details" })).toBeVisible()
    expect(screen.getByText("Knowledgebases online")).toBeVisible()
    expect(screen.getAllByRole("img", { name: "COSMIC logo" })).toHaveLength(2)
    expect(screen.getAllByRole("img", { name: "CIViC logo" })).toHaveLength(2)
    expect(screen.queryByText("COSMIC")).not.toBeInTheDocument()
    expect(screen.queryByText("CIViC")).not.toBeInTheDocument()
    expect(screen.queryByRole("link", { name: /details/i })).not.toBeInTheDocument()
    expect(screen.getByRole("heading", { name: "Cancer Gene Census" })).toBeVisible()
    expect(screen.getByRole("heading", { name: "Reference coverage" })).toBeVisible()
    expect(screen.getByRole("heading", { name: "Installed products" })).toBeVisible()
  })
})
