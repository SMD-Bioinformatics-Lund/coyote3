// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it } from "vitest"
import {
  ArtefactFrequencyBadges,
  AnalysisIntentBadges,
  CallerBadges,
  CopyNumberBadge,
  ConsequenceBadges,
  FilterFlagBadges,
  FallbackTierBadge,
  ImpactBadge,
  InfoTooltipBadge,
  PredictionBadge,
  StatusBadges,
  TierBadge,
} from "./variant-ui"
import { FusionCallerBadges, FusionEffectBadge, FusionEvidenceBadges } from "./fusion-ui"

describe("variant UI semantics", () => {
  it("distinguishes same-group suggestions from inherited reference tiers", () => {
    const { rerender } = render(<FallbackTierBadge candidates={[{ class: 2, asp_group: "hematology", diagnosis_id: "mpn", match_level: "parent_group", fallback_eligible: true }]} />)
    expect(screen.getByLabelText("Suggested Tier 2; confirmation required")).toBeVisible()
    expect(screen.getByText("2")).toHaveClass("text-muted-foreground")
    rerender(<FallbackTierBadge candidates={[{ class: 3, asp_group: "myeloid", diagnosis_id: "cll", match_level: "same_group", fallback_eligible: false }]} />)
    expect(screen.getByLabelText("Suggested Tier 3; confirmation required")).toBeVisible()
    expect(screen.getByText("3")).toHaveClass("bg-tier3")
    rerender(<FallbackTierBadge candidates={[{ class: 1, match_level: "other_group" }]} />)
    expect(screen.getByText("-")).toBeVisible()
  })
  it.each([
    [1, "Tier I", "Strong clinical significance"],
    [2, "Tier II", "Potential clinical significance"],
    [3, "Tier III", "Uncertain clinical significance"],
    [4, "Tier IV", "Benign / likely benign"],
    [7, "Tier 7", "Classification"],
  ])("describes tier %s", (tier, heading, description) => {
    render(<TierBadge tier={tier} />)
    fireEvent.focus(screen.getByText(String(tier)))
    expect(screen.getByText(heading)).toBeInTheDocument()
    expect(screen.getByText(description)).toBeInTheDocument()
  })

  it("renders a placeholder for missing and sentinel tiers", () => {
    const { rerender } = render(<TierBadge tier={undefined} />)
    expect(screen.getByText("-")).toBeInTheDocument()
    rerender(<TierBadge tier={999} />)
    expect(screen.getByText("-")).toBeInTheDocument()
  })

  it("uses domain badges for copy-number direction and analysis intent", () => {
    render(
      <>
        <CopyNumberBadge value="gain" />
        <CopyNumberBadge value="loss" />
        <CopyNumberBadge value="normal" />
        <AnalysisIntentBadges somatic="yes" germline />
      </>,
    )

    expect(screen.getByText("gain").closest("[data-slot='table-badge']")).toHaveClass("badge-cnv-gain")
    expect(screen.getByText("loss").closest("[data-slot='table-badge']")).toHaveClass("badge-cnv-loss")
    expect(screen.getByText("normal").closest("[data-slot='table-badge']")).toHaveClass("badge-cnv-normal")
    expect(screen.getByText("somatic")).toHaveClass("badge-somatic")
    expect(screen.getByText("germline")).toHaveClass("badge-germline")
  })

  it("renders all finding state and knowledgebase markers", () => {
    render(
      <StatusBadges
        finding={{
          fp: true,
          blacklist: true,
          override_blacklist: true,
          irrelevant: true,
          interesting: true,
          comments: [{ text: "reviewed" }],
        }}
        gene="TP53"
        hasOncoKbCancerGene
        hasOncoKbActionable
        hasClinPgxGene
        cosmicCancerGenes={["TP53"]}
        clinPgxRecord={{ pharmgkb_accession_id: "PA123", has_cpic_dosing_guideline: true }}
      />,
    )

    for (const name of [
      "False positive",
      "Blacklist override",
      "Irrelevant",
      "Interesting",
      "Has comments",
      "OncoKB public cancer gene",
      "COSMIC Cancer Gene Census: TP53",
      "Historical local OncoKB actionable evidence",
      "ClinPGx gene",
    ]) {
      expect(screen.getByLabelText(name)).toBeInTheDocument()
    }
    expect(screen.queryByLabelText("Blacklisted")).not.toBeInTheDocument()
    expect(screen.getByLabelText("OncoKB public cancer gene")).toHaveAttribute("target", "_blank")
    expect(screen.getByLabelText("ClinPGx gene")).toHaveAttribute("href", expect.stringContaining("PA123"))
  })

  it("shows blacklist and ClinPGx variant annotation states", () => {
    const { rerender } = render(<StatusBadges finding={{ blacklisted: true }} />)
    fireEvent.mouseEnter(screen.getByLabelText("Blacklisted"))
    expect(screen.getByText("This finding matches the center blacklist.", { exact: false })).toBeInTheDocument()

    rerender(
      <StatusBadges
        finding={{}}
        gene="CYP2D6"
        hasClinPgxGene
        clinPgxRecord={{ has_variant_annotation: true }}
      />,
    )
    fireEvent.focus(screen.getByLabelText("ClinPGx gene"))
    expect(screen.getByText("ClinPGx variant annotation")).toBeInTheDocument()
  })

  it("describes CNV artefact frequency and reference-case count", () => {
    render(<ArtefactFrequencyBadges finding={{ AFRQ_PON: 0.125, ACOUNT_PON: 42 }} />)

    const badge = screen.getByLabelText("PON artefact frequency 12.5 percent")
    expect(badge).toHaveTextContent("PON")
    fireEvent.focus(badge)
    expect(screen.getByText("PON artefact frequency")).toBeInTheDocument()
    expect(screen.getByText(/42 matching cases/)).toBeInTheDocument()
    expect(screen.getByText(/does not recalculate/)).toBeInTheDocument()
  })

  it("distinguishes absent artefact frequencies from measured zero", () => {
    render(<ArtefactFrequencyBadges finding={{ AFRQ_NULL: null, AFRQ_EMPTY: "", AFRQ_ZERO: 0 }} />)
    expect(screen.queryByLabelText("NULL artefact frequency 0.0 percent")).not.toBeInTheDocument()
    expect(screen.queryByLabelText("EMPTY artefact frequency 0.0 percent")).not.toBeInTheDocument()
    expect(screen.getByLabelText("ZERO artefact frequency 0.0 percent")).toBeVisible()
  })

  it("renders linked and unlinked informational badges with tooltip context", () => {
    const { rerender } = render(
      <InfoTooltipBadge label="MANE Select" description="Preferred transcript">MANE</InfoTooltipBadge>,
    )
    fireEvent.focus(screen.getByLabelText("MANE Select"))
    expect(screen.getByText("Transcript marker")).toBeInTheDocument()
    expect(screen.getByText("Preferred transcript")).toBeInTheDocument()

    rerender(
      <InfoTooltipBadge label="Reference" description="External reference" href="https://example.test">
        REF
      </InfoTooltipBadge>,
    )
    expect(screen.getByRole("link", { name: "Reference" })).toHaveAttribute("href", "https://example.test")
  })

  it("normalizes, de-duplicates, hides, and describes filter flags", () => {
    render(
      <FilterFlagBadges
        value="PASS,WARN_LOW_QUAL,FAIL_LOW_QUAL,CUSTOM,HIDDEN"
        metadata={{
          exact: {
            FAIL_LOW_QUAL: { label: "Quality", severity: "fail", description: "Insufficient quality." },
            CUSTOM: { label: "Custom review", severity: "info", description: "Center review rule." },
            HIDDEN: { hidden: true },
          },
          prefixes: {
            WARN_: { label: "Quality", severity: "warn", description: "Quality warning." },
          },
        }}
      />,
    )

    expect(screen.getByText("PASS")).toBeInTheDocument()
    expect(screen.getByText("Quality")).toBeInTheDocument()
    expect(screen.getByText("Custom review")).toBeInTheDocument()
    expect(screen.queryByText("HIDDEN")).not.toBeInTheDocument()
    expect(screen.getAllByText("Quality")).toHaveLength(1)

    fireEvent.focus(screen.getByText("Quality"))
    expect(screen.getByText("FAIL_LOW_QUAL")).toBeInTheDocument()
    expect(screen.getByText("Insufficient quality.")).toBeInTheDocument()
  })

  it("omits unknown unconfigured flags and handles an empty flag list", () => {
    const { rerender } = render(<FilterFlagBadges value="UNRECOGNIZED" />)
    expect(screen.getByText("-")).toBeInTheDocument()
    rerender(<FilterFlagBadges value={null} />)
    expect(screen.getByText("-")).toBeInTheDocument()
  })

  it("uses caller-specific flags only for the recorded analysis and caller", () => {
    const metadata = {
      terms: { REVIEW: { label: "Shared review" } },
      caller_options: { snv: ["mutect2"], cnv: ["cnvkit"] },
      callers: {
        snv: { mutect2: { terms: { REVIEW: { label: "SNV review", description: "SNV evidence." } } } },
        cnv: { cnvkit: { terms: { REVIEW: { label: "CNV review" } } } },
      },
    }
    const { rerender } = render(<FilterFlagBadges value="REVIEW" metadata={metadata} analysis="snv" callers={["Mutect-2"]} />)
    expect(screen.getByText("SNV review")).toBeInTheDocument()
    fireEvent.focus(screen.getByText("SNV review"))
    expect(screen.getByText("SNV evidence.")).toBeInTheDocument()
    rerender(<FilterFlagBadges value="REVIEW" metadata={metadata} analysis="cnv" callers={["cnvkit"]} />)
    expect(screen.getByText("CNV review")).toBeInTheDocument()
    rerender(<FilterFlagBadges value="REVIEW" metadata={metadata} analysis="cnv" callers={["mutect2"]} />)
    expect(screen.getByText("Shared review")).toBeInTheDocument()
  })

  it("does not assign or hide ambiguous multi-caller flags", () => {
    const metadata = {
      caller_options: { snv: ["mutect2", "vardict"] },
      callers: { snv: {
        mutect2: { terms: { REVIEW: { label: "Hidden", hidden: true } } },
        vardict: { terms: { REVIEW: { label: "Other" } } },
      } },
    }
    const { rerender } = render(<FilterFlagBadges value="REVIEW" metadata={metadata} analysis="snv" callers={["mutect2", "vardict"]} />)
    expect(screen.getByText("REVIEW")).toBeInTheDocument()
    expect(screen.queryByText("Hidden")).not.toBeInTheDocument()
    rerender(<FilterFlagBadges value="REVIEW" metadata={metadata} analysis="snv" callers={["mutect2", "unknown"]} />)
    expect(screen.getByText("REVIEW")).toBeInTheDocument()
  })

  it.each([
    ["HIGH", "High predicted consequence"],
    ["MODERATE", "Moderate predicted consequence"],
    ["LOW", "Low predicted consequence"],
    ["MODIFIER", "Modifier consequence"],
    ["OTHER", "No VEP impact description"],
  ])("explains %s VEP impact", (impact, description) => {
    render(<ImpactBadge value={impact} />)
    fireEvent.focus(screen.getByText(impact))
    expect(screen.getAllByText(description, { exact: false }).length).toBeGreaterThan(0)
  })

  it.each([
    ["deleterious(0.01)", "Deleterious", "SIFT predicts"],
    ["probably_damaging(0.99)", "Damaging", "PolyPhen predicts a probably damaging"],
    ["possibly_damaging", "Possibly damaging", "possible damaging effect"],
    ["low_confidence", "Low confidence", "low confidence"],
    ["tolerated", "Tolerated", "likely tolerated"],
    ["benign", "Benign", "benign protein effect"],
    ["unclassified", "Prediction", "supporting evidence only"],
  ])("explains prediction %s", (value, label, description) => {
    render(<PredictionBadge value={value} />)
    const [prediction, score] = value.split("(")
    fireEvent.focus(screen.getByText(prediction.replaceAll("_", " ")))
    if (score) expect(screen.getByText(`Score ${score.slice(0, -1)}`)).toBeVisible()
    expect(screen.getByText(label)).toBeInTheDocument()
    expect(screen.getAllByText(description, { exact: false }).length).toBeGreaterThan(0)
  })

  it("renders caller names and no placeholder for an empty caller list", () => {
    const { rerender, container } = render(<CallerBadges value="freebayes,TNSCOPE,freebayes" />)
    expect(screen.getByText("freebayes")).toBeInTheDocument()
    expect(screen.getAllByText("freebayes")).toHaveLength(1)
    expect(screen.getByText("TNSCOPE")).toBeInTheDocument()
    rerender(<CallerBadges value={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it("renders lowercase fusion callers with source help", () => {
    render(<FusionCallerBadges callers="FusionCatcher,STARFUSION,FusionCatcher" />)
    expect(screen.getByText("fusioncatcher")).toBeInTheDocument()
    expect(screen.getByText("starfusion")).toBeInTheDocument()
    expect(screen.getAllByText("fusioncatcher")).toHaveLength(1)
    fireEvent.focus(screen.getByText("fusioncatcher"))
    expect(screen.getByText("Fusion call emitted by FusionCatcher.")).toBeInTheDocument()
  })

  it("treats only the exact in-frame fusion effect as in-frame", () => {
    const { rerender } = render(<FusionEffectBadge effect="in-frame" />)
    fireEvent.focus(screen.getByText("in-frame"))
    expect(screen.getByText("not recalculated by Coyote4", { exact: false })).toBeInTheDocument()

    rerender(<FusionEffectBadge effect="UTR/CDS(truncated)" />)
    fireEvent.focus(screen.getByLabelText("UTR/CDS(truncated)"))
    expect(screen.getByText("treated as out-of-frame", { exact: false })).toBeInTheDocument()
  })

  it("renders every fusion evidence tag with its configured semantic color", () => {
    render(
      <FusionEvidenceBadges
        description="oncogene,cancer,t1,reciprocal,m7"
        metadata={{ important: ["oncogene", "cancer"], context: ["reciprocal"] }}
      />,
    )
    expect(screen.getByText("oncogene")).toBeInTheDocument()
    expect(screen.getByText("cancer")).toBeInTheDocument()
    expect(screen.getByText("t1")).toBeInTheDocument()
    expect(screen.getByText("reciprocal")).toBeInTheDocument()
    expect(screen.getByText("m7")).toBeInTheDocument()
    expect(screen.queryByText("+2")).not.toBeInTheDocument()
  })

  it("uses VEP translations for consequence display and tooltip content", () => {
    render(
      <ConsequenceBadges
        value={["missense_variant", "intron_variant"]}
        translations={{
          missense_variant: { label: "Missense", description: "Protein sequence change.", impact: "MODERATE" },
          intron_variant: { display_name: "Intron", definition: "Located in an intron.", IMPACT: "MODIFIER" },
        }}
      />,
    )
    expect(screen.getByText("Missense")).toBeInTheDocument()
    expect(screen.getByText("Intron")).toBeInTheDocument()
    fireEvent.focus(screen.getByText("Missense"))
    expect(screen.getByText("missense_variant")).toBeInTheDocument()
    expect(screen.getByText("Protein sequence change.")).toBeInTheDocument()
    expect(screen.getByText("MODERATE")).toBeInTheDocument()
  })

  it("supports comma-separated raw consequence labels and empty values", () => {
    const { rerender } = render(<ConsequenceBadges value="splice_acceptor_variant,intron_variant" compact={false} />)
    expect(screen.getByText("splice_acceptor_variant")).toBeInTheDocument()
    expect(screen.getByText("intron_variant")).toBeInTheDocument()
    rerender(<ConsequenceBadges value="" />)
    expect(screen.getByText("-")).toBeInTheDocument()
  })

  it("shows canonical stored descriptions, groups and SO accessions on focus", () => {
    render(<ConsequenceBadges value="missense_variant" translations={{ missense_variant: { short: "missense", desc: "Release-specific definition.", group: "missense", so_term: "SO:0001583", impact: "MODERATE" } }} />)
    fireEvent.focus(screen.getByText("missense"))
    expect(screen.getByText("Release-specific definition.")).toBeInTheDocument()
    expect(screen.getByText("Group: missense")).toBeInTheDocument()
    expect(screen.getByText("Sequence Ontology: SO:0001583")).toBeInTheDocument()
  })
})


it("shows group blacklist evidence without an active blacklist badge", () => {
  render(<StatusBadges finding={{ blacklist_group_match: true }} />)
  expect(screen.getByLabelText("Group blacklist match")).toBeInTheDocument()
  expect(screen.queryByLabelText("Blacklisted")).not.toBeInTheDocument()
})
