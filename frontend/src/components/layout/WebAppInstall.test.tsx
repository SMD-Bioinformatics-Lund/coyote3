// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { act, fireEvent, render, screen } from "@testing-library/react"
import { beforeEach, describe, expect, it, vi } from "vitest"
import { WebAppInstall, WebAppInstallProvider } from "./WebAppInstall"

function offerInstallation(outcome: "accepted" | "dismissed") {
  const prompt = vi.fn().mockResolvedValue(undefined)
  const offer = Object.assign(new Event("beforeinstallprompt", { cancelable: true }), {
    prompt, userChoice: Promise.resolve({ outcome }),
  })
  fireEvent(window, offer)
  return prompt
}

describe("Web app installation", () => {
  beforeEach(() => {
    vi.stubGlobal("isSecureContext", true)
    vi.stubGlobal("matchMedia", () => Object.assign(new EventTarget(), { matches: false }))
  })

  it("retains the offer through sign-in, prompts only on request and consumes a declined offer", async () => {
    const view = render(<WebAppInstallProvider>{null}</WebAppInstallProvider>)
    const prompt = offerInstallation("dismissed")
    view.rerender(<WebAppInstallProvider><WebAppInstall /></WebAppInstallProvider>)
    expect(prompt).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole("button", { name: "Install Coyote4" }))
    fireEvent.click(await screen.findByRole("button", { name: /how to install/i }))
    expect(prompt).toHaveBeenCalledOnce()
    expect(screen.getByText(/Add to Dock/)).toBeVisible()
    fireEvent(window, new Event("appinstalled"))
    expect(screen.queryByRole("button")).not.toBeInTheDocument()
  })

  it("keeps browser instructions usable after a revoked prompt", async () => {
    render(<WebAppInstallProvider><WebAppInstall /></WebAppInstallProvider>)
    const prompt = offerInstallation("accepted")
    prompt.mockRejectedValueOnce(new Error("Unavailable"))
    fireEvent.click(screen.getByRole("button"))
    expect(await screen.findByRole("button", { name: /how to install/i })).toBeVisible()
  })

  it("hides the option when the browser switches into the installed window", () => {
    const display = Object.assign(new EventTarget(), { matches: false })
    vi.stubGlobal("matchMedia", () => display)
    render(<WebAppInstallProvider><WebAppInstall /></WebAppInstallProvider>)
    expect(screen.getByRole("button")).toBeVisible()
    display.matches = true
    act(() => { display.dispatchEvent(new Event("change")) })
    expect(screen.queryByRole("button")).not.toBeInTheDocument()
  })

  it("does not advertise installation on an insecure origin", () => {
    vi.stubGlobal("isSecureContext", false)
    render(<WebAppInstallProvider><WebAppInstall /></WebAppInstallProvider>)
    expect(screen.queryByRole("button")).not.toBeInTheDocument()
  })
})
