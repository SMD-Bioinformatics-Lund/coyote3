// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react"
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { api } from "@/lib/api"
import { logo } from "@/lib/assets"
import { VariantDetail } from "./VariantDetail"

vi.mock("@/lib/api", () => ({
  api: { get: vi.fn(), patch: vi.fn() },
}))

vi.mock("@/lib/notifications", () => ({ notifyActionError: vi.fn() }))

vi.mock("@/components/comments/CommentsPanel", () => ({
  CommentsPanel: ({ title, onUseAsDraft }: { title: string; onUseAsDraft?: (text: string) => void }) => (
    <section>
      <h3>{title}</h3>
      {onUseAsDraft ? <button onClick={() => onUseAsDraft("Existing annotation")}>Use annotation</button> : null}
    </section>
  ),
}))

vi.mock("@/components/detail/VariantActionButtons", () => ({
  VariantActionButtons: ({ sampleId }: { sampleId: string }) => <div>Actions for {sampleId}</div>,
}))

vi.mock("@/components/detail/FindingDetailCards", () => ({
  ClassificationsCard: ({ latest }: { latest?: { class?: number } }) => (
    <div>Latest tier {latest?.class ?? "none"}</div>
  ),
}))

vi.mock("@/components/knowledgebase/OncoKbGeneBadge", () => ({
  GeneWithOncoKbBadge: ({ displayGene, gene }: { displayGene?: string; gene?: string }) => (
    <span>{displayGene || gene || "-"}</span>
  ),
}))

const detailPayload = {
  sample: { name: "CASE_001", assay: "hema_gmsv1", diagnosis: "hem" },
  assay_group: "hematology",
  diagnosis: "hem",
  latest_classification: { class: 2 },
  variant: {
    _id: "variant-1",
    CHROM: "17",
    POS: 76736896,
    REF: "T",
    ALT: ["C"],
    FILTER: ["PASS"],
    variant_class: "SNV",
    callers: ["freebayes"],
    hotspots: [{ lu: ["HS1", "COSV51794834", "COSV66102297"] }],
    GT: [
      { type: "case", sample: "CASE_001", GT: "0/1", AF: 0.123, VD: 123, DP: 1000 },
      { type: "control", sample: "CONTROL_001", GT: "0/0", AF: 0, VD: 0, DP: 200 },
    ],
    INFO: {
      selected_CSQ: {
        SYMBOL: "SRSF2",
        HGNC_ID: "HGNC:10783",
        Feature: "NM_003016.4",
        HGVSc: "NM_003016.4:c.265A>G",
        HGVSp: "p.Met89Val",
        Consequence: ["missense_variant"],
        IMPACT: "MODERATE",
        EXON: "1/2",
      },
    },
  },
  transcripts: [
    {
      Feature: "NM_003016.4",
      SYMBOL: "SRSF2",
      EXON: "1/2",
      transcript_tags: ["ncbi_mane_plus_clinical"],
    },
    {
      Feature: "ENST00000359995",
      SYMBOL: "SRSF2",
      HGVSc: "ENST00000359995:c.265A>G",
      HGVSp: "p.Met89Val",
      Consequence: ["missense_variant"],
      IMPACT: "MODERATE",
      transcript_tags: ["ensembl_mane_select"],
      is_canonical: true,
      canonical_source: "vep_canonical",
      tier: 3,
    },
  ],
  annotations: [],
  other_classifications: [],
  in_other_samples: [
    {
      sample_name: "OTHER_CASE",
      assay: "hema_gmsv1",
      assay_group: "hematology",
      diagnosis: "hem",
      vaf: 0.085,
      tier: 2,
    },
    { sample_name: "UNTIERED_CASE", assay_group: "solid", vaf: 0, tier: null },
  ],
  pon: { freebayes: { NUM: "2/5", VAFS: "0,0.2,0" } },
  civic: [{
    variant: "SRSF2 M89V",
    variant_types: ["Missense Mutation"],
    civic_actionability_score: 7,
    variant_civic_url: "https://civicdb.org/links/variants/1",
  }],
  civic_gene: {
    name: "SRSF2",
    entrez_id: 6427,
    last_review_date: "2026-01-01",
    gene_civic_url: "https://civicdb.org/links/genes/1",
  },
  brca_exchange: {
    enigma_clinsig: "Pathogenic",
    enigma_clinsig_refs: "ENIGMA",
    enigma_clinsig_comment: "Reviewed evidence",
    chr38: "17",
    pos38: 76736896,
    ref38: "T",
    alt38: "C",
  },
  iarc_tp53: null,
  expression: {
    NM_003016: { bone_marrow: 10.4, blood: 4.2 },
  },
  oncokb_gene: { oncokb_annotated: true, gene_type: "ONCOGENE" },
  clinpgx_gene: { pharmgkb_accession_id: "PA35699", is_vip: true },
  vep_conseq_translations: {
    missense_variant: { display_name: "missense", description: "A protein-changing substitution." },
  },
}

function CurrentPath() {
  return <output data-testid="path">{useLocation().pathname}</output>
}

function renderDetail(path = "/samples/legacy-id/variant/variant-1") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: 0 }, mutations: { retry: false } },
  })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[{ pathname: path, state: { from: "/samples/CASE_001/snvs" } }]}>
        <CurrentPath />
        <Routes>
          <Route path="/samples/:id/variant/:varId" element={<VariantDetail />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe("VariantDetail", () => {
  it("encodes decoded route identifiers before requesting finding data", async () => {
    vi.mocked(api.get).mockImplementation(() => new Promise(() => undefined) as never)
    renderDetail("/samples/CASE%20%231/variant/variant%3F1")
    await waitFor(() => expect(api.get).toHaveBeenCalledWith("/samples/CASE%20%231/small-variants/variant%3F1"))
  })
  beforeEach(() => {
    vi.mocked(api.get).mockReset()
    vi.mocked(api.patch).mockReset()
  })

  it("shows a loading state while the finding request is pending", () => {
    vi.mocked(api.get).mockImplementation(() => new Promise(() => undefined) as never)
    renderDetail()
    expect(screen.getByRole("status", { name: "Loading finding" })).toBeVisible()
  })

  it("shows the backend error and a sample return link", async () => {
    vi.mocked(api.get).mockRejectedValue(new Error("Variant was not found"))
    renderDetail()
    expect(await screen.findByText("Error loading variant")).toBeVisible()
    expect(screen.getByText("Variant was not found")).toBeVisible()
  })

  it("renders clinical identity and normalizes an object-id route to the sample name", async () => {
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url === "/public/filter-flags/metadata") return { data: {} } as never
      return { data: detailPayload } as never
    })
    renderDetail()

    await waitFor(() => expect(screen.getByTestId("path")).toHaveTextContent("/samples/CASE_001/variant/variant-1"))
    expect((await screen.findAllByRole("link", { name: "SRSF2" }))[0]).toBeVisible()
    expect(screen.getAllByText("p.Met89Val").length).toBeGreaterThan(0)
    expect(screen.getAllByText("SRSF2").length).toBeGreaterThan(0)
    expect(screen.getAllByText("17:76736896 T>C").length).toBeGreaterThanOrEqual(1)
    expect(screen.getByText("Latest tier 2")).toBeVisible()
    const identity = within(screen.getByText("Variant Identity").closest("section")!)
    expect(identity.getByText("VAF").parentElement).toHaveTextContent("12.3%")
    expect(identity.getByText("Exon").parentElement).toHaveTextContent("1/2")
    expect(identity.getByText("Intron").parentElement).toHaveTextContent("-")
    expect(identity.getByText("12.3% (123 / 1000)")).toBeVisible()
    expect(identity.getByText("0.0% (0 / 200)")).toBeVisible()
    const genotype = within(screen.getByText("Sample Genotype").closest("section")!)
    expect(genotype.getByText("0/1")).toBeVisible()
    expect(genotype.getByText("0/0")).toBeVisible()
    expect(genotype.queryByText("VAF")).not.toBeInTheDocument()
    expect(genotype.queryByText("Alt / depth")).not.toBeInTheDocument()
    expect(screen.getByText("Actions for CASE_001")).toBeVisible()
    expect(screen.getByLabelText("Known hotspot")).toBeVisible()
    const otherSampleRow = screen.getByText("OTHER_CASE").closest("tr")!
    const otherSamplesTable = otherSampleRow.closest("table")!
    expect(otherSampleRow).toBeVisible()
    expect(within(otherSamplesTable).getByRole("columnheader", { name: "Assay group" })).toBeVisible()
    expect(within(otherSamplesTable).getByRole("columnheader", { name: "VAF" })).toBeVisible()
    expect(screen.getByText("hematology")).toBeVisible()
    expect(within(otherSampleRow).getByText("8.5%")).toBeVisible()
    expect(within(otherSampleRow).getByText("2")).toBeVisible()
    const untiered = within(screen.getByText("UNTIERED_CASE").closest("tr")!)
    expect(untiered.getByRole("cell", { name: "-" })).toBeVisible()
    expect(untiered.getByText("0.0%")).toBeVisible()
    const primaryRow = within(screen.getByText("Primary").closest("tr")!)
    expect(primaryRow.getByLabelText("RefSeq MANE Plus Clinical")).toBeVisible()
    expect(primaryRow.queryByRole("button", { name: "Use transcript" })).toBeNull()
    expect(within(screen.getByText("ENST00000359995").closest("tr")!).getByLabelText("Ensembl MANE Select")).toBeVisible()
    const pon = within(screen.getByText("Panel Of Normals Evidence").closest("section")!)
    expect(pon.getByRole("columnheader", { name: "Latest 20 frequencies (%)" })).toBeVisible()
    const observations = within(pon.getByText("20.0").closest("td")!)
    expect(observations.getAllByText("0.0")).toHaveLength(2)
    expect(pon.getByText("2/5 (40.0)")).toBeVisible()
    expect(within(screen.getByText("ENST00000359995").closest("tr")!).getByText("3")).toBeVisible()
    expect(screen.queryByText("hema_gmsv1")).not.toBeInTheDocument()
    expect(screen.getByRole("img", { name: "CIViC logo" })).toBeVisible()
    expect(screen.getByRole("img", { name: "BRCA Exchange logo" })).toBeVisible()
    expect(screen.getByText("IARC TP53")).toBeVisible()
    expect(screen.getByText("HPA expression")).toBeVisible()
    expect(screen.getByRole("img", { name: "CIViC logo" })).toHaveAttribute("src", logo.civic.src)
    expect(screen.getByRole("img", { name: "BRCA Exchange logo" })).toHaveAttribute("src", logo.brcaExchange.src)
    expect(screen.getAllByRole("img", { name: "OncoKB logo" })).toHaveLength(3)
    expect(screen.getByRole("img", { name: "ClinPGx logo" })).toHaveAttribute("src", logo.clinpgx.src)
    expect(screen.getByText("SRSF2 M89V")).toBeVisible()
    expect(screen.getByText("bone_marrow")).toBeVisible()
  })

  it("persists a selected alternate transcript and refreshes the detail", async () => {
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url === "/public/filter-flags/metadata") return { data: {} } as never
      return { data: detailPayload } as never
    })
    vi.mocked(api.patch).mockResolvedValue({ data: { ok: true } } as never)
    renderDetail("/samples/CASE_001/variant/variant-1")

    const selectButton = await screen.findByRole("button", { name: "Use transcript" })
    fireEvent.click(selectButton)
    await waitFor(() => {
      expect(api.patch).toHaveBeenCalledWith(
        "/samples/CASE_001/small-variants/variant-1/selected-transcript",
        { feature_id: "ENST00000359995" },
      )
    })
  })

  it("fetches and presents public OncoKB and ClinPGx context on demand", async () => {
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url === "/public/filter-flags/metadata") return { data: {} } as never
      if (url.endsWith("/oncokb-public")) {
        return {
          data: {
            status: "ok",
            query: { genomicLocation: "17,76736896,76736896,T,C", referenceGenome: "GRCh38" },
            analysis_context: { analysis_intents: ["somatic"] },
            query_method: "genomic_change",
            responses: {
              somatic: { dataVersion: "v7.3", geneExist: true, variantExist: false, geneSummary: "SRSF2 summary" },
            },
            failures: {},
          },
        } as never
      }
      if (url.endsWith("/clinpgx-public")) {
        return {
          data: {
            status: "ok",
            query: { clinpgx_id: "PA35699" },
            response: { clinpgx_id: "PA35699", symbol: "SRSF2", counts: { guidelines: 2 }, flags: { cpic_gene: true } },
          },
        } as never
      }
      return { data: detailPayload } as never
    })
    renderDetail("/samples/CASE_001/variant/variant-1")

    fireEvent.click(await screen.findByRole("button", { name: "Fetch public OncoKB" }))
    expect(await screen.findByText("SRSF2 summary")).toBeVisible()

    fireEvent.click(await screen.findByRole("button", { name: "Fetch ClinPGx" }))
    expect(await screen.findAllByText("PA35699")).not.toHaveLength(0)
  })
})
