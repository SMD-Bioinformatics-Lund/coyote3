import { expect, test } from "@playwright/test"
import { installApiFixtures } from "./support/api-fixtures"

for (const theme of ["light", "dark"]) {
  test(`immutable annotation history and historical search in ${theme} mode`, async ({ page }, testInfo) => {
    const writes: unknown[] = []
    await installApiFixtures(page, (path, _url, route) => {
      if (path.endsWith("/auth/whoami")) return { json: {
        username: "synthetic.reviewer", roles: ["superuser"], permissions: [], ui_settings: { theme },
      } }
      if (path.endsWith("/small-variants/finding-1/knowledge")) return { json: {} }
      if (path.endsWith("/small-variants/finding-1/occurrences")) return { json: [] }
      if (path.endsWith("/small-variants/finding-1/review")) return { json: {
        sample: { _id: "sample-1", name: "SYNTHETIC", asp_id: "demo-panel", environment: "testing" },
        variant: { _id: "finding-1", SAMPLE_ID: "sample-1", CHROM: "17", POS: 1, REF: "A", ALT: ["G"], GT: [],
          INFO: { selected_CSQ: { SYMBOL: "TP53", Feature: "NM_1", HGVSp: "p.Arg1Gly" } } },
        latest_classification: { class: 2, is_active: true,
          author: "current.reviewer", time_created: "2026-03-01T10:00:00Z",
          history: [
            { _id: "prior", class: 1, text: "Previous matching interpretation.", author: "previous.reviewer", time_created: "2026-02-01T10:00:00Z", is_active: false },
            { _id: "oldest", class: 3, text: "Original matching interpretation.", author: "first.reviewer", time_created: "2026-01-01T10:00:00Z" },
          ],
        },
        annotations: [], other_classifications: [],
      } }
      if (path.endsWith("/classifications/tier")) {
        writes.push(route.request().postDataJSON())
        return { status: 409, json: { detail: "Annotations are immutable" } }
      }
      if (path.endsWith("/common/search/tiered_variants")) return { json: {
        docs: [
          { _id: "original", variant: "p.Arg1Gly", gene: "TP53", class: 2, nomenclature: "p", is_active: false,
            samples: { "sample-1": { sample_id: "sample-1", name: "SYNTHETIC", sample_name: "SYNTHETIC" } } },
          { _id: "legacy", variant: "p.Arg2Gly", gene: "TP53", class: 1, nomenclature: "p", is_active: false,
            legacy_fallback: true, samples: {} },
        ], assay_choices: [], tier_stats: { total: {}, by_assay: {} },
      } }
    })
    await page.goto("/samples/SYNTHETIC/variant/finding-1")
    await expect(page.getByRole("button", { name: "Tier 2", exact: true })).toHaveAttribute("aria-pressed", "true")
    await expect(page.getByRole("region", { name: "Classification history" })).toContainText("previous.reviewer")
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 })
      await page.getByRole("region", { name: "Classification history" }).scrollIntoViewIfNeeded()
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
      await page.screenshot({ path: testInfo.outputPath(`classification-card-${width}.png`) })
    }
    const history = page.getByRole("region", { name: "Classification history" })
    await expect(history.getByRole("article")).toHaveCount(2)
    await expect(history.getByRole("article").first()).toContainText("Previous matching interpretation.")
    await expect(history.getByRole("article").last()).toContainText("Original matching interpretation.")
    await expect(page.getByRole("button", { name: /deactivate|withdraw/i })).toHaveCount(0)

    await page.goto("/variants/search?search_str=TP53&search_mode=gene")
    const original = page.getByRole("row").filter({ hasText: "p.Arg1Gly" })
    await expect(original.getByRole("link", { name: "SYNTHETIC", exact: true })).toBeVisible()
    await expect(page.getByRole("row").filter({ hasText: "p.Arg2Gly" })).toBeVisible()
    expect(writes).toEqual([])
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 1000 })
      await expect(original).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1)).toBe(true)
      await page.screenshot({ path: testInfo.outputPath(`annotation-history-${width}.png`), fullPage: true })
    }
  })
}
