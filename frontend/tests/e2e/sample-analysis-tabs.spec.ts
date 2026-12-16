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

test("Classic compares fusions and embedded RNA results while filtering", async ({ page }) => {
  const sample = { ...rnaContext.sample, data_counts: { fusions: 1, rna_expression: 2, rna_classification: 1 } }
  await installApiFixtures(page, { sample, analysis_sections: ["FUSION", "EXPRESSION", "CLASSIFICATION"] }, "classic")
  await page.route("**/api/v1/samples/RNA_001/fusions?**", route => route.fulfill({ json: {
    sample, fusions: [{ _id: "fusion1", gene1: "GENE1", gene2: "GENE2" }], meta: { count: 1 },
  } }))
  await page.route("**/api/v1/samples/RNA_001/rna-analysis?include_quality=false", route => route.fulfill({ json: {
    expression: { sample: [
      { ensembl_gene_id: "gene-1", hgnc_symbol: "GENE1", sample_expression: 8, reference_mean: 4, z: 2 },
      { ensembl_gene_id: "gene-1", hgnc_symbol: "GENE1", sample_expression: 12, reference_mean: 4, z: 4 },
    ] },
    classification: { classifier_results: [{ class: "Class A", score: 0.9, true: 9, total: 10 }] },
  } }))
  await page.goto("/findings/RNA_001")
  const jump = page.getByRole("navigation", { name: "Jump to finding section" })
  await expect(jump.getByRole("button", { name: /Fusions\s*1/ })).toBeVisible()
  await page.getByRole("button", { name: "Open Fusions filters" }).click()
  await expect(page.getByRole("region", { name: "Filter controls" }).getByRole("button", { name: /^Fusions/ })).toHaveAttribute("aria-expanded", "true")
  await page.getByRole("button", { name: "Collapse finding filters" }).click()
  await page.getByRole("button", { name: "Pin fusion for comparison" }).click()
  await jump.getByRole("button", { name: /Expression & Classification\s*3/ }).click()
  const expression = page.getByRole("region", { name: "Expression of selected genes" })
  await expression.getByRole("button", { name: "Pin expression for comparison" }).first().click()
  await expression.getByRole("button", { name: "Pin expression for comparison" }).click()
  await page.getByRole("button", { name: "Pin classification for comparison" }).click()
  await expression.getByPlaceholder("Search expression genes...").fill("absent")
  const pinned = page.getByRole("region", { name: "Pinned findings" })
  await expect(pinned.getByRole("table", { name: "Pinned expression" }).locator("td[data-column-id=tpm]")).toHaveText(["8.00", "12.00"])
  await expect(pinned.getByRole("table", { name: "Pinned classification" }).getByRole("progressbar")).toHaveAttribute("aria-valuenow", "90")
  await expect(pinned.getByRole("link", { name: "Open pinned fusion" })).toHaveAttribute("href", "/findings/RNA_001/fusion/fusion1")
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
  await expect(page).toHaveURL(/findings\/DNA_001\?tab=cnvs/)
  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveAttribute("aria-selected", "true")

  await page.reload()

  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveAttribute("aria-selected", "true")
  await expect(page).toHaveURL(/findings\/DNA_001\?tab=cnvs/)
})

test("analysis request failures remain on the selected tab", async ({ page }) => {
  await installApiFixtures(page, dnaContext)
  await page.route("**/api/v1/samples/DNA_001/cnvs**", async (route) => {
    await route.fulfill({ status: 503, json: { detail: "CNV analysis is temporarily unavailable" } })
  })

  await page.goto("/samples/DNA_001?tab=cnvs")

  await expect(page.getByRole("tab", { name: "CNVs" })).toHaveAttribute("aria-selected", "true")
  await expect(page.getByText("Error loading CNVs")).toBeVisible()
  await expect(page).toHaveURL(/findings\/DNA_001\?tab=cnvs/)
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
  const groups = page.getByRole("region", { name: "Filter controls" })
  await groups.getByRole("button", { name: /^CNVs/ }).click()
  await groups.getByRole("button", { name: /^Translocations/ }).click()
  await expect(page.getByText("CNV Thresholds")).toBeVisible()
  await expect(page.getByText("Fusion/Translocation Gene Lists")).toBeVisible()
  await page.getByRole("button", { name: "Collapse finding filters" }).click()
  await expect(page.getByText("CNV Thresholds")).toHaveCount(0)
  await page.getByRole("button", { name: "Expand finding filters" }).click()
  await expect(page.getByText("Fusion/Translocation Gene Lists")).toBeVisible()
})

test("Modern SNV filters scroll from consequences to the last flag with both actions in view", async ({ page }) => {
  await installApiFixtures(page, dnaContext, "modern")
  await page.route("**/samples/DNA_001/edit-context?**", route => route.fulfill({ json: {
    ...dnaContext, snv_flag_options: Array.from({ length: 20 }, (_, i) => `FLAG_${i + 1}`),
  } }))
  const snvs = Array.from({ length: 35 }, (_, i) => ({ _id: `v${i}`, POS: i + 1, CHROM: "1" }))
  await page.route("**/samples/DNA_001/small-variants?**", route => route.fulfill({ json: {
    sample: dnaContext.sample, display_sections_data: { snvs }, meta: { count: snvs.length },
  } }))
  await page.goto("/findings/DNA_001?tab=snvs")
  await page.getByRole("button", { name: "Expand filters" }).click()
  const main = page.getByRole("main")
  const apply = main.getByRole("button", { name: "Apply", exact: true })
  const reset = main.getByRole("button", { name: "Reset all sample filters" })
  const controls = main.getByRole("region", { name: "Filter controls" })
  const firstConsequence = controls.getByText("Splicing", { exact: true })
  const lastOption = main.getByRole("checkbox", { name: "FLAG_20", exact: true })
  const range = await main.evaluate(el => el.scrollHeight - el.clientHeight)
  expect(range).toBeGreaterThan(1)

  for (const top of [0, Math.floor(range / 2)]) {
    await main.evaluate((el, y) => { el.scrollTop = y }, top)
    await controls.evaluate(el => { el.scrollTop = 0 })
    await expect(apply).toBeInViewport({ ratio: 1 })
    await expect(reset).toBeInViewport({ ratio: 1 })
    expect(await controls.evaluate(el => el.getBoundingClientRect().bottom))
      .toBeLessThanOrEqual(await apply.evaluate(el => el.getBoundingClientRect().top))
    // Hover can scroll a sticky panel into view. Measure the actual page
    // position before the wheel gestures that must stay inside the panel.
    await firstConsequence.hover()
    const beforeWheel = await main.evaluate(el => el.scrollTop)
    if (top === 0) expect(beforeWheel).toBe(0)
    else {
      expect(beforeWheel).toBeGreaterThan(0)
      expect(beforeWheel).toBeLessThan(range)
    }
    await expect(lastOption).not.toBeInViewport()
    await page.mouse.wheel(0, 10000)
    await expect(lastOption).toBeInViewport({ ratio: 1 })
    await expect(apply).toBeInViewport({ ratio: 1 })
    await expect(reset).toBeInViewport({ ratio: 1 })
    expect(await lastOption.evaluate(el => el.getBoundingClientRect().bottom))
      .toBeLessThanOrEqual(await apply.evaluate(el => el.getBoundingClientRect().top))
    // mouse.wheel returns before Chrome finishes processing the gesture.
    // Check containment after paint, before resetting the drawer for the next position.
    await page.mouse.wheel(0, 500)
    await page.evaluate(() => new Promise<void>(resolve => {
      requestAnimationFrame(() => requestAnimationFrame(() => resolve()))
    }))
    expect(await main.evaluate(el => el.scrollTop)).toBe(beforeWheel)
    await expect(lastOption).toBeInViewport({ ratio: 1 })
  }
})

test("classic filters reach the final Apply independently of the findings page", async ({ page }) => {
  await installApiFixtures(page, dnaContext, "classic")
  await page.goto("/samples/DNA_001?tab=findings")
  await page.getByRole("button", { name: "Expand finding filters" }).click()

  const main = page.getByRole("main")
  const controls = page.getByRole("region", { name: "Filter controls" })
  await controls.getByRole("button", { name: /^Coverage/ }).click()
  const lastApply = controls.getByRole("button", { name: "Apply Coverage filters", exact: true })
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

test("Classic compares five complete finding rows and retains them across table searches", async ({ page }) => {
  await installApiFixtures(page, dnaContext, "classic")
  const snvs = Array.from({ length: 6 }, (_, index) => ({
    _id: `v${index}`, CHROM: "1", POS: 100 + index, variant_class: "substitution",
    INFO: { selected_CSQ: { SYMBOL: `GENE${index}`, HGVSc: "c.10A>T", EXON: "2/5" } },
    GT: [{ type: "case", AF: 0.25, VD: 20, DP: 80 }],
  }))
  await page.route("**/api/v1/samples/DNA_001/small-variants?**", async route => {
    const matches = new URL(route.request().url()).searchParams.get("q") ? [] : snvs
    await route.fulfill({ json: { display_sections_data: { snvs: matches },
      sample: dnaContext.sample, meta: { count: matches.length, page: 1, per_page: 200 } } })
  })
  await page.route("**/api/v1/samples/DNA_001/cnvs?**", route => route.fulfill({ json: {
    cnvs: [{ _id: "cnv1", chr: "2", start: 101, end: 175, size: 75 }],
    sample: dnaContext.sample, meta: { count: 1, page: 1, per_page: 200 },
  } }))
  await page.goto("/samples/DNA_001?tab=findings")
  await expect(page).toHaveURL(/\/findings\/DNA_001$/)
  const section = page.locator("#findings-snvs")
  const source = section.locator("tbody tr").first()
  const originals = source.locator("td:not([data-column-id=select]):not([data-column-id=actions])")
  await expect(originals.first()).toBeVisible()
  const cellValues = await originals.allTextContents()
  for (let i = 0; i < 5; i++) {
    await section.getByRole("button", { name: "Pin somatic SNV for comparison" }).first().click()
  }
  const comparison = page.getByRole("region", { name: "Pinned findings" })
  const rows = comparison.locator("tbody tr")
  await expect(rows).toHaveCount(5)
  await expect(rows.first().locator("td[data-column-id]")).toHaveText(cellValues)
  await expect(section.getByRole("button", { name: "Unpin a finding to compare another" })).toBeDisabled()
  await section.getByRole("textbox", { name: "Search variants, genes, HGVS, flags" }).fill("no matches")
  await expect(section.getByText("No findings match the current filters.")).toBeVisible()
  await expect(rows).toHaveCount(5)
  await expect(rows.first().locator("td[data-column-id]")).toHaveText(cellValues)
  await expect(rows.first().getByRole("link", { name: "Open pinned somatic SNV" }))
    .toHaveAttribute("href", "/findings/DNA_001/snv/v0")
  await rows.first().getByRole("button", { name: "Unpin somatic SNV" }).click()
  await expect(rows).toHaveCount(4)
  const cnv = page.locator("#findings-cnvs")
  await page.getByRole("navigation", { name: "Jump to finding section" }).getByRole("button", { name: /CNVs/ }).click()
  await cnv.getByRole("button", { name: "Pin CNV for comparison" }).click()
  const pinnedCnv = comparison.getByRole("table", { name: "Pinned CNV" })
  await expect(pinnedCnv.getByRole("columnheader", { name: "Region & Size" })).toBeVisible()
  await expect(pinnedCnv.locator("td[data-column-id=region]")).toHaveText(await cnv.locator("td[data-column-id=region]").innerText(), { useInnerText: true })
  await expect(comparison.getByRole("table", { name: "Pinned somatic SNV" }).locator("tbody tr")).toHaveCount(4)
})
