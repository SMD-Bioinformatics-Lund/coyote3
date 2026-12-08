// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { fireEvent, screen, waitFor } from "@testing-library/react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"
import { beforeEach, describe, expect, it, vi } from "vitest"

import { api } from "@/lib/api"
import { renderWithRouter } from "@/test/render"
import { ChangePassword } from "./ChangePassword"
import { ForgotPassword } from "./ForgotPasswordPage"
import { ResetPassword } from "./ResetPasswordPage"

vi.mock("@/lib/api", () => ({ api: { get: vi.fn(), post: vi.fn(), delete: vi.fn() } }))

describe("password recovery pages", () => {
  beforeEach(() => vi.clearAllMocks())

  it("shows a sign-out failure and its reference on the password-change form", async () => {
    vi.mocked(api.get).mockResolvedValue({ data: { username: "test-user" }, status: 200 })
    vi.mocked(api.delete).mockRejectedValue(new Error("Session service unavailable. Reference: session-test"))
    renderWithRouter(<QueryClientProvider client={new QueryClient()}><ChangePassword /></QueryClientProvider>, "/change-password")
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }))
    expect(await screen.findByText(/Session service unavailable\. Reference: session-test/)).toBeVisible()
  })

  it("submits a password reset request", async () => {
    vi.mocked(api.post).mockResolvedValue({ data: {} } as never)
    renderWithRouter(<ForgotPassword />, "/forgot-password")

    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "coyote4.user" } })
    fireEvent.click(screen.getByRole("button", { name: "Request reset" }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/auth/password/reset/request", { username: "coyote4.user", provider: "auto" },
    ))
    expect(await screen.findByText(/If the account is eligible/i)).toBeVisible()
  })

  it("shows a service error for a failed reset request", async () => {
    vi.mocked(api.post).mockRejectedValue(new Error("Account is locked"))
    renderWithRouter(<ForgotPassword />, "/forgot-password")
    fireEvent.change(screen.getByLabelText("Username"), { target: { value: "locked" } })
    fireEvent.click(screen.getByRole("button", { name: "Request reset" }))
    expect(await screen.findByText("Account is locked")).toBeVisible()
  })

  it("rejects mismatched passwords before calling the API", () => {
    renderWithRouter(<ResetPassword />, "/reset-password?token=TOKEN")
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "first" } })
    fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "second" } })
    fireEvent.click(screen.getByRole("button", { name: "Save password" }))
    expect(screen.getByText("New password and confirmation do not match.")).toBeVisible()
    expect(api.post).not.toHaveBeenCalled()
  })

  it("uses a URL token and confirms a matching password", async () => {
    vi.mocked(api.post).mockResolvedValue({ data: {} } as never)
    renderWithRouter(<ResetPassword />, "/reset-password?token=TOKEN")
    fireEvent.change(screen.getByLabelText("New password"), { target: { value: "new-secret" } })
    fireEvent.change(screen.getByLabelText("Confirm password"), { target: { value: "new-secret" } })
    fireEvent.click(screen.getByRole("button", { name: "Save password" }))

    await waitFor(() => expect(api.post).toHaveBeenCalledWith(
      "/auth/password/reset/confirm", { token: "TOKEN", new_password: "new-secret" },
    ))
    expect(await screen.findByText(/Password updated/)).toBeVisible()
  })
})
