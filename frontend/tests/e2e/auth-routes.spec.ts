import { expect, test } from "@playwright/test"

test("login renders configured providers and reports failed sign-in", async ({ page }) => {
  await page.route("**/api/v1/auth/providers", async (route) => {
    await route.fulfill({ json: { providers: ["local", "ldap"] } })
  })
  await page.route("**/api/v1/auth/sessions", async (route) => {
    await route.fulfill({
      status: 401,
      headers: { "X-Request-ID": "login-test-reference" },
      json: { error: "Invalid local credentials." },
    })
  })

  await page.goto("/login")
  await expect(page.getByRole("button", { name: "Local Account" })).toBeVisible()
  await page.getByLabel("Username").fill("clinical.user")
  await page.getByLabel("Password", { exact: true }).fill("wrong-password")
  await page.getByRole("button", { name: "Sign in" }).click()
  const alert = page.getByRole("alert")
  await expect(alert).toContainText("Check your credentials and sign in again.")
  await expect(alert).toContainText("login-test-reference")
  await expect(alert).not.toContainText("Invalid local credentials.")
})

test("password reset route handles a successful API result", async ({ page }) => {
  await page.route("**/api/v1/auth/password/reset/request", async (route) => {
    await route.fulfill({ json: { status: "ok" } })
  })

  await page.goto("/forgot-password")
  await page.getByLabel("Username", { exact: true }).fill("clinical.user")
  await page.getByRole("button", { name: "Request reset" }).click()
  await expect(page.getByText(/If the account is eligible/)).toBeVisible()
})
