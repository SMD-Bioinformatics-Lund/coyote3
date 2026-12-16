import { readFile } from "node:fs/promises"
import { expect, test, type Locator, type Page } from "@playwright/test"
import { installApiFixtures } from "./support/api-fixtures"

const laptop = { width: 1024, height: 664 }
const sizes = [{ width: 360, height: 740 }, laptop, { width: 1440, height: 900 }]

async function setup(page: Page, theme = "light") {
  await installApiFixtures(page, path => {
    if (path.endsWith("/auth/whoami")) return { json: {
      username: "synthetic-admin", roles: ["superuser"], permissions: [],
      ui_settings: { theme, sample_list_layout: "classic", sample_list_modern_view_tried: true },
    } }
    if (path.endsWith("/admin/controls")) return { json: { controls: {
      celery: { enabled: true, sample_ingest_enabled: true, collection_writes_enabled: true, maintenance_enabled: true },
      modules: { dna_analysis_enabled: true, rna_analysis_enabled: true, knowledgebases_enabled: true },
      retention: { audit_events_days: 90 }, curation: { tiering: { small_variant_enabled: true } },
    } } }
    if (path.endsWith("/samples/navigation-counts")) return { json: {
      counts: { "dna:panel:example": 1, "rna:panel:example": 0 },
    } }
    if (path === "/api/v1/samples") return { json: {
      live_samples: [{ _id: "synthetic-1", name: "SYNTHETIC_01", asp_id: "example", asp_category: "dna",
        environment: "production", ingest_status: "ready", data_counts: {} }],
      live_total: 1, done_samples: [], done_total: 0,
    } }
    if (path.endsWith("/service-tokens/options")) return { json: { owners: [], assays: [], operations: [], environments: [] } }
    if (path.endsWith("/query-rule-sets/options")) return { json: { groups: [], assays: [] } }
    if (path.endsWith("/service-tokens") || path.endsWith("rule-sets")) return { json: { items: [] } }
    if (path.endsWith("/configuration-profiles")) return { json: [] }
    if (path.endsWith("/resources/assay-groups")) return { json: { groups: [
      { group_id: "example", display_name: "Example group", is_active: true, system_installed: true },
    ] } }
    if (path.endsWith("/resources/diagnoses")) return { json: { diagnoses: [] } }
    if (path.endsWith("/reports")) return { json: { reports: [], total: 0, page: 1, per_page: 20, has_next: false } }
    if (path.includes("/resources/")) return { json: {
      samples: [], panels: [], genelists: [], assay_configs: [], pagination: { total: 0 },
    } }
    if (path.endsWith("/tiered_variants")) return { json: { docs: [] } }
    if (path.endsWith("/public/contact")) return { json: { contacts: Array.from({ length: 15 }, (_, i) => ({
      label: `Synthetic contact ${i}`, description: "Training center", people: [],
    })) } }
  })
}

async function expand(page: Page) {
  const toggle = page.getByRole("button", { name: "Expand sidebar" })
  await toggle.click()
  await expect(page.getByRole("link", { name: "Contact", exact: true }).first()).toBeVisible()
  await page.locator("#app-sidebar").evaluate(async el => {
    await Promise.all(el.getAnimations().map(animation => animation.finished))
  })
}

async function fits(page: Page) {
  await expect.poll(() => page.getByRole("main").evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
}

async function bounds(locator: Locator) {
  await expect(locator).toBeVisible()
  return locator.evaluate(element => {
    const { top, bottom, left, right, height } = element.getBoundingClientRect()
    return { top, bottom, left, right, center: top + height / 2 }
  })
}

test("table counts and actions align with the input below its persistent label", async ({ page }) => {
  await setup(page)
  for (const [path, label, count, action] of [
    ["/admin/assay-groups", /Search assay groups/, "1 group", "Create group"],
    ["/admin/diagnoses", /Search diagnosis definitions/, "0 diagnoses", "Create diagnosis"],
    ["/reports", /Search reports by sample/, "0 reports", "Export to CSV"],
    ["/admin/configuration-profiles", /Search all columns/, "0 rows", "Export to CSV"],
  ] as const) {
    await page.setViewportSize({ width: 1920, height: 1080 })
    await page.goto(path)
    await expand(page)
    const search = page.getByRole("textbox", { name: label })
    const badge = page.getByText(count, { exact: true })
    const button = page.getByRole("button", { name: action })
    await expect(badge).toBeVisible()
    for (const size of [{ width: 1920, height: 1080 }, laptop, { width: 768, height: 720 }, { width: 360, height: 760 }]) {
      await page.setViewportSize(size)
      await fits(page)
      await expect(async () => {
        const [input, countBox, actionBox] = await Promise.all([search, badge, button].map(bounds))
        for (const box of [countBox, actionBox]) {
          if (size.width === 360) expect(box.top).toBeGreaterThanOrEqual(input.bottom)
          else expect(Math.abs(box.center - input.center)).toBeLessThanOrEqual(1)
        }
      }).toPass({ timeout: 3000 })
    }
  }
})

test("the workspace uses the width beside the sidebar as the same window grows and shrinks", async ({ page }) => {
  await setup(page)
  await page.setViewportSize(laptop)
  await page.goto("/admin/assay-groups")
  await expand(page)
  const main = page.getByRole("main")
  const viewport = page.getByRole("table").locator("..")
  for (const width of [1920, 3840, 2560, 1024]) {
    await page.setViewportSize({ width, height: Math.round(width * 9 / 16) })
    await fits(page)
    await expect(async () => {
      const [space, content] = await Promise.all([main, viewport].map(bounds))
      expect(content.left).toBeGreaterThanOrEqual(space.left)
      expect(content.right).toBeLessThanOrEqual(space.right + 1)
      expect(content.right - content.left).toBeGreaterThan((space.right - space.left) * 0.9)
    }).toPass({ timeout: 3000 })
  }
})

test.describe("high-density workstations", () => {
  test.use({ deviceScaleFactor: 2 })

  test("resizing on a single display reflows the workspace at a stable scale", async ({ page }) => {
    await setup(page)
    const session = await page.context().newCDPSession(page)
    const resize = async (width: number, height: number, screenWidth: number, screenHeight: number) => {
      await session.send("Emulation.setDeviceMetricsOverride", {
        width, height, screenWidth, screenHeight, deviceScaleFactor: 2, mobile: false,
      })
    }
    await resize(3840, 2160, 3840, 2160)
    await page.goto("/admin/assay-groups")
    await expand(page)
    const title = page.getByRole("heading", { name: "Assay groups", exact: true })
    const input = page.getByRole("textbox", { name: "Search assay groups" })
    const action = page.getByRole("button", { name: "Create group" })
    const table = page.getByRole("table").locator("..")
    await expect(table.getByText("Example group", { exact: true })).toBeVisible()
    const measure = async () => ({
      heading: await title.evaluate(el => parseFloat(getComputedStyle(el).fontSize)),
      text: await input.evaluate(el => parseFloat(getComputedStyle(el).fontSize)),
      control: await action.evaluate(el => el.getBoundingClientRect().height),
    })
    const fullScale = await measure()
    const fullTable = await bounds(table)
    for (const [width, height] of [[1568, 864], [1024, 664], [390, 844]]) {
      await resize(width, height, 3840, 2160)
      await fits(page)
      expect(await measure()).toEqual(fullScale)
      expect((await bounds(table)).right).toBeLessThan(fullTable.right)
    }

    // Move the same window to a different display without resizing it.
    await resize(390, 844, 1920, 1080)
    await expect.poll(async () => (await measure()).heading).toBeLessThan(fullScale.heading)
    const compact = await measure()
    expect(compact.control).toBeLessThan(fullScale.control)
    expect(compact.text).toBeLessThanOrEqual(fullScale.text)
    await resize(2560, 1440, 2560, 1440)
    await expect.poll(async () => (await measure()).heading).toBeGreaterThan(compact.heading)
    expect((await measure()).heading).toBeLessThan(fullScale.heading)
  })

  test("panoramic desktops center the table and release the limit on a standard display", async ({ page }) => {
    await setup(page)
    await page.setViewportSize({ width: 3440, height: 1440 })
    await page.goto("/admin/assay-groups")
    await expand(page)
    const main = page.getByRole("main")
    const table = page.getByRole("table").locator("..")
    const wide = await bounds(table)
    for (const width of [3440, 5120]) {
      await page.setViewportSize({ width, height: 1440 })
      await expect(async () => {
        const [space, content] = await Promise.all([main, table].map(bounds))
        expect(content.left - space.left).toBeGreaterThan(100)
        expect(content.left - space.left).toBeCloseTo(space.right - content.right, 0)
        expect(content.right - content.left).toBeCloseTo(wide.right - wide.left, 0)
      }).toPass({ timeout: 3000 })
    }
    await page.setViewportSize({ width: 3840, height: 2160 })
    await expect.poll(async () => {
      const box = await bounds(table)
      return box.right - box.left
    }).toBeGreaterThan(wide.right - wide.left)
  })

  for (const populated of [false, true]) {
    test(`variant review cards line up with ${populated ? "a rendered chart" : "no observations"}`, async ({ page }) => {
      await setup(page)
      await page.route("**/dashboard/metrics/**", route => route.fulfill({ json: populated ? {
        tier_stats: { total: { tier1: 2, tier2: 3 } },
        variant_stats: { by_variant_class: { SNV: 5 } },
      } : {} }))
      await page.setViewportSize({ width: 1920, height: 1080 })
      await page.goto("/")
      await expand(page)
      const review = page.locator("section").filter({ has: page.getByRole("heading", { name: "Variant Review" }) })
      const classes = review.getByText("Small Variant Classes", { exact: true }).locator("..")
      const tier = review.locator(".chart-panel, .dashboard-subcard").filter({ hasText: "Tier distribution" })
      if (populated) await expect(tier.locator(".recharts-pie-sector path").first()).toBeVisible()
      else await expect(tier.getByText(/No tier data/)).toBeVisible()
      for (const size of [{ width: 1920, height: 1080 }, laptop]) {
        await page.setViewportSize(size)
        await expect(async () => {
          const [chart, types, last] = await Promise.all([
            tier, classes, review.getByText("Benign (Tier 4)", { exact: true }).locator(".."),
          ].map(bounds))
          expect(chart.left).toBeGreaterThan(last.right)
          expect(types.left).toBeGreaterThan(chart.right)
          expect(chart.top).toBe(types.top)
          expect(chart.bottom).toBe(types.bottom)
          expect(chart.bottom).toBe(last.bottom)
        }).toPass({ timeout: 3000 })
      }
      await page.setViewportSize({ width: 390, height: 844 })
      await fits(page)
      await expect.poll(async () => (await bounds(classes)).top - (await bounds(tier)).bottom).toBeGreaterThan(0)
    })
  }

  test("adjacent review panels share their edges and stack without overlap on resize", async ({ page }) => {
    await setup(page)
    await page.setViewportSize({ width: 1920, height: 1080 })
    await page.goto("/admin/clinical-rules/testing")
    await expand(page)
    await expect(page.getByText(/No testable rule sets/)).toBeVisible()
    const sections = ["Compatible samples", "Generated report text"].map(name =>
      page.locator("section").filter({ has: page.getByRole("heading", { name }) }))
    const [samples, report] = await Promise.all(sections.map(bounds))
    expect(samples.right).toBeLessThan(report.left)
    expect(samples.top).toBe(report.top)
    expect(samples.bottom).toBe(report.bottom)
    await page.setViewportSize({ width: 390, height: 844 })
    await fits(page)
    await expect.poll(() => sections[0].or(sections[1]).evaluateAll(([first, second]) =>
      second.getBoundingClientRect().top - first.getBoundingClientRect().bottom,
    )).toBeGreaterThan(0)
  })
})

for (const size of sizes) {
  test(`all task switches can be changed independently at ${size.width}×${size.height}`, async ({ page }) => {
    await page.setViewportSize(size)
    await setup(page)
    await page.goto("/admin/controls")
    if (size.width >= 768) await expand(page)
    const family = page.locator("section").filter({ has: page.getByRole("heading", { name: "Celery Task Families" }) })
    const switches = family.getByRole("switch")
    await expect(switches).toHaveCount(4)
    await fits(page)
    for (const toggle of await switches.all()) {
      await expect(toggle).toBeEnabled()
      const target = await toggle.evaluate(element => {
        const box = element.getBoundingClientRect()
        const card = element.closest("section")!.getBoundingClientRect()
        return box.left >= card.left && box.right <= card.right && box.width >= 40 && box.height >= 32
      })
      expect(target).toBe(true)
      await toggle.click()
      await expect(toggle).not.toBeChecked()
      await toggle.press("Space")
      await expect(toggle).toBeChecked()
    }
  })

  test(`tables and the query editor fit the available space at ${size.width}×${size.height}`, async ({ page }) => {
    await page.setViewportSize(size)
    await setup(page)
    await page.goto("/samples")
    if (size.width >= 768) await expand(page)
    await expect(page.getByRole("link", { name: "SYNTHETIC_01", exact: true })).toBeVisible()
    await expect(page.getByRole("textbox", { name: "Search samples" })).toBeVisible()
    for (const name of [/^dna$/i, /^rna$/i, /Notifications/, /User menu/]) {
      await page.getByRole("button", { name }).click({ trial: true })
    }
    await fits(page)
    if (size.width < 768) {
      await expand(page)
      await page.keyboard.press("Escape")
      await expect(page.getByRole("button", { name: "Expand sidebar" })).toBeFocused()
    }
    await page.goto("/admin/ui-routes")
    if (size.width >= 768) await expand(page)
    const table = page.getByRole("table")
    await table.getByRole("button", { name: "Route", exact: true }).click()
    await expect(table.getByRole("columnheader", { name: "Route", exact: true })).toHaveAttribute("aria-sort", /ascending|descending/)
    await fits(page)
    expect(await table.evaluate(el => el.scrollWidth <= el.parentElement!.clientWidth + 1)).toBe(true)
    await page.goto("/admin/query-rules")
    if (size.width >= 768) await expand(page)
    await expect(page.getByRole("combobox", { name: "Assay group", exact: true })).toBeVisible()
    await page.getByRole("button", { name: /^Conditions/ }).click()
    await expect(page.getByRole("combobox", { name: /Exception list/ })).toBeVisible()
    await fits(page)
    for (const name of ["Query-rule navigation", "Query-rule editor", "Query policy preview"]) {
      expect(await page.getByLabel(name, { exact: true }).evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
    }
  })
}

test("opening another route starts at the top and Back restores each originating entry", async ({ page }) => {
  await page.setViewportSize(laptop)
  await setup(page)
  for (const [path, destination] of [
    ["/about", "Contact and Support"], ["/admin", "Service tokens"],
  ]) {
    await page.goto(path)
    await expand(page)
    const main = page.getByRole("main")
    const link = path === "/about" ? page.getByRole("navigation").getByRole("link", { name: "Contact" })
      : main.getByRole("link", { name: /Service tokens/ })
    await expect(main.getByRole("heading", { level: 1 })).toBeVisible()
    if (path === "/about") await main.evaluate(el => { el.scrollTop = 180 })
    else await link.evaluate(el => el.scrollIntoView({ block: "center" }))
    await expect.poll(() => main.evaluate(el => el.scrollTop)).toBeGreaterThan(0)
    const previous = await main.evaluate(el => el.scrollTop)
    await link.click()
    await expect(main.getByRole("heading", { name: destination, exact: true })).toBeInViewport()
    await expect(main).toHaveJSProperty("scrollTop", 0)
    await page.goBack()
    await expect(main).toHaveJSProperty("scrollTop", previous)
  }
})

for (const theme of ["light", "dark"]) {
  test(`selected labels remain readable when hovered in ${theme} mode`, async ({ page }) => {
    await page.setViewportSize(laptop)
    await setup(page, theme)
    for (const path of ["/admin/assay-diagnoses", "/admin/configuration-profiles"]) {
      await page.goto(path)
      await expand(page)
      const selected = path.endsWith("assay-diagnoses")
        ? page.getByRole("tab", { name: "Assay associations" })
        : page.getByRole("button", { name: "Reusable profiles", pressed: true })
      await expect(selected).toBeVisible()
      await expect(page.locator("html")).toHaveClass(new RegExp(theme))
      await selected.hover()
      const contrast = await selected.evaluate(async el => {
        await Promise.all(el.getAnimations().map(animation => animation.finished))
        // Segmented tabs paint their background on a sliding indicator.
        const background = el.parentElement?.querySelector(".segmented-control-indicator") ?? el
        const ctx = document.createElement("canvas").getContext("2d")!
        const luminance = (color: string) => {
          ctx.fillStyle = color
          ctx.fillRect(0, 0, 1, 1)
          const [r, g, b] = Array.from(ctx.getImageData(0, 0, 1, 1).data, channel => {
            const v = channel / 255
            return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
          })
          return r * 0.2126 + g * 0.7152 + b * 0.0722
        }
        const a = luminance(getComputedStyle(background).backgroundColor)
        const b = luminance(getComputedStyle(el).color)
        return (Math.max(a, b) + 0.05) / (Math.min(a, b) + 0.05)
      })
      expect(contrast).toBeGreaterThanOrEqual(4.5)
      expect(await page.getByRole("combobox").first().evaluate(el => el.clientHeight)).toBeGreaterThanOrEqual(30)
    }
  })
}

test("assay and rule selection explain missing prerequisites and fit neighboring fields", async ({ page }) => {
  await page.setViewportSize(laptop)
  await setup(page)
  for (const [path, search, prerequisite] of [
    ["assay-diagnoses", "Search assays", /assay must be installed/i],
    ["clinical-rules/testing", "Search samples", /save a clinical rule set/i],
  ] as const) {
    await page.goto("/admin/" + path)
    await expand(page)
    await expect(page.getByText(prerequisite)).toBeVisible()
    const inputHeight = await page.getByRole("textbox", { name: search }).evaluate(el => el.offsetHeight)
    const selectHeight = await page.getByRole("combobox").evaluate(el => el.offsetHeight)
    expect(selectHeight).toBeGreaterThanOrEqual(inputHeight - 2)
    await fits(page)
  }
})

test("empty registries retain their identity columns and distinguish filtering from initial setup", async ({ page }) => {
  await page.setViewportSize(laptop)
  await setup(page)
  for (const [path, column, prerequisite] of [
    ["samples", "Name", "No samples yet"], ["asp", "Assay", "No assays yet"],
    ["genelists", "Gene list", "No gene lists yet"], ["aspc", "Configuration", "No configurations yet"],
  ]) {
    await page.goto("/admin/" + path)
    await expand(page)
    const identity = page.getByRole("columnheader", { name: column, exact: true })
    await expect(identity).toBeVisible()
    await expect(page.getByText(prerequisite, { exact: false })).toBeInViewport()
    await page.getByRole("textbox", { name: /^Search / }).first().fill("unmatched")
    await expect(page.getByText(/No records match/)).toBeVisible()
    await expect(identity).toBeVisible()
  }
})

test("an unapplied variant search does not report a failed search", async ({ page }) => {
  await setup(page)
  await page.goto("/variants/search")
  await page.getByRole("textbox", { name: "Search tiered findings" }).fill("BRAF")
  await expect(page.getByText(/Enter a finding or gene/)).toBeVisible()
  await page.getByRole("button", { name: "Search", exact: true }).click()
  await expect(page.getByText(/No tiered findings match/)).toBeVisible()
  await page.getByRole("button", { name: "Clear", exact: true }).click()
  await expect(page.getByText(/Enter a finding or gene/)).toBeVisible()
})

test("configuration transfer has a keyboard path and fits the open sidebar", async ({ page }) => {
  await page.setViewportSize(laptop)
  await setup(page, "dark")
  await page.goto("/admin/controls")
  await expand(page)
  const nav = page.locator("#app-sidebar").getByRole("link", { name: "Knowledgebases", exact: true })
  await expect(nav).toBeVisible()
  expect(await nav.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  const toolbar = page.getByRole("region", { name: "Controls configuration" })
  await toolbar.getByRole("button", { name: "Import JSON" }).focus()
  await page.keyboard.press("Tab")
  const metadata = toolbar.getByRole("checkbox", { name: "Include metadata" })
  await expect(metadata).toBeFocused()
  await page.keyboard.press("Space")
  await expect(metadata).toBeChecked()
  await page.keyboard.press("Tab")
  await expect(toolbar.getByRole("button", { name: "Export JSON" })).toBeFocused()
  await page.setViewportSize({ width: 826, height: 604 })
  await fits(page)
  await expect(metadata).toBeChecked()
  await page.goto("/admin/query-rules")
  await expect(page.getByRole("region", { name: "Query rule configuration" }).getByRole("button", { name: "Import JSON" })).toBeVisible()
})

test("a long sample identifier survives sorting, keyboard scrolling and export", async ({ page }) => {
  await page.setViewportSize(laptop)
  await setup(page)
  const longName = "SYNTHETIC_" + "LONG".repeat(22)
  await page.route("**/resources/samples?*", route => route.fulfill({ json: {
    samples: [
      { _id: "long", name: longName, asp_id: "research-panel", case_id: "CASE_ONE", case_clarity_id: "CASE_A",
        control_id: "CONTROL_ONE", control_clarity_id: "CONTROL_B", environment: "validation", asp_category: "dna",
        asp_group: "example", diagnosis_id: "base", ingest_status: "ready", paired: true, reported: false },
      { _id: "short", name: "ALPHA", asp_id: "another-panel", case_id: "CASE_TWO", paired: true, reported: false },
    ], pagination: { total: 2 },
  } }))
  await page.goto("/admin/samples")
  await expand(page)
  const viewport = page.getByRole("region", { name: /Scrollable table of/ })
  await expect(viewport.getByText(longName, { exact: true })).toBeVisible()
  await viewport.getByRole("button", { name: "Name", exact: true }).click()
  await expect(viewport.getByRole("columnheader", { name: "Name", exact: true })).toHaveAttribute("aria-sort", "ascending")
  await expect(viewport.getByRole("row").nth(1)).toContainText("ALPHA")
  await viewport.focus()
  await page.keyboard.press("ArrowRight")
  await expect.poll(() => viewport.evaluate(el => el.scrollLeft)).toBeGreaterThan(0)
  await viewport.getByRole("link", { name: "View long", exact: true }).focus()
  await expect(viewport.getByRole("link", { name: "View long", exact: true })).toBeInViewport()
  await fits(page)
  const download = page.waitForEvent("download")
  await page.getByRole("button", { name: "Export to CSV" }).click()
  const csv = await readFile((await (await download).path())!, "utf8")
  expect(csv).toContain(longName)
  expect(csv).toContain("ALPHA")
  await page.setViewportSize({ width: 360, height: 740 })
  await fits(page)
})

test("roles expose the remaining permissions and a named view action with a keyboard", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 })
  await setup(page, "dark")
  const permissions = Array.from({ length: 12 }, (_, index) => "synthetic:permission_" + index)
  await page.route("**/api/v1/roles**", route => route.fulfill({ json: {
    roles: [{ role_id: "reviewer", label: "Synthetic reviewer", permissions }],
  } }))
  await page.goto("/admin/roles")
  const table = page.getByRole("table")
  const remaining = table.getByText(permissions[11], { exact: true })
  await expect(table.getByText(permissions[0], { exact: true })).toBeVisible()
  await expect(remaining).toBeHidden()
  await table.getByText(/^More \(/).press("Enter")
  await expect(remaining).toBeVisible()
  const view = table.getByRole("link", { name: "View reviewer" })
  await page.keyboard.press("Tab")
  await expect(view).toBeFocused()
  await expect(page.getByRole("tooltip")).toContainText("View reviewer")
  await page.keyboard.press("Escape")
  await expect(page.getByRole("tooltip")).toHaveCount(0)
  await fits(page)
})

test("an empty TP53 cohort explains missing plots without offering blank downloads", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 })
  await setup(page)
  await page.route("**/common/gene/TP53/cohort-summary", route => route.fulfill({ json: {
    summary: { profiled_samples: 0, finding_samples: 0, reported_observations: 0, unique_findings: 0, prevalence_percent: null },
    denominator: { ready_samples_considered: 0 }, assays: [], tier_counts: { "1": 0 },
    analysis_type_counts: {}, sex_distribution: [], recurrent_findings: [], samples: [],
    knowledgebase: { available_sources: ["iarc_tp53"], sources: { iarc_tp53: { applies_to_gene: true, lookup: "variant-hgvsc" } } },
  } }))
  await page.goto("/variants/gene-cohort?gene=TP53")
  await expect(page.getByText("1 source", { exact: true })).toBeVisible()
  const plots = page.getByRole("region", { name: "Cohort visual summary" })
  await expect(plots.getByText(/No tiered observations/)).toBeVisible()
  await expect(plots.getByRole("button", { name: /Export/i })).toHaveCount(0)
  await fits(page)
})

test("empty catalog pages give prerequisites instead of impossible selections", async ({ page }) => {
  await setup(page)
  await page.route("**/public/assay-catalog/offerings", route => route.fulfill({ json: { offerings: [], navigation: [] } }))
  await page.route("**/public/assay-catalog-matrix/context?*", route => route.fulfill({ json: { columns: [], genes: [], matrix: {} } }))
  await page.goto("/public/catalog/compare")
  await expect(page.getByRole("heading", { name: "No published services" })).toBeVisible()
  await expect(page.getByRole("textbox", { name: /assays to compare/i })).toHaveCount(0)
  await expect(page.getByText(/Select at least two/)).toHaveCount(0)
  await page.goto("/public/matrix")
  await expect(page.getByRole("heading", { name: "No analyses available" })).toBeVisible()
  await expect(page.getByText(/assigned gene list/)).toBeVisible()
  await expect(page.getByRole("table")).toHaveCount(0)
})

test("a failed rule list can be retried without showing a false empty state", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 780 })
  await setup(page, "dark")
  let available = false
  await page.route("**/admin/query-rule-sets", route => route.fulfill(available
    ? { json: { items: [] } }
    : { status: 500, json: { detail: "Synthetic failure" } }))
  await page.goto("/admin/query-rules/testing")
  const panel = page.getByRole("region", { name: "Query version selection" })
  await expect(panel.getByRole("alert")).toBeVisible({ timeout: 15000 })
  await expect(panel.getByText(/No saved versions/)).toHaveCount(0)
  await fits(page)
  available = true
  await panel.getByRole("button", { name: "Retry" }).press("Enter")
  await expect(panel.getByText(/No saved versions/)).toBeVisible()
  await expect(panel.getByRole("alert")).toHaveCount(0)
})

test("saved reports retain a visible search label and distinguish a search from the empty library", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 })
  await setup(page)
  await page.goto("/reports")
  await expect(page.getByText(/Reports appear here/)).toBeVisible()
  await page.getByRole("textbox", { name: /Search reports/ }).fill("synthetic")
  await expect(page.getByText(/Search reports by sample/)).toBeVisible()
  await expect(page.getByText(/No saved reports match/)).toBeVisible()
  await expect(page.getByText(/Showing 0[-–]0/)).toHaveCount(0)
  await fits(page)
})

test.describe("touch targets", () => {
  test.use({ hasTouch: true, deviceScaleFactor: 2 })

  test("token and rule fields stay aligned on a narrow touch screen", async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 780 })
    await setup(page, "dark")
    for (const [path, field] of [
      ["service-tokens", "Name"],
      ["clinical-rules/testing", "Search samples"],
      ["assay-diagnoses", "Search assays"],
    ]) {
      await page.goto("/admin/" + path)
      const input = page.getByRole("textbox", { name: field, exact: true })
      const select = page.getByRole("combobox").first()
      await expect(input).toBeVisible()
      await expect(select).toBeVisible()
      const inputHeight = await input.evaluate(el => el.getBoundingClientRect().height)
      const selectHeight = await select.evaluate(el => el.getBoundingClientRect().height)
      expect(Math.min(inputHeight, selectHeight)).toBeGreaterThanOrEqual(40)
      expect(Math.abs(inputHeight - selectHeight)).toBeLessThanOrEqual(1)
      await fits(page)
    }
  })
})
