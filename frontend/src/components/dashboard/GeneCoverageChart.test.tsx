// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { fireEvent, render, screen } from "@testing-library/react"
import { expect, it, vi } from "vitest"
import { GeneCoverageChart } from "./GeneCoverageChart"

it("plots both series on the same assay row and retains the exact counts when pinned", async () => {
  const measure = HTMLElement.prototype.getBoundingClientRect
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockImplementation(function (this: HTMLElement) {
    return this.classList.contains("recharts-responsive-container") ? new DOMRect(0, 0, 900, 260) : measure.call(this)
  })
  render(<GeneCoverageChart data={[
    { name: "RNA panel", Covered: 48, Germline: 0 },
    { name: "DNA panel", Covered: 312, Germline: 16 },
  ]} />)
  const covered = await screen.findByRole("button", { name: "RNA panel, Covered genes: 48" })
  const germline = screen.getByRole("button", { name: "RNA panel, Germline genes: 0" })
  const pointY = (mark: HTMLElement) => mark.querySelector("circle")!.getAttribute("cy")
  expect(pointY(covered)).toBe(pointY(germline))
  expect(pointY(covered)).not.toBe(pointY(screen.getByRole("button", { name: "DNA panel, Covered genes: 312" })))
  fireEvent.keyDown(germline, { key: "Enter" })
  fireEvent.blur(germline)
  expect(screen.getByRole("status")).toHaveTextContent("RNA panel · 48 covered · 0 germline")
  expect(germline).toBeInTheDocument()
  fireEvent.keyDown(germline, { key: "Escape" })
  expect(screen.queryByRole("status")).toBeNull()
  const legend = screen.getByRole("button", { name: "Covered genes" })
  fireEvent.click(legend)
  expect(legend).toHaveAttribute("aria-pressed", "true")
})
