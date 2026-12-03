// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { expect, it } from "vitest"
import { HpaExpressionChart } from "./HpaExpressionChart"

it("preserves the selected measurements across plots and searches all transcripts in a large profile", async () => {
  const user = userEvent.setup()
  const profiles = Array.from({ length: 100 }, (_, i) => ({
    transcript: `TX${i}`,
    tissues: Array.from({ length: i === 99 ? 59 : 60 }, (_, j): [string, number] =>
      [`Tissue_${j}`, j === 59 ? 0 : 0.001]),
  }))
  render(<HpaExpressionChart profiles={profiles} selectedTranscript="TX98" />)
  expect(screen.getByRole("button", { name: "Chord" })).toHaveAttribute("aria-pressed", "true")
  expect(screen.getByRole("table")).toBeVisible()
  await user.selectOptions(screen.getByRole("combobox", { name: "Tissue" }), "Tissue_59")
  expect(screen.getByRole("img", { name: "Chord diagram for TX98 across tissues" })).toBeVisible()
  expect(screen.queryByRole("img", { name: /Dot density/ })).toBeNull()
  await user.click(screen.getByRole("button", { name: "Dot density" }))
  expect(screen.getByRole("img", { name: /Dot density/ })).toBeVisible()
  expect(screen.queryByRole("img", { name: /Chord diagram/ })).toBeNull()
  expect(screen.getByRole("table")).toBeVisible()
  const search = await screen.findByRole("searchbox", { name: "Search transcripts" })
  await user.type(search, "tx9")
  const table = within(screen.getByRole("table"))
  expect(table.queryByText("TX0")).toBeNull()
  expect(within(table.getByRole("row", { name: "TX98 0" })).getByText("0")).toBeVisible()
  expect(table.getByRole("row", { name: "TX99 Not measured" })).toBeVisible()
})

it("previews a ribbon on hover and changes the tissue table only when selected", async () => {
  const user = userEvent.setup()
  render(<HpaExpressionChart profiles={[
    { transcript: "A", tissues: [["blood", 0], ["bone_marrow", 0.02], ["liver", 5]] },
    { transcript: "B", tissues: [["blood", 4.1]] },
  ]} />)
  await user.click(screen.getByRole("button", { name: "Chord" }))
  const ribbon = screen.getByLabelText("bone marrow · 0.02").querySelector("path")!
  await user.hover(ribbon)
  expect(screen.getByRole("tooltip")).toHaveTextContent("bone marrow")
  expect(screen.getByRole("tooltip")).toHaveTextContent("0.02")
  expect(screen.getByRole("combobox", { name: "Tissue" })).toHaveValue("blood")
  expect(screen.getByRole("group", { name: "Expression color scale" })).toHaveTextContent("5")
  await user.click(ribbon)
  await user.unhover(ribbon)
  expect(screen.queryByRole("tooltip")).toBeNull()
  expect(screen.getByRole("combobox", { name: "Tissue" })).toHaveValue("bone_marrow")
  expect(screen.getByRole("row", { name: "B Not measured" })).toBeVisible()
  await user.click(screen.getByText("Transcript values for bone marrow"))
  expect(screen.queryByRole("table")).toBeNull()
})
