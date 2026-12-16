// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { describe, expect, it, vi } from "vitest"
import { sizeStandaloneWindow } from "./standalone-window"

function desktop({ standalone = true, coarse = false, navigation = "navigate" } = {}) {
  const app = {
    outerWidth: 1920, outerHeight: 1080, screenX: -2200, screenY: 440,
    screen: { availWidth: 3840, availHeight: 2080, availLeft: -3840, availTop: 24 },
    performance: { getEntriesByType: () => [{ type: navigation }] },
    matchMedia: (query: string) => ({ matches: query.includes("standalone") ? standalone : coarse }),
    resizeTo: vi.fn<(width: number, height: number) => void>(),
    moveTo: vi.fn<(left: number, top: number) => void>(),
    devicePixelRatio: 1,
  }
  return Object.assign(app, { top: app }) as unknown as typeof app & Window
}

describe("standalone window launch", () => {
  it("enlarges a small window while keeping it inside the current display's work area", () => {
    const app = desktop()
    sizeStandaloneWindow(app)
    const [width, height] = app.resizeTo.mock.calls[0]
    const [left, top] = app.moveTo.mock.calls[0]
    expect(width).toBeGreaterThan(app.outerWidth)
    expect(height).toBeGreaterThan(app.outerHeight)
    expect(width).toBeLessThan(app.screen.availWidth)
    expect(height).toBeLessThan(app.screen.availHeight)
    expect(left).toBeGreaterThanOrEqual(app.screen.availLeft)
    expect(left + width).toBeLessThanOrEqual(0)
    expect(top).toBeGreaterThanOrEqual(app.screen.availTop)
    expect(top + height).toBeLessThanOrEqual(app.screen.availTop + app.screen.availHeight)
  })

  it("respects Retina work-area units and preserves a comfortably sized axis", () => {
    const app = desktop()
    Object.assign(app, { outerWidth: 1100, outerHeight: 980, screenX: 10, screenY: 30, devicePixelRatio: 2 })
    Object.assign(app.screen, { availWidth: 1920, availHeight: 1010, availLeft: 0 })
    sizeStandaloneWindow(app)
    const [width, height] = app.resizeTo.mock.calls[0]
    expect(width).toBeGreaterThan(1100)
    expect(width).toBeLessThan(1920)
    expect(height).toBe(980)
    expect(app.moveTo).not.toHaveBeenCalled()
  })

  it.each([{ standalone: false }, { coarse: true }, { navigation: "reload" }, { navigation: "back_forward" }])(
    "leaves the window alone for %o", options => {
      const app = desktop(options)
      sizeStandaloneWindow(app)
      expect(app.resizeTo).not.toHaveBeenCalled()
      expect(app.moveTo).not.toHaveBeenCalled()
    },
  )

  it("leaves maximized windows and unavailable window bounds alone", () => {
    const app = desktop()
    for (const width of [0, app.screen.availWidth]) {
      Object.assign(app, { outerWidth: width, outerHeight: app.screen.availHeight })
      sizeStandaloneWindow(app)
    }
    expect(app.resizeTo).not.toHaveBeenCalled()
    expect(app.moveTo).not.toHaveBeenCalled()
  })

  it("continues startup when browser policy blocks window management", () => {
    const app = desktop()
    app.resizeTo.mockImplementation(() => { throw new DOMException("Blocked", "SecurityError") })
    expect(() => sizeStandaloneWindow(app)).not.toThrow()
    expect(app.resizeTo).toHaveBeenCalledOnce()
  })
})
