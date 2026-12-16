import { expect, test } from "@playwright/test"
import { installApiFixtures } from "./support/api-fixtures"

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test(`loading remains labelled and respects ${reducedMotion} motion`, async ({ page }, testInfo) => {
    const theme = reducedMotion === "reduce" ? "dark" : "light"
    await page.emulateMedia({ reducedMotion, colorScheme: theme })
    let release!: () => void
    let holdRefresh = false
    const pending = new Promise<void>(resolve => { release = resolve })
    await installApiFixtures(page, async path => {
      if (path.endsWith("/auth/whoami")) return { json: {
        username: "synthetic-admin", roles: ["superuser"], permissions: [], ui_settings: { theme },
      } }
      if (path === "/api/v1/users") return { json: { users: [], roles: {} } }
      if (path === "/api/v1/users/session-activity" && holdRefresh) await pending
    })

    try {
      await page.goto("/admin/users")
      const activity = page.getByRole("region", { name: "Login activity" })
      const refresh = activity.getByRole("button", { name: "Refresh", exact: true })
      await expect(refresh).toBeEnabled()
      holdRefresh = true
      await refresh.click()
      const loading = page.getByRole("status", { name: "Loading", exact: true })
      await expect(loading).toBeVisible()
      await expect(loading).toHaveText("Loading")
      const artwork = loading.locator('svg[aria-hidden="true"]')
      await expect.poll(() => artwork.locator("use").evaluate((animal: SVGUseElement) =>
        animal.getBBox().width,
      )).toBeGreaterThan(0)
      const waves = artwork.locator("path")
      const visibleWaves = () => waves.evaluateAll(paths => paths
        .filter(path => Number(getComputedStyle(path).opacity) > 0)
        .map(path => {
          const box = path.getBoundingClientRect()
          return { x: box.x + box.width / 2, y: box.y + box.height / 2, width: box.width }
        }))
      if (reducedMotion === "reduce") {
        expect(await artwork.evaluate(el => el.getAnimations({ subtree: true }).length)).toBe(0)
        expect(await visibleWaves()).toHaveLength(5)
      } else {
        // Sample the actual timeline without waiting for a particular paint.
        const seek = async (cycle: number) => {
          await artwork.evaluate((el, cycle) => {
            for (const motion of el.getAnimations({ subtree: true })) {
              motion.pause()
              motion.currentTime = Number(motion.effect!.getTiming().duration) * cycle
            }
          }, cycle)
          return visibleWaves()
        }
        const [first] = await seek(0.02)
        expect(await seek(0.22)).toHaveLength(3)
        const peak = await seek(0.45)
        expect(peak).toHaveLength(5)
        expect(peak[0].width).toBeGreaterThan(first.width)
        expect(peak[0].x).toBeGreaterThan(first.x)
        expect(peak[0].y).toBeLessThan(first.y)
        expect(await seek(1.02)).toHaveLength(1)
        await seek(1.45)
      }
      await page.screenshot({ path: testInfo.outputPath("loading.png") })
    } finally {
      release()
    }
    await expect(page.getByRole("heading", { name: "Users", exact: true })).toBeVisible()
    await expect(page.locator(".global-loader")).toHaveCount(0)
  })
}
