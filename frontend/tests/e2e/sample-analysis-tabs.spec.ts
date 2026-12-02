import { expect, test, type Page } from "@playwright/test"

type SampleContext = {
  sample: Record<string, unknown>
  analysis_sections: string[]
  snv_filter_mode?: "shared" | "independent"
  snv_filter_intents?: Array<"somatic" | "germline">
}

const dnaContext: SampleContext = {
  sample: {
    name: "DNA_001",
    asp_id: "hema_gmsv1",
    diagnosis_id: "base",
    environment: "production",
    ingest_status: "ready",
    asp_category: "dna",
    analysis_intents: ["somatic"],
    files: {
      vcf_files: "/data/DNA_001.vcf.gz",
      cnv: "/data/DNA_001.cnv.json",
      cov: "/data/DNA_001.coverage.json",
      transloc: "/data/DNA_001.translocations.vcf.gz",
    },
    data_counts: { snvs: 1, cnvs: 1, cov: true, transloc: 1 },
  },
  analysis_sections: ["SNV", "CNV", "TRANSLOCATION", "COVERAGE"],
  snv_filter_mode: "independent",
  snv_filter_intents: ["somatic"],
}

const rnaContext: SampleContext = {
  sample: {
    name: "RNA_001",
    asp_id: "rna_fusion_v1",
    diagnosis_id: "base",
    environment: "production",
    ingest_status: "ready",
    asp_category: "rna",
    analysis_intents: ["somatic"],
    files: { fusion_files: "/data/RNA_001.fusions.json" },
    data_counts: { fusions: 1 },
  },
  analysis_sections: ["FUSION"],
}

const dnaSomaticAndGermlineContext: SampleContext = {
  sample: {
    ...dnaContext.sample,
    name: "DNA_BOTH_001",
    analysis_intents: ["somatic", "germline"],
  },
  analysis_sections: ["SNV"],
  snv_filter_mode: "independent",
  snv_filter_intents: ["somatic", "germline"],
}

async function installApiFixtures(
  page: Page,
  context: SampleContext,
  analysisLayout: "classic" | "modern" = "modern",
) {
  await page.route("**/api/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname
    const emptyPage = { meta: { count: 0, page: 1, per_page: 50, has_next: false, has_previous: false } }

    if (path === "/api/v1/auth/whoami") {
      await route.fulfill({
        json: {
          username: "clinical.user",
          role: "user",
          permissions: ["sample:view", "snv:view", "cnv:view", "fusion:view", "translocation:view", "coverage:view", "report:view"],
          ui_settings: { analysis_layout: analysisLayout },
        },
      })
      return
    }
    if (path === "/api/v1/public/assay-catalog/context") {
      await route.fulfill({ json: { nav_groups: [] } })
      return
    }
    if (path === "/api/v1/public/contact") {
      await route.fulfill({ json: { contacts: [], links: [] } })
      return
    }
    if (path.endsWith("/edit-context")) {
      await route.fulfill({ json: { ...context, comments: [] } })
      return
    }
    if (path.includes("/small-variants/comment-suggestion")) {
      await route.fulfill({ json: { suggested_text: "" } })
      return
    }
    if (path.endsWith("/small-variants")) {
      await route.fulfill({ json: { ...emptyPage, display_sections_data: { snvs: [] }, sample: context.sample } })
      return
    }
    if (path.endsWith("/cnvs")) {
      await route.fulfill({ json: { ...emptyPage, cnvs: [], sample: context.sample } })
      return
    }
    if (path.endsWith("/translocations")) {
      await route.fulfill({ json: { ...emptyPage, translocations: [], sample: context.sample } })
      return
    }
    if (path.endsWith("/coverage")) {
      await route.fulfill({ json: { cov_table: {}, sample: context.sample } })
      return
    }
    if (path.endsWith("/fusions")) {
      await route.fulfill({ json: { ...emptyPage, fusions: [], sample: context.sample } })
      return
    }
    await route.fulfill({ json: {} })
  })
}

function sampleAnalysisRequests(page: Page, sampleName: string) {
  const requests: string[] = []
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname
    if (path.includes(`/samples/${sampleName}/`)) requests.push(path)
  })
  return requests
}

test("DNA sample tabs and requests are limited to its ASPC analysis selection", async ({ page }) => {
  await installApiFixtures(page, dnaContext)
  const requests = sampleAnalysisRequests(page, "DNA_001")

  await page.goto("/samples/DNA_001")
  await expect(page.getByRole("tab", { name: "Somatic SNVs" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "CNVs" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Translocations" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Coverage" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Germline SNVs" })).toHaveCount(0)
  await expect(page.getByRole("tab", { name: "Fusions" })).toHaveCount(0)
  expect(requests.some((path) => path.endsWith("/fusions"))).toBe(false)
  await expect(page.getByRole("tab", { name: "Somatic SNVs" })).toHaveAttribute("aria-selected", "true")

  await page.getByRole("tab", { name: "Somatic SNVs" }).click()
  await expect.poll(() => requests.some((path) => path.endsWith("/small-variants"))).toBe(true)
  expect(requests.some((path) => path.endsWith("/fusions"))).toBe(false)
})

test("sample names with URL characters load the intended workspace and analysis", async ({ page }) => {
  const name = "DNA #100%"
  const encodedName = encodeURIComponent(name)
  await installApiFixtures(page, { ...dnaContext, sample: { ...dnaContext.sample, name } })
  const requests = sampleAnalysisRequests(page, encodedName)

  await page.goto(`/samples/${encodedName}`)
  await expect(page.getByRole("tab", { name: "Somatic SNVs" })).toBeVisible()
  await expect.poll(() => requests.some((path) => path.endsWith("/edit-context"))).toBe(true)
  await expect.poll(() => requests.some((path) => path.endsWith("/small-variants"))).toBe(true)
})

test("RNA sample opens the configured fusion analysis by default", async ({ page }) => {
  await installApiFixtures(page, rnaContext)
  const requests = sampleAnalysisRequests(page, "RNA_001")

  await page.goto("/samples/RNA_001")
  await expect(page.getByRole("tab", { name: "Fusions" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Somatic SNVs" })).toHaveCount(0)
  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveCount(0)
  await expect(page.getByRole("tab", { name: "Translocations" })).toHaveCount(0)
  await expect(page.getByRole("tab", { name: "Coverage" })).toHaveCount(0)
  await expect(page.getByRole("tab", { name: "Fusions" })).toHaveAttribute("aria-selected", "true")
  await expect.poll(() => requests.some((path) => path.endsWith("/fusions"))).toBe(true)
  expect(requests.some((path) => path.endsWith("/small-variants"))).toBe(false)
})

test("germline SNVs use an isolated intent-specific request", async ({ page }) => {
  await installApiFixtures(page, dnaSomaticAndGermlineContext)
  const requests = sampleAnalysisRequests(page, "DNA_BOTH_001")

  await page.goto("/samples/DNA_BOTH_001")
  await expect(page.getByRole("tab", { name: "Somatic SNVs" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Germline SNVs" })).toBeVisible()

  const germlineRequest = page.waitForRequest((request) => {
    const url = new URL(request.url())
    return (
      url.pathname === "/api/v1/samples/DNA_BOTH_001/small-variants" &&
      url.searchParams.get("intent") === "germline"
    )
  })
  await page.getByRole("tab", { name: "Germline SNVs" }).click()
  await germlineRequest

  expect(requests.some((path) => path.endsWith("/cnvs"))).toBe(false)
  expect(requests.some((path) => path.endsWith("/fusions"))).toBe(false)
})

test("selected analysis tab survives a browser reload", async ({ page }) => {
  await installApiFixtures(page, dnaContext)

  await page.goto("/samples/DNA_001")
  await page.getByRole("tab", { name: "CNVs" }).click()
  await expect(page).toHaveURL(/samples\/DNA_001\?tab=cnvs/)
  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveAttribute("aria-selected", "true")

  await page.reload()

  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveAttribute("aria-selected", "true")
  await expect(page).toHaveURL(/samples\/DNA_001\?tab=cnvs/)
})

test("analysis request failures remain on the selected tab", async ({ page }) => {
  await installApiFixtures(page, dnaContext)
  await page.route("**/api/v1/samples/DNA_001/cnvs**", async (route) => {
    await route.fulfill({ status: 503, json: { detail: "CNV analysis is temporarily unavailable" } })
  })

  await page.goto("/samples/DNA_001?tab=cnvs")

  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveAttribute("aria-selected", "true")
  await expect(page.getByText("Error loading CNVs")).toBeVisible()
  await expect(page).toHaveURL(/samples\/DNA_001\?tab=cnvs/)
})

test("combined layout presents enabled finding sections on one page", async ({ page }) => {
  await installApiFixtures(page, dnaContext, "classic")
  const requests = sampleAnalysisRequests(page, "DNA_001")

  await page.goto("/samples/DNA_001")
  await expect(page.getByRole("tab", { name: "Findings" })).toBeVisible()
  await expect(page.getByRole("tab", { name: "Somatic SNVs" })).toHaveCount(0)

  await page.getByRole("tab", { name: "Findings" }).click()

  await expect(page.getByRole("heading", { name: "Somatic SNVs" })).toBeVisible()
  await expect(page.getByRole("heading", { name: "CNVs" })).toBeVisible()
  await expect(page.getByRole("heading", { name: "Translocations" })).toBeVisible()
  const snvCard = page
    .getByRole("heading", { name: "Somatic SNVs" })
    .locator("xpath=ancestor::*[@data-testid='analysis-table-card']")
  await expect(snvCard.getByPlaceholder("Search variants, genes, HGVS, flags...")).toBeVisible()
  await expect.poll(() => requests.some((path) => path.endsWith("/small-variants"))).toBe(true)
  await expect.poll(() => requests.some((path) => path.endsWith("/cnvs"))).toBe(true)
  await expect.poll(() => requests.some((path) => path.endsWith("/translocations"))).toBe(true)

  await page.getByRole("button", { name: "Expand finding filters" }).click()
  await expect(page.getByText("CNV Thresholds")).toBeVisible()
  await expect(page.getByText("Fusion/Translocation Gene Lists")).toBeVisible()
  await page.getByRole("button", { name: "Collapse finding filters" }).click()
  await expect(page.getByText("CNV Thresholds")).toHaveCount(0)
  await page.getByRole("button", { name: "Expand finding filters" }).click()
  await expect(page.getByText("Fusion/Translocation Gene Lists")).toBeVisible()
})

test("classic filters reach the final Apply independently of the findings page", async ({ page }) => {
  await installApiFixtures(page, dnaContext, "classic")
  await page.goto("/samples/DNA_001?tab=findings")
  await page.getByRole("button", { name: "Expand finding filters" }).click()

  const main = page.getByRole("main")
  const controls = page.getByRole("region", { name: "Filter controls" })
  const lastApply = controls.getByRole("button", { name: "Apply", exact: true }).last()
  const scrollRange = await main.evaluate(el => el.scrollHeight - el.clientHeight)
  expect(scrollRange).toBeGreaterThan(1)

  for (const position of [0, Math.floor(scrollRange / 2)]) {
    await main.evaluate((el, top) => { el.scrollTop = top }, position)
    await controls.evaluate(el => { el.scrollTop = 0 })
    await expect(lastApply).not.toBeInViewport()
    // Wheel over the panel padding, clear of individually scrollable option lists.
    await controls.hover({ position: { x: 4, y: 4 } })
    await page.mouse.wheel(0, 10000)
    await expect(lastApply).toBeInViewport({ ratio: 1 })
    await page.mouse.wheel(0, 500)
    await expect.poll(() => main.evaluate(el => el.scrollTop)).toBe(position)
  }
})
