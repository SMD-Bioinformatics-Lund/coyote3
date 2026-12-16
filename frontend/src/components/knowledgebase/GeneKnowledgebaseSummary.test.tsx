// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"

import { GeneKnowledgebaseSummary } from "./GeneKnowledgebaseSummary"

describe("GeneKnowledgebaseSummary", () => {
  it("explains a variant-only lookup without implying a gene-level result", () => {
    render(<GeneKnowledgebaseSummary payload={{
      available_sources: ["iarc_tp53", "brca_exchange"],
      sources: { iarc_tp53: { applies_to_gene: true, lookup: "variant-hgvsc" }, brca_exchange: { applies_to_gene: false } },
    }} />)
    expect(screen.getByText("1 source")).toBeVisible()
    expect(screen.getByText(/individual variants by coding HGVS/)).toBeVisible()
    expect(screen.queryByText(/census and/)).not.toBeInTheDocument()
  })

  it("shows configured sources and bounded COSMIC gene context", () => {
    render(
      <GeneKnowledgebaseSummary
        payload={{
          available_sources: ["cosmic", "civic_gene", "iarc_tp53"],
          sources: {
            civic_gene: { id: 1 },
            iarc_tp53: { applies_to_gene: false },
            cosmic: {
              availability: { cancer_gene_census: true, cgc_hallmarks: true },
              gene_census: [{ cosmic_gene_id: "COSG1", role_in_cancer: "TSG", tier: "1" }],
              hallmarks: [{ hallmark: "genome instability" }],
            },
          },
        }}
      />,
    )

    expect(screen.getByRole("img", { name: "COSMIC logo" })).toBeVisible()
    expect(screen.getByRole("img", { name: "CIViC logo" })).toBeVisible()
    expect(screen.queryByText("IARC TP53")).not.toBeInTheDocument()
    expect(screen.getByText("TSG")).toBeVisible()
    expect(screen.getByRole("link", { name: "CGC Tier 1" })).toBeVisible()
    expect(screen.getByText("genome instability")).toBeVisible()
  })
})
