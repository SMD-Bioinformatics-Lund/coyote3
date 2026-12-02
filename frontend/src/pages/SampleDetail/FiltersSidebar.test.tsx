// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { installEditLeaseMock, editSessionOptions } from "@/test/edit-lease"

vi.mock("@/lib/access-control", async (original) => ({ ...await original<typeof import("@/lib/access-control")>(), useCurrentUserAccess: () => ({ data: { permissions: ["sample:edit:own"], roles: [] } }) }))

const mocks = vi.hoisted(() => ({
  get: vi.fn(),
  post: vi.fn(),
  put: vi.fn(),
  delete: vi.fn(),
  success: vi.fn(),
  error: vi.fn(),
}))

vi.mock("@/lib/api", () => ({ api: { get: mocks.get, post: mocks.post, put: mocks.put, delete: mocks.delete } }))
vi.mock("@/lib/notifications", () => ({
  notifySuccess: mocks.success,
  notifyActionError: mocks.error,
}))

import { FiltersSidebar } from "./FiltersSidebar"

const sample = {
  name: "CASE_001",
  filters: {
    somatic: {
      snv: {
        min_depth: 100,
        min_alt_reads: 5,
        min_freq: 0.02,
        max_freq: 1,
        max_control_freq: 0.05,
        max_popfreq: 0.01,
        vep_consequences: ["missense"],
        snvlists: ["heme"],
      },
      cnv: { min_cnv_size: 5000, cnvlists: ["heme_cnv"], cnveffects: ["gain"] },
      coverage: { warn_cov: 500, error_cov: 100 },
      translocation: { fusionlists: ["fusion_core"] },
      fusion: {
        min_spanning_pairs: 2,
        fusionlists: ["fusion_core"],
        fusion_callers: ["fusioncatcher"],
        fusion_effects: ["in-frame"],
        fusion_descriptions: ["known"],
      },
    },
    germline: {
      snv: { min_depth: 30, min_alt_reads: 3, min_freq: 0.3, max_freq: 1, max_popfreq: 0.001 },
    },
  },
}

const context = {
  snv_flag_options: ["PASS", "FAIL_NVAF", "WARN_NOVAR"],
  snv_genelist_options: [
    { isgl_id: "heme", display_name: "Hematology" },
    { isgl_id: "myeloid", display_name: "Myeloid" },
  ],
  cnvlist_options: [{ isgl_id: "heme_cnv", display_name: "Hematology CNV" }],
  fusionlist_options: [{ isgl_id: "fusion_core", display_name: "Core fusions" }],
  fusion_caller_options: ["arriba", "fusioncatcher", "starfusion"],
  fusion_annotation_metadata: {
    important: ["known", "oncogene"],
    context: ["short_distance"],
    not_important: ["matched-normal"],
  },
}

function renderSidebar(props: Partial<React.ComponentProps<typeof FiltersSidebar>> = {}) {
  installEditLeaseMock(mocks.post)
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  vi.spyOn(queryClient, "invalidateQueries").mockResolvedValue(undefined)
  const result = render(
    <QueryClientProvider client={queryClient}>
      <FiltersSidebar sampleId="CASE_001" sample={sample} context={context} activeTab="snvs" {...props} />
    </QueryClientProvider>,
  )
  return { ...result, queryClient }
}

async function expand(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByTitle("Expand filters"))
}

describe("FiltersSidebar", () => {
  it("shows a gene-list short name with the full name as its tooltip", async () => {
    const user = userEvent.setup()
    renderSidebar({ context: { ...context, snv_genelist_options: [
      { isgl_id: "heme", name: "HEM", display_name: "Hematology" },
    ] } })
    await expand(user)
    expect(screen.getByText("HEM")).toHaveAttribute("title", "Hematology")
  })
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.put.mockResolvedValue({ data: { ok: true } })
    mocks.post.mockResolvedValue({ data: { meta: { applied_aspc: { aspc_id: "hema_gmsv1_hem_production", version: 3 } } } })
    mocks.delete.mockResolvedValue({ data: { ok: true } })
  })

  it.each(["somatic", "germline"] as const)("saves configured flags only for the active %s SNV profile", async (intent) => {
    const user = userEvent.setup()
    renderSidebar({ intent })
    await expand(user)
    expect(screen.getByRole("heading", { name: "Excluded filter flags" })).toBeVisible()
    await user.click(screen.getByRole("checkbox", { name: "WARN_NOVAR" }))
    await user.click(screen.getByRole("button", { name: "Apply" }))
    await waitFor(() => expect(mocks.put).toHaveBeenCalledWith("/samples/CASE_001/filters", {
      filters: {
        ...sample.filters,
        [intent]: { ...sample.filters[intent], snv: {
          ...sample.filters[intent].snv, exclude_flags: ["WARN_NOVAR"],
        } },
      },
    }, editSessionOptions))
  })

  it("shows the sampled ASPC and applies a newer revision only after confirmation", async () => {
    const user = userEvent.setup()
    mocks.get.mockResolvedValue({ data: {
      expected_version: 4, configuration_id: "release-3",
      configuration: { aspc_id: "hema_gmsv1_hem_production", version: 3, analysis_types: ["SNV"] },
      previous_configuration: {aspc_id: "hema_gmsv1_hem_production", version: 2},
      filters_before: {germline: null}, filters_after: {germline: null}, changed_components: ["gene_list_release"],
      gene_list_changes: [
        {isgl_id: "hem", previous_version:1, version:2, added_genes:["TP53"], removed_genes:["FLT3"]},
        {isgl_id: "unchanged-list", previous_version:1, version:2, added_genes:[], removed_genes:[]},
      ],
    } })
    renderSidebar({
      sample,
      context: {
        ...context,
        aspc_update: {
          current_aspc_id: "hema_gmsv1_hem_production",
          current_version: 2,
          available: true,
          latest_aspc_id: "hema_gmsv1_hem_production",
          latest_version: 3,
        },
      },
    })
    await expand(user)

    expect(screen.getByText(/Configuration:/)).toHaveTextContent("hema_gmsv1_hem_production v2")
    await user.click(screen.getByRole("button", { name: "Update configuration" }))
    const apply = await screen.findByRole("button", { name: "Apply configuration" })
    expect(await screen.findByText("Added genes: TP53")).toBeVisible()
    expect(screen.getByText("Removed genes: FLT3")).toBeVisible()
    expect(screen.queryByText("unchanged-list")).not.toBeInTheDocument()
    expect(apply).toBeDisabled()
    await user.type(screen.getByLabelText("Reason for applying this release"), "Validated thresholds")
    await user.click(apply)

    await waitFor(() => expect(mocks.post).toHaveBeenCalledWith(
      "/samples/CASE_001/aspc/apply-latest",
      { expected_version: 4, configuration_id: "release-3", reason: "Validated thresholds", retain_overrides: true }, editSessionOptions
    ))
  })

  it("starts collapsed and exposes the active intent and table", () => {
    renderSidebar({ collapsedLabel: "Somatic SNVs filters" })
    expect(screen.getByRole("button", { name: "Expand filters" })).toBeVisible()
    expect(screen.getByLabelText("Somatic SNVs filters")).toBeVisible()
    expect(screen.queryByText("Small Variant Thresholds")).not.toBeInTheDocument()
  })

  it("shows somatic SNV controls, configured gene lists, and selected consequences", async () => {
    const user = userEvent.setup()
    renderSidebar()
    await expand(user)

    expect(screen.getByLabelText("Min depth")).toHaveValue(100)
    expect(screen.getByLabelText("Max normal VAF")).toHaveValue(0.05)
    expect(screen.getByRole("checkbox", { name: "Missense" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "Hematology" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "Myeloid" })).not.toBeChecked()
  })

  it("isolates germline filters and omits the somatic control-frequency field", async () => {
    const user = userEvent.setup()
    renderSidebar({ intent: "germline", activeTab: "germline-snvs" })
    await expand(user)

    expect(screen.getByLabelText("Min depth")).toHaveValue(30)
    expect(screen.queryByLabelText("Max normal VAF")).not.toBeInTheDocument()
  })

  it("shows and persists Coverage warning and error thresholds", async () => {
    const user = userEvent.setup()
    renderSidebar({ activeTab: "coverage" })
    await expand(user)

    expect(screen.getByLabelText("Warning coverage")).toHaveValue(500)
    expect(screen.getByLabelText("Error coverage")).toHaveValue(100)

    const warning = screen.getByLabelText("Warning coverage")
    await user.clear(warning)
    await user.type(warning, "300")
    await user.click(screen.getByRole("button", { name: "Apply" }))

    await waitFor(() => expect(mocks.put).toHaveBeenCalledWith("/samples/CASE_001/filters", {
      filters: expect.objectContaining({
        somatic: expect.objectContaining({
          coverage: { warn_cov: 300, error_cov: 100 },
        }),
      }),
    }, editSessionOptions))
  })

  it("merges edited values into the active intent and refreshes sample queries", async () => {
    const user = userEvent.setup()
    const { queryClient } = renderSidebar()
    await expand(user)
    const depth = screen.getByLabelText("Min depth")
    await user.clear(depth)
    await user.type(depth, "120")
    await user.click(screen.getByRole("checkbox", { name: "Myeloid" }))
    await user.click(screen.getByRole("button", { name: "Apply" }))

    await waitFor(() => expect(mocks.put).toHaveBeenCalledOnce())
    expect(mocks.put).toHaveBeenCalledWith("/samples/CASE_001/filters", {
      filters: expect.objectContaining({
        somatic: expect.objectContaining({
          snv: expect.objectContaining({ min_depth: 120, snvlists: ["heme", "myeloid"] }),
        }),
        germline: sample.filters.germline,
      }),
    }, editSessionOptions)
    expect(queryClient.invalidateQueries).toHaveBeenCalledWith({ queryKey: ["sample"], predicate: expect.any(Function) })
    expect(queryClient.invalidateQueries).toHaveBeenCalledWith({ queryKey: ["sample-variants", "CASE_001"] })
    expect(mocks.success).toHaveBeenCalledWith(
      "Filters applied",
      "snvs filters were saved for CASE_001.",
      "Sample filters",
      expect.objectContaining({ sampleName: "CASE_001" }),
    )
  })

  it("renders analysis-specific CNV controls", async () => {
    const user = userEvent.setup()
    renderSidebar({ activeTab: "cnvs" })
    await expand(user)

    expect(screen.getByLabelText("Min size")).toHaveValue(5000)
    expect(screen.getByRole("checkbox", { name: "Hematology CNV" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "Gain" })).toBeChecked()
    expect(screen.queryByText("Consequences")).not.toBeInTheDocument()
  })

  it("edits DNA translocation gene lists independently", async () => {
    const user = userEvent.setup()
    renderSidebar({ activeTab: "translocations" })
    await expand(user)

    expect(screen.getByText("Fusion/Translocation Gene Lists")).toBeVisible()
    expect(screen.getByRole("checkbox", { name: "Core fusions" })).toBeChecked()
    await user.click(screen.getByRole("checkbox", { name: "Core fusions" }))
    await user.click(screen.getByRole("button", { name: "Apply" }))

    await waitFor(() => expect(mocks.put).toHaveBeenCalledOnce())
    expect(mocks.put).toHaveBeenCalledWith("/samples/CASE_001/filters", {
      filters: expect.objectContaining({
        somatic: expect.objectContaining({
          snv: sample.filters.somatic.snv,
          cnv: sample.filters.somatic.cnv,
          translocation: { fusionlists: [] },
        }),
      }),
    }, editSessionOptions)
  })

  it("filters RNA fusions by configured evidence-description terms", async () => {
    const user = userEvent.setup()
    renderSidebar({ activeTab: "fusions" })
    await expand(user)

    expect(screen.getByRole("checkbox", { name: "known" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "oncogene" })).not.toBeChecked()
    expect(screen.getByRole("checkbox", { name: "short_distance" })).not.toBeChecked()
    expect(screen.getByRole("checkbox", { name: "matched-normal" })).not.toBeChecked()
    expect(screen.getByText("Relevant evidence")).toBeVisible()
    expect(screen.getByText("Artifact and exclusion evidence")).toBeVisible()
    expect(screen.queryByText("Context evidence")).not.toBeInTheDocument()
    expect(screen.getByText("known")).toHaveClass("badge-fusion-relevant")
    expect(screen.getByText("short_distance")).toHaveClass("badge-fusion-artifact")
    expect(screen.getByText("matched-normal")).toHaveClass("badge-fusion-artifact")

    await user.click(screen.getByRole("checkbox", { name: "matched-normal" }))
    await user.click(screen.getByRole("button", { name: "Apply" }))

    await waitFor(() => expect(mocks.put).toHaveBeenCalledOnce())
    expect(mocks.put).toHaveBeenCalledWith("/samples/CASE_001/filters", {
      filters: expect.objectContaining({
        somatic: expect.objectContaining({
          fusion: expect.objectContaining({
            fusion_descriptions: ["known", "matched-normal"],
          }),
        }),
      }),
    }, editSessionOptions)
  })

  it("renders fusion caller choices from the API contract using canonical IDs", async () => {
    const user = userEvent.setup()
    renderSidebar({ activeTab: "fusions" })
    await expand(user)

    expect(screen.getByRole("checkbox", { name: "arriba" })).not.toBeChecked()
    expect(screen.getByRole("checkbox", { name: "fusioncatcher" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "starfusion" })).not.toBeChecked()
    expect(screen.queryByRole("checkbox", { name: "FusionCatcher" })).not.toBeInTheDocument()
  })

  it("confirms reset success and reports update failures", async () => {
    const user = userEvent.setup()
    mocks.put.mockRejectedValueOnce(new Error("filter write failed"))
    renderSidebar()
    await expand(user)

    await user.click(screen.getByRole("button", { name: "Apply" }))
    await waitFor(() => expect(mocks.error).toHaveBeenCalledWith(
      "Unable to apply filters",
      expect.any(Error),
      "Sample filters",
      expect.objectContaining({ sampleName: "CASE_001" }),
    ))

    await user.click(screen.getByRole("button", { name: "Reset all sample filters" }))
    expect(mocks.delete).not.toHaveBeenCalled()
    await user.click(screen.getByRole("button", { name: "Confirm reset" }))
    await waitFor(() => expect(mocks.delete).toHaveBeenCalledWith("/samples/CASE_001/filters", editSessionOptions))
    expect(mocks.success).toHaveBeenCalledWith(
      "Filters reset",
      expect.stringContaining("Default assay configuration filters were restored"),
      "Sample filters",
      expect.objectContaining({ sampleName: "CASE_001" }),
    )
  })
})
