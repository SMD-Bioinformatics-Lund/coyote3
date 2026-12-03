// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { describe, expect, it } from "vitest"
import { caseVaf, describeGenotype, ponRows } from "./variant-detail-presentation"

describe("recorded genotype calls", () => {
  it.each([
    ["0/0", "Homozygous REF", "Unphased"],
    ["1|0", "Heterozygous", "Phased"],
    ["2|2", "Homozygous ALT", "Phased"],
    ["1/12", "Heterozygous ALT", "Unphased"],
    ["0/.", "Partial call", "Unphased"],
    [".|1", "Partial call", "Phased"],
    ["./.", "No call", undefined],
    [undefined, "Not recorded", undefined],
    ["1", "Single allele reported", undefined],
    ["0/1/1", "3 alleles reported", undefined],
    ["0/", "Unrecognized call", undefined],
  ])("interprets %s without filling in missing alleles", (gt, label, phase) => {
    const result = describeGenotype(gt)
    expect(result.label).toBe(label)
    expect(result.phase).toBe(phase)
  })
})

describe("case VAF", () => {
  it.each([undefined, null, "", Infinity, -1, 1.01, false])("shows a dash for an invalid case measurement (%s)", (AF) => {
    expect(caseVaf([{ type: "case", AF }, { type: "control", AF: 0.9 }])).toBe("-")
  })
  it("reports the case even when the control has a higher frequency", () => {
    expect(caseVaf([{ type: "control", AF: 0.9 }, { type: "case", AF: 0 }])).toBe("0.0%")
    expect(caseVaf([{ type: "case", AF: "0.125" }])).toBe("12.5%")
    expect(caseVaf([{ type: "control", AF: 0.9 }])).toBe("-")
    expect(caseVaf([])).toBe("-")
  })
})

describe("panel of normals", () => {
  it("keeps the most recent 20 observations in order, preserving zero and missing measurements", () => {
    const observations = [0.7, ...Array(17).fill(0.125), null, 0, 0.5]
    const [row] = ponRows({ freebayes: { NUM: "10/39", VAFS: observations } })
    expect(row.detected).toBe("10/39 (25.6)")
    expect(row.frequencies).toEqual([...Array(17).fill("12.5"), "-", "0.0", "50.0"])
    expect(ponRows({ vardict: {} })[0].frequencies).toEqual([])
  })
})
