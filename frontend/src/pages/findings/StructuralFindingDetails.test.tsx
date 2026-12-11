// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { MemoryRouter, Route, Routes } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({ get: vi.fn(), patch: vi.fn(), post: vi.fn(), del: vi.fn() }))
vi.mock("@/lib/api", () => ({
  api: { get: mocks.get, patch: mocks.patch, post: mocks.post, delete: mocks.del },
}))

import { CNVDetail } from "./CNVDetail"
import { FusionDetail } from "./FusionDetail"
import { TranslocationDetail } from "./TranslocationDetail"

function mount(path: string, route: string, element: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Routes><Route path={route} element={element} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe("structural finding detail pages", () => {
  beforeEach(() => vi.clearAllMocks())

  it.each(["DNA_001", "DNA #100%"])("refreshes the saved CNV classification for %s", async (name) => {
    let tier = 3
    mocks.get.mockImplementation(async (path: string) => ({ data: path.endsWith("/cnvs/CNV1?include_cosmic=false") ? {
      sample: { name },
      cnv: { _id: "CNV1", chr: "7", start: 0, end: 100, ratio: 1, genes: [] },
      latest_classification: { class: tier }, annotations: [],
    } : {} }))
    mocks.patch.mockImplementation(async () => { tier = 1; return { data: {} } })
    const user = userEvent.setup()
    mount(`/samples/${encodeURIComponent(name)}/cnv/CNV1`, "/samples/:id/cnv/:varId", <CNVDetail />)
    expect(await screen.findByRole("button", { name: "Tier 3" })).toHaveAttribute("aria-pressed", "true")
    await user.click(screen.getByRole("button", { name: "Tier 1" }))
    await user.click(screen.getByRole("button", { name: "Set classification" }))
    await waitFor(() => expect(screen.getByRole("button", { name: "Tier 1" })).toHaveAttribute("aria-pressed", "true"))
    expect(mocks.patch).toHaveBeenCalledWith(`/samples/${encodeURIComponent(name)}/classifications/tier`, {
      resource_type: "cnv", resource_ids: ["CNV1"], tier: 1, apply: true,
    })
  })

  it("saves a fusion call selection using the encoded sample name", async () => {
    const name = "RNA #100%"
    mocks.get.mockImplementation(async (path: string) => ({ data: path.endsWith("/fusions/F1") ? {
      sample: { name },
      fusion: { _id: "F1", gene1: "BCR", gene2: "ABL1", calls: [
        { selected: true, caller: "ARRIBA", breakpoint1: "22:100", breakpoint2: "9:200" },
        { selected: false, caller: "STARFUSION", breakpoint1: "22:101", breakpoint2: "9:201" },
      ] }, annotations: [],
    } : {} }))
    mocks.patch.mockResolvedValue({ data: {} })
    mount(`/samples/${encodeURIComponent(name)}/fusion/F1`, "/samples/:id/fusion/:varId", <FusionDetail />)
    await userEvent.setup().click(await screen.findByRole("button", { name: "Pick" }))
    await waitFor(() => expect(mocks.patch).toHaveBeenCalledWith("/samples/RNA%20%23100%25/fusions/F1/selection/2/2"))
  })

  it.each([
    { calls: [], reason: "Missing fusion evidence" },
    { calls: [{ selected: false, caller: "ARRIBA", breakpoint1: "22:100", breakpoint2: "9:200" }], reason: "Select a fusion call" },
  ])("explains unavailable classification on fusion detail: $reason", async ({ calls, reason }) => {
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "RNA_001" },
      fusion: { _id: "F1", gene1: "BCR", gene2: "ABL1", calls },
      annotations: [], latest_classification: { class: 999 },
    } })
    mount("/samples/RNA_001/fusion/F1", "/samples/:id/fusion/:varId", <FusionDetail />)
    expect(await screen.findByText(reason)).toBeVisible()
    expect(screen.queryByRole("button", { name: "Tier 1" })).not.toBeInTheDocument()
  })

  it("renders CNV identity, copy-number evidence, overlapping genes, and status", async () => {
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "DNA_001" },
      assay_group: "solid",
      diagnosis: "colon",
      cnv: {
        _id: "CNV1", chr: "7", start: 100, end: 1100, type: "gain", ratio: 1,
        callers: ["CNVKIT", "MANTA"], fp: true, interesting: true,
        PR: [20, 8], SR: [10, 4], AFRQ_PON: 0.12, ACOUNT_PON: 17,
        genes: [
          { gene: "EGFR", class: "panel", effect: "gain" },
          { gene: "LANCL2", effect: "overlap" },
          ...Array.from({ length: 10 }, (_, index) => ({ gene: `SYNTHETIC${index}` })),
        ],
      },
      annotations: [],
      latest_classification: { class: 2 },
    } })

    mount("/samples/DNA_001/cnv/CNV1", "/samples/:id/cnv/:varId", <CNVDetail />)

    expect(await screen.findByRole("link", { name: "EGFR" })).toBeVisible()
    expect(screen.getByText("GAIN · 7:100-1100")).toBeVisible()
    expect(screen.getAllByText("4.00").length).toBeGreaterThan(0)
    expect(screen.getByLabelText("False positive")).toBeVisible()
    expect(screen.getByLabelText("PON artefact frequency 12.0 percent")).toBeVisible()
    const genes = within(screen.getByRole("heading", { name: "Overlapping Genes" }).closest("section")!)
    expect(within(genes.getByText("EGFR").closest("tr")!).getByText("In panel")).toBeVisible()
    expect(within(genes.getByText("LANCL2").closest("tr")!).queryByText("In panel")).toBeNull()
    expect(genes.queryByText("SYNTHETIC9")).toBeNull()
    await userEvent.type(genes.getByRole("textbox"), "synthetic9")
    expect(genes.getByText("SYNTHETIC9")).toBeVisible()
    expect(screen.getByText("CNVKIT")).toBeVisible()
    expect(mocks.get).toHaveBeenCalledWith("/samples/DNA_001/cnvs/CNV1?include_cosmic=false", expect.anything())
  })

  it("keeps CNV review available while COSMIC is pending or unavailable", async () => {
    let finishContext!: (data: unknown) => void
    let failEvidence!: (error: Error) => void
    mocks.get.mockImplementation(async (path: string) => {
      if (path.endsWith("/cosmic")) return new Promise((_resolve, reject) => { failEvidence = reject })
      if (path.includes("?include_cosmic=false")) return new Promise(resolve => { finishContext = resolve })
      return { data: {} }
    })
    mount("/samples/DNA_001/cnv/CNV1", "/samples/:id/cnv/:varId", <CNVDetail />)
    await waitFor(() => expect(mocks.get).toHaveBeenCalledWith("/samples/DNA_001/cnvs/CNV1/cosmic", expect.anything()))
    finishContext({ data: { sample: { name: "DNA_001" }, cnv: { _id: "CNV1", chr: "7", start: 10, end: 100, type: "AMP" } } })
    expect(await screen.findByText("Loading COSMIC evidence…")).toBeVisible()
    expect(screen.getAllByText("amp")[0].closest(".badge-cnv-gain")).toBeTruthy()
    expect(screen.getByText("CNV Identity")).toBeVisible()
    failEvidence(new Error("Unavailable"))
    expect(await screen.findByRole("button", { name: "Retry" })).toBeVisible()
    expect(screen.getByText("CNV Identity")).toBeVisible()
  })

  it("preserves zero-based CNV coordinates and does not invent a missing log2 ratio", async () => {
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "DNA_001" },
      cnv: { _id: "CNV1", chr: "7", start: 0, end: 100, type: "gain", ratio: null, log2: null, genes: [] },
      annotations: [],
    } })
    mount("/samples/DNA_001/cnv/CNV1", "/samples/:id/cnv/:varId", <CNVDetail />)
    expect(await screen.findByText("GAIN · 7:0-100")).toBeVisible()
    expect(screen.getByText("100 bp")).toBeVisible()
    expect(screen.queryByText("0.0000")).not.toBeInTheDocument()
    expect(screen.queryAllByText("2.00")).toHaveLength(0)
  })

  it("renders a selected fusion call and all caller alternatives", async () => {
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "RNA_001", asp_category: "rna", case_id: "RNA-CASE", case: { purity: 0.75 } }, assay_group: "fusion", diagnosis: "base",
      fusion: {
        _id: "F1", genes: ["BCR", "ABL1"], gene1: "BCR", gene2: "ABL1", callers: ["ARRIBA", "STARFUSION"],
        calls: [
          { selected: true, caller: "ARRIBA", breakpoint1: "22:100", breakpoint2: "9:200", spanpairs: 12, spanreads: 7, longestanchor: 0, effect: "in-frame" },
          { selected: false, caller: "STARFUSION", breakpoint1: "22:101", breakpoint2: "9:201", spanpairs: 10, spanreads: 6 },
        ],
      },
      annotations: [], latest_classification: { class: 1 },
    } })

    mount("/samples/RNA_001/fusion/F1", "/samples/:id/fusion/:varId", <FusionDetail />)

    expect(await screen.findByRole("heading", { name: /^BCR::ABL1/ })).toBeVisible()
    expect(screen.getAllByText(/22:100 \| 9:200/).length).toBeGreaterThanOrEqual(2)
    expect(screen.getAllByText("arriba").length).toBeGreaterThanOrEqual(2)
    expect(screen.getAllByText("starfusion").length).toBeGreaterThanOrEqual(2)
    expect(screen.getByRole("button", { name: "Pick" })).toBeEnabled()
    const identity = within(screen.getByText("Fusion Identity").closest("section")!)
    expect(identity.getByText("12")).toBeVisible()
    expect(identity.getByText("7")).toBeVisible()
    expect(identity.getByText("0")).toBeVisible()
    expect(screen.queryByRole("heading", { name: "Read Support" })).not.toBeInTheDocument()
    expect(screen.getByText("RNA-CASE")).toBeVisible()
    expect(screen.getByText("Purity:").parentElement).toHaveTextContent("75%")
    expect(mocks.get).not.toHaveBeenCalledWith("/samples/RNA_001/biomarkers")
    expect(mocks.get).toHaveBeenCalledWith("/samples/RNA_001/fusions/F1", expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each(["", "   ", false, true, 1024])("does not invent a CNV copy number from %j", async (ratio) => {
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "DNA_001" },
      cnv: { _id: "CNV1", chr: "7", start: 0, end: 100, ratio, genes: [] },
      annotations: [],
    } })
    mount("/samples/DNA_001/cnv/CNV1", "/samples/:id/cnv/:varId", <CNVDetail />)
    const label = await screen.findByText("Copy number", { exact: true })
    expect(within(label.parentElement!).getByText("-", { exact: true })).toBeVisible()
    expect(screen.queryByText("Infinity")).not.toBeInTheDocument()
  })

  it("preserves explicit zero read counts instead of replacing them with alternate fields", async () => {
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "DNA_001" },
      cnv: { _id: "CNV1", chr: "7", start: 0, end: 100, ratio: 0, genes: [], PR: 0, SR: 0,
        INFO: { PR: 17, SR: 19 } },
      annotations: [],
    } })
    mount("/samples/DNA_001/cnv/CNV1", "/samples/:id/cnv/:varId", <CNVDetail />)
    expect((await screen.findAllByText("2.00")).length).toBeGreaterThan(0)
    expect(screen.queryByText("17", { exact: true })).not.toBeInTheDocument()
    expect(screen.queryByText("19", { exact: true })).not.toBeInTheDocument()
    const evidence = screen.getByText("PR", { exact: true }).closest("tr")!
    expect(within(evidence).getByText("0", { exact: true })).toBeVisible()
  })

  it.each([false, true])("renders translocation annotations and sample read support (string counts: %s)", async (stringCounts) => {
    const annotation = {
      Gene_Name: "KMT2A", Feature_ID: "ENST00000534358", HGVS_p: "p.Gly1Val",
      HGVS_c: "c.1G>T", Annotation: "transcript_ablation", Rank: "1/10", BioType: "protein_coding",
    }
    mocks.get.mockResolvedValue({ data: {
      sample: { name: "DNA_002" }, assay_group: "hematology", diagnosis: "hem",
      translocation: {
        _id: "T1", CHROM: "11", POS: 118307000, ALT: "N[4:12345[", QUAL: 80,
        INFO: { SVTYPE: "BND", variant_callers: ["MANTA"], ANN: [annotation], UNIQUE_READS: 22 },
        GT: [{ type: "case", PR: stringCounts ? "100,20" : [100, 20], SR: stringCounts ? "50,15" : [50, 15] }],
      },
      annotations: [], latest_classification: { class: 2 },
      snpeff_conseq_translations: { transcript_ablation: { display_name: "Transcript ablation" } },
    } })

    mount("/samples/DNA_002/translocation/T1", "/samples/:id/translocation/:varId", <TranslocationDetail />)

    expect(await screen.findByText("Translocation Identity")).toBeVisible()
    expect(screen.getAllByText("KMT2A").length).toBeGreaterThan(0)
    expect(screen.getAllByText("ENST00000534358").length).toBeGreaterThan(0)
    expect(screen.getAllByText("Transcript ablation").length).toBeGreaterThan(0)
    expect(screen.getByText(stringCounts ? "100,20" : "100/20")).toBeVisible()
    expect(screen.getByText(stringCounts ? "50,15" : "50/15")).toBeVisible()
    const identity = within(screen.getByText("Translocation Identity").closest("section")!)
    expect(identity.getByText(stringCounts ? "100,20" : "100/20")).toBeVisible()
    expect(identity.getByText(stringCounts ? "50,15" : "50/15")).toBeVisible()
    expect(identity.getByText("16.7%")).toBeVisible()
    expect(identity.getByText("23.1%")).toBeVisible()
    expect(screen.queryByText("Sample Read Evidence")).not.toBeInTheDocument()
    expect(mocks.get).toHaveBeenCalledWith("/samples/DNA_002/translocations/T1", expect.objectContaining({ signal: expect.any(AbortSignal) }))
  })

  it.each([
    ["CNV", "/samples/DNA_001/cnv/missing", "/samples/:id/cnv/:varId", <CNVDetail key="cnv" />, "Error loading CNV"],
    ["fusion", "/samples/RNA_001/fusion/missing", "/samples/:id/fusion/:varId", <FusionDetail key="fusion" />, "Error loading fusion"],
    ["translocation", "/samples/DNA_001/translocation/missing", "/samples/:id/translocation/:varId", <TranslocationDetail key="translocation" />, "Error loading translocation"],
  ])("shows a recoverable %s error state", async (_name, path, route, element, title) => {
    mocks.get.mockRejectedValue(new Error("Finding unavailable"))
    mount(path, route, element)

    expect(await screen.findByRole("heading", { name: title })).toBeVisible()
    expect(screen.getByText("Finding unavailable")).toBeVisible()
    expect(screen.getByRole("link", { name: "Back to Sample" })).toBeVisible()
  })
})
