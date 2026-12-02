// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { act, render, screen, waitFor, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { api } from "@/lib/api"
import { GlobalRichTooltip } from "@/components/ui/global-rich-tooltip"
import { CommentsPanel } from "./CommentsPanel"
import { notifyActionError } from "@/lib/notifications"

vi.mock("@/lib/api", () => ({ api: { post: vi.fn(), patch: vi.fn(), delete: vi.fn() } }))
vi.mock("@/lib/notifications", () => ({ notifyActionError: vi.fn(), notifySuccess: vi.fn() }))
const accessState = vi.hoisted(() => ({
  permissions: [
    "sample.comment:hide",
    "sample.comment:unhide",
    "variant.comment:hide",
    "variant.comment:unhide",
  ],
}))
vi.mock("@/lib/access-control", () => ({
  useCurrentUserAccess: () => ({ data: { roles: [], permissions: accessState.permissions } }),
  hasPermission: (user: { permissions?: string[] } | undefined, permission: string) => Boolean(user?.permissions?.includes(permission)),
}))

function renderPanel(node: React.ReactElement) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } })
  return render(<QueryClientProvider client={client}>{node}</QueryClientProvider>)
}

describe("CommentsPanel", () => {
  it("preserves text typed while an earlier comment is saving", async () => {
    const user = userEvent.setup()
    let finish!: (value: unknown) => void
    vi.mocked(api.post).mockImplementationOnce(() => new Promise(resolve => { finish = resolve }) as never)
    renderPanel(<CommentsPanel sampleId="CASE_1" />)
    await user.type(screen.getByRole("textbox"), "First note")
    await user.click(screen.getByRole("button", { name: "Save comment" }))
    await user.clear(screen.getByRole("textbox"))
    await user.type(screen.getByRole("textbox"), "Next note")
    await act(async () => { finish({ data: {} }) })
    expect(screen.getByRole("textbox")).toHaveValue("Next note")
  })
  it("handles rejected suggestions without an uncaught rejection", async () => {
    const user = userEvent.setup()
    const error = new Error("Suggestion unavailable")
    renderPanel(<CommentsPanel sampleId="CASE_1" onRequestSuggestion={async () => { throw error }} />)
    await user.click(screen.getByRole("button", { name: "Suggest" }))
    await waitFor(() => expect(notifyActionError).toHaveBeenCalledWith("Unable to suggest comment", error, "Comments"))
  })
  it("does not replace newly typed text with a late suggestion", async () => {
    const user = userEvent.setup()
    let finish!: (value: string) => void
    const suggestion = new Promise<string>(resolve => { finish = resolve })
    renderPanel(<CommentsPanel sampleId="CASE_1" onRequestSuggestion={() => suggestion} />)
    await user.click(screen.getByRole("button", { name: "Suggest" }))
    await user.type(screen.getByRole("textbox"), "Manual note")
    await act(async () => { finish("Older suggestion"); await suggestion })
    expect(screen.getByRole("textbox")).toHaveValue("Manual note")
  })
  beforeEach(() => {
    accessState.permissions = [
      "sample.comment:hide",
      "sample.comment:unhide",
      "variant.comment:hide",
      "variant.comment:unhide",
    ]
    vi.mocked(api.post).mockReset().mockResolvedValue({ data: {} } as never)
    vi.mocked(api.patch).mockReset().mockResolvedValue({ data: {} } as never)
    vi.mocked(api.delete).mockReset().mockResolvedValue({ data: {} } as never)
  })

  it("loads an existing comment into the editor and supports markdown tools", async () => {
    const user = userEvent.setup()
    const onUseAsDraft = vi.fn()
    renderPanel(<><CommentsPanel sampleId="CASE_1" comments={[{ _id: "c1", author: "analyst", text: "Existing clinical note" }]} onUseAsDraft={onUseAsDraft} /><GlobalRichTooltip /></>)

    const comment = screen.getByRole("button", { name: "Existing clinical note" })
    await user.hover(comment)
    expect(screen.queryByRole("tooltip")).toBeNull()
    await user.click(comment)
    expect(screen.getByRole("textbox")).toHaveValue("Existing clinical note")
    expect(onUseAsDraft).toHaveBeenCalledWith("Existing clinical note")

    await user.clear(screen.getByRole("textbox"))
    await user.click(screen.getByRole("button", { name: "Bold" }))
    expect(screen.getByRole("textbox")).toHaveValue("**bold text**")
  })

  it("pages sample and global notes independently, newest first, respecting hidden access", async () => {
    accessState.permissions = []
    const user = userEvent.setup()
    const notes = [
      { _id: "a", text: "Older", time_created: "2025-01-01" },
      { _id: "b", text: "Latest", created_at: "2026-01-02" },
      { _id: "c", text: "Private", time_created: "2026-01-03", hidden: true },
    ]
    renderPanel(<>
      <CommentsPanel sampleId="CASE" title="Sample notes" comments={notes} carousel showComposer={false} />
      <CommentsPanel sampleId="CASE" title="Global notes" comments={notes} carousel showComposer={false} />
    </>)
    const sample = within(screen.getByText("Sample notes").closest("section")!)
    const global = within(screen.getByText("Global notes").closest("section")!)
    expect(sample.getByText("Latest")).toBeVisible()
    expect(sample.getByRole("button", { name: "Previous comment" })).toBeDisabled()
    await user.click(sample.getByRole("button", { name: "Next comment" }))
    expect(sample.getByText("Older")).toBeVisible()
    expect(sample.getByRole("button", { name: "Next comment" })).toBeDisabled()
    expect(global.getByText("Latest")).toBeVisible()
    expect(screen.queryByText("Private")).toBeNull()
  })

  it("uses suggested text and saves a sample comment", async () => {
    const user = userEvent.setup()
    renderPanel(<CommentsPanel sampleId="CASE_1" suggestedText="Suggested clinical summary" />)

    await user.click(screen.getByRole("button", { name: "Suggest" }))
    expect(screen.getByRole("textbox")).toHaveValue("Suggested clinical summary")
    expect(screen.getByText("Preview")).toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: "Save comment" }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/samples/CASE_1/comments", {
      form_data: { sample_comment: "Suggested clinical summary" },
    }))
    expect(screen.getByRole("textbox")).toHaveValue("")
  })

  it("uses the authoritative suggestion callback when a finding resource is present", async () => {
    const user = userEvent.setup()
    const onRequestSuggestion = vi.fn().mockResolvedValue("Server-generated suggestion")
    renderPanel(
      <CommentsPanel
        sampleId="CASE_1"
        resourceType="small_variant"
        resource={{ _id: "variant-1", INFO: { selected_CSQ: { SYMBOL: "TP53", HGVSp: "p.Arg175His" } } }}
        enableSuggestion
        suggestedText="Stale supplied suggestion"
        onRequestSuggestion={onRequestSuggestion}
      />,
    )

    await user.click(screen.getByRole("button", { name: "Suggest" }))

    await waitFor(() => expect(onRequestSuggestion).toHaveBeenCalledOnce())
    expect(screen.getByRole("textbox")).toHaveValue("Server-generated suggestion")
  })

  it("escapes selected markdown syntax without changing the comment format", async () => {
    const user = userEvent.setup()
    renderPanel(<CommentsPanel sampleId="CASE_1" />)

    const textarea = screen.getByRole<HTMLTextAreaElement>("textbox")
    await user.type(textarea, "**Literal text**")
    textarea.focus()
    textarea.setSelectionRange(0, textarea.value.length)
    await user.click(screen.getByTitle("Escape Markdown"))
    expect(textarea).toHaveValue("\\*\\*Literal text\\*\\*")
    await user.click(screen.getByRole("button", { name: "Save comment" }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/samples/CASE_1/comments", {
      form_data: { sample_comment: "\\*\\*Literal text\\*\\*" },
    }))
  })

  it("serializes variant identity and global scope for finding annotations", async () => {
    const user = userEvent.setup()
    const resource = {
      _id: "variant-1",
      CHROM: "17",
      POS: 76736896,
      REF: "T",
      ALT: "C",
      INFO: { selected_CSQ: { SYMBOL: "SRSF2", Feature: "NM_003016.4", HGVSc: "c.265A>G", HGVSp: "p.Met89Val" } },
    }
    renderPanel(<CommentsPanel sampleId="CASE_1" resourceType="small_variant" resource={resource} assayGroup="hematology" diagnosis="hem" />)

    await user.type(screen.getByRole("textbox"), "Reviewed annotation")
    await user.click(screen.getByRole("checkbox", { name: "Global annotation" }))
    await user.click(screen.getByRole("button", { name: "Save comment" }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith("/samples/CASE_1/annotations", {
      id: "variant-1",
      form_data: expect.objectContaining({
        text: "Reviewed annotation",
        global: "global",
        gene: "SRSF2",
        transcript: "NM_003016.4",
        nomenclature: "p",
        variant: "p.Met89Val",
        hgvsc: "c.265A>G",
        hgvsp: "p.Met89Val",
        genomic: "17_76736896_T_C",
        asp_group: "hematology",
        diagnosis_id: "hem",
      }),
    }))
  })

  it("uses the correct hide and restore methods", async () => {
    const user = userEvent.setup()
    const view = renderPanel(<CommentsPanel sampleId="CASE_1" comments={[{ _id: "c1", text: "Visible note" }]} showComposer={false} />)
    await user.click(screen.getByRole("button", { name: "Hide" }))
    await waitFor(() => expect(api.patch).toHaveBeenCalledWith("/samples/CASE_1/comments/c1/hidden", {}))

    view.rerender(
      <QueryClientProvider client={new QueryClient()}>
        <CommentsPanel sampleId="CASE_1" comments={[{ _id: "c1", text: "Hidden note", hidden: true }]} showComposer={false} />
      </QueryClientProvider>,
    )
    await user.click(screen.getByRole("button", { name: "Show hidden (1)" }))
    await user.click(screen.getByRole("button", { name: "Unhide" }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/samples/CASE_1/comments/c1/hidden", {}))
  })

  it("keeps hidden comments inactive while preserving the explicit restore action", async () => {
    const user = userEvent.setup()
    const onUseAsDraft = vi.fn()
    renderPanel(
      <CommentsPanel
        sampleId="CASE_1"
        comments={[{ _id: "c1", text: "Hidden clinical note", hidden: true }]}
        onUseAsDraft={onUseAsDraft}
      />,
    )

    expect(screen.queryByText("Hidden clinical note")).not.toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: "Show hidden (1)" }))
    const hiddenComment = screen.getByRole("button", { name: "Hidden clinical note" })
    expect(hiddenComment).toBeDisabled()
    expect(hiddenComment).not.toHaveAttribute("title")

    await user.click(hiddenComment)
    expect(screen.getByRole("textbox")).toHaveValue("")
    expect(onUseAsDraft).not.toHaveBeenCalled()

    await user.click(screen.getByRole("button", { name: "Unhide" }))
    await waitFor(() => expect(api.delete).toHaveBeenCalledWith("/samples/CASE_1/comments/c1/hidden", {}))
  })

  it("does not expose hidden comments or their visibility control without both permissions", () => {
    accessState.permissions = ["sample.comment:hide"]
    renderPanel(
      <CommentsPanel
        sampleId="CASE_1"
        comments={[
          { _id: "visible", text: "Active comment" },
          { _id: "hidden", text: "Restricted hidden comment", hidden: true },
        ]}
        showComposer={false}
      />,
    )

    expect(screen.getByText("Active comment")).toBeInTheDocument()
    expect(screen.queryByText("Restricted hidden comment")).not.toBeInTheDocument()
    expect(screen.queryByRole("button", { name: /show hidden/i })).not.toBeInTheDocument()
  })

  it("labels annotations authored for a different transcript", () => {
    const resource = {
      INFO: { selected_CSQ: { Feature: "NM_003016.4" } },
    }

    renderPanel(
      <CommentsPanel
        sampleId="CASE_1"
        resourceType="small_variant"
        resource={resource}
        comments={[
          { _id: "alternate", text: "Alternate transcript annotation", transcript: "NM_003016.3" },
          { _id: "selected", text: "Selected transcript annotation", transcript: "NM_003016.4" },
        ]}
        showComposer={false}
      />,
    )

    expect(screen.getByText("Transcript NM_003016.3")).toBeInTheDocument()
    expect(screen.queryByText("Transcript NM_003016.4")).not.toBeInTheDocument()
  })
})
