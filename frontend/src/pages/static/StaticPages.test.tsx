// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { fireEvent, render, screen } from "@testing-library/react"
import { MemoryRouter } from "react-router-dom"
import { beforeEach, describe, expect, it, vi } from "vitest"

const mocks = vi.hoisted(() => ({ get: vi.fn() }))
vi.mock("@/lib/api", () => ({ api: { get: mocks.get } }))
vi.mock("@/lib/runtime-config", () => ({ runtimeConfig: { organizationName: "Fallback Center" } }))
vi.mock("@/lib/runtime-paths", () => ({ appPath: (path: string) => `/coyote4${path}` }))

import { AboutPage } from "./AboutPage"
import { ContactPage } from "./ContactPage"
import { NotFoundPage } from "./NotFoundPage"

function mount(ui: React.ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>{ui}</MemoryRouter>
    </QueryClientProvider>,
  )
}

const publicPayload = {
  organization: {
    name: "Molecular Diagnostics",
    department: "Clinical Genomics",
    description: "Clinical interpretation service.",
    address: "Hospital Road 1\nLund",
  },
  support: { primary_email: "support@example.org", urgent_phone: "+461234" },
  contacts: [
    {
      label: "Clinical support",
      role: "Interpretation",
      description: "Questions about clinical reports.",
      phone: "+465678",
      people: [{ name: "Clinical Team", email: "clinical@example.org" }],
    },
  ],
  hours: [{ label: "Service desk", value: "Weekdays 08:00-16:30" }],
  links: [
    { label: "Documentation", url: "/docs-site/", description: "User guide", icon: "docs" },
    { label: "External help", url: "https://example.org/help", icon: "issue" },
  ],
  codebase: {
    repository_url: "https://github.com/example/coyote4",
    license_url: "https://github.com/example/coyote4/LICENSE.txt",
    bug_report_url: "https://github.com/example/coyote4/issues/new?template=bug.md",
    feature_request_url: "https://github.com/example/coyote4/issues/new?template=feature.md",
    support_request_url: "https://github.com/example/coyote4/issues/new?template=support.md",
  },
  application: { version: "4.0.0", sdk_version: "4.0.0", environment: "production", description: "Coyote4" },
  references: {
    vep_metadata: ["103", "110"],
    sample_database_versions: { assembly: ["GRCh38.p13", "GRCh38"], clinvar: ["202008"] },
  },
  software: { pipelines: { SomaticPanelPipeline: "3.2.0" } },
  software_links: [{ label: "GENS", url: "https://gens.example.org", description: "Genome visualization", icon: "external" }],
  databases: {
    primary: "coyote4",
    identity: "coyote4_identity",
    bam_service: "BAM_Service",
    knowledgebases: { oncokb: "https://public.api.oncokb.org/api/v1" },
  },
}

describe("public static pages", () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mocks.get.mockResolvedValue({ data: publicPayload })
  })

  it("shows the installed versions and the contact link in About", async () => {
    mount(<AboutPage />)
    expect(await screen.findAllByText("4.0.0")).toHaveLength(2)
    const versions = screen.getByRole("region", { name: "Reference and software versions" })
    expect(versions).toContainElement(screen.getByText("Analysis pipelines"))
    expect(versions).toContainElement(screen.getByText("Sample reference databases"))
    expect(screen.getByRole("region", { name: "Installed knowledgebase releases" })).toBeVisible()
    expect(screen.getByRole("region", { name: "Resources and support" })).toContainElement(
      screen.getByRole("link", { name: /Contact and support/ }),
    )
  })

  it("keeps a failed contact request distinct from an unconfigured center and supports retry", async () => {
    mocks.get.mockRejectedValueOnce(new Error("Unavailable"))
    mount(<ContactPage />)
    expect(screen.getByRole("status", { name: "Loading contact information" })).toBeInTheDocument()
    expect(await screen.findByRole("alert")).toBeVisible()
    expect(screen.queryByText(/No contact channels/)).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole("button", { name: "Retry" }))
    expect(await screen.findByRole("link", { name: "Central support" })).toBeVisible()
    expect(screen.queryByRole("alert")).not.toBeInTheDocument()
  })

  it("renders configured contact channels, hours, address, and prefixed internal links", async () => {
    mount(<ContactPage />)

    expect(await screen.findByRole("heading", { name: "Molecular Diagnostics" })).toBeVisible()
    expect(screen.getByRole("link", { name: "Clinical Team" })).toHaveAttribute("href", "mailto:clinical@example.org")
    expect(screen.getByRole("link", { name: "Central support" })).toHaveAttribute("href", "mailto:support@example.org")
    expect(screen.getByRole("link", { name: /\+465678/ })).toHaveAttribute("href", "tel:+465678")
    expect(screen.getByText("Weekdays 08:00-16:30")).toBeVisible()
    expect(screen.getByText(/Hospital Road 1/)).toBeVisible()
    expect(screen.getByRole("link", { name: /Documentation/ })).toHaveAttribute("href", "/coyote4/docs-site/")
    expect(screen.getByRole("link", { name: /External help/ })).toHaveAttribute("target", "_blank")
    expect(mocks.get).toHaveBeenCalledWith("/public/contact")
  })

  it.each([
    "Replace with the center's support hours and timezone.",
    "Replace with the center’s support hours and timezone",
  ])("provides neutral guidance for copied example hours (%s) and retains a configured schedule", async (value) => {
    mocks.get.mockResolvedValue({ data: { hours: [
      { label: "Service desk", value },
      { label: "On call", value: "Weekdays 08:00–16:00 UTC" },
    ] } })
    mount(<ContactPage />)
    expect(await screen.findByText(/confirm support hours/i)).toBeVisible()
    expect(screen.queryByText(/replace with/i)).not.toBeInTheDocument()
    expect(screen.getByText("Weekdays 08:00–16:00 UTC")).toBeVisible()
  })

  it("uses safe empty states when optional contact configuration is absent", async () => {
    mocks.get.mockResolvedValue({ data: { organization: {}, contacts: [], hours: [], links: [], support: {} } })
    mount(<ContactPage />)

    expect(await screen.findByRole("heading", { name: "Fallback Center" })).toBeVisible()
    expect(screen.getByText("No contact channels are configured yet.")).toBeVisible()
    expect(screen.queryByText("Primary Support")).not.toBeInTheDocument()
    expect(screen.queryByText("Service Hours")).not.toBeInTheDocument()
  })

  it("renders application, pipeline, reference, database, and codebase metadata", async () => {
    mount(<AboutPage />)

    expect(await screen.findAllByText("4.0.0")).toHaveLength(2)
    expect(screen.getByText("Environment: production")).toBeVisible()
    expect(screen.getByText("Core SDK")).toBeVisible()
    expect(screen.getByText("coyote4")).toBeVisible()
    expect(screen.getByText("Identity")).toBeVisible()
    expect(screen.getByText("coyote4_identity")).toBeVisible()
    expect(screen.getByText("BAM service")).toBeVisible()
    expect(screen.getByText("BAM_Service")).toBeVisible()
    expect(screen.getByText("SomaticPanelPipeline")).toBeVisible()
    expect(screen.getByText("GRCh38.p13")).toBeVisible()
    expect(screen.getByText("GRCh38")).toBeVisible()
    expect(screen.getByText("https://public.api.oncokb.org/api/v1")).toBeVisible()
    expect(screen.getByRole("link", { name: /GENS/ })).toHaveAttribute("href", "https://gens.example.org")
    expect(screen.getByRole("link", { name: "License" })).toHaveAttribute("target", "_blank")
    expect(screen.getByRole("link", { name: /Report a Bug/ })).toBeVisible()
    expect(mocks.get).toHaveBeenCalledWith("/public/about")
  })

  it("deduplicates configured and default about links by URL", async () => {
    mount(<AboutPage />)
    await screen.findAllByText("4.0.0")

    expect(screen.getAllByRole("link", { name: /Documentation/ })).toHaveLength(1)
  })

  it("provides a navigable not-found state", () => {
    mount(<NotFoundPage />)

    expect(screen.getByRole("heading", { name: "Page not found" })).toBeVisible()
    expect(screen.getByRole("link", { name: "Home" })).toHaveAttribute("href", "/")
  })
})
