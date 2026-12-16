// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { ClinicalRuleSet } from "./clinical-rules-types"

export type Scenario = "empty" | "positive" | "missing"

/** Supply fictional prepared facts only. The server evaluates every condition and output. */
export function exampleFacts(draft: ClinicalRuleSet, scenario: Scenario, options: {
  paired: boolean; accredited: boolean; selectedList: boolean
}) {
  const { paired, accredited, selectedList } = options
  const { asp_id, diagnosis_id, analyte, language } = draft.scope
  const scope = { asp_id, diagnosis_id, environment: "testing", asp_category: analyte }
  const dna = analyte === "dna"
  const positive = scenario !== "empty"
  const measured = scenario === "positive"
  const gene = "DEMO1"
  const analysis = dna ? "snv" : "fusion"
  const genes = dna ? [gene] : [gene, "DEMO2"]
  const list = { isgl_id: "synthetic_list", name: "Example list", displayname: "Example gene list",
    list_type: [analysis], selected_for: [analysis], genes, gene_count: genes.length }
  const finding = dna
    ? { kind: "snv", gene, genes, tier: 2, case_vaf: measured ? 0.25 : null,
      case_vaf_percent: measured ? 25 : null }
    : { kind: "fusion", gene, genes, fusion_gene_1: gene,
      fusion_gene_2: "DEMO2", tier: 2, fusion_spanning_reads: measured ? 10 : null }
  return {
    sample: { ...scope, name: "SYNTHETIC_PREVIEW", paired },
    asp: { asp_id, asp_category: analyte, accredited, display_name: "Example assay" },
    aspc: { ...scope, aspc_id: [asp_id, diagnosis_id, "testing"].join("::"),
      reporting: { language, report_sections: Object.keys(draft.analysis_declarations) } },
    applied_gene_lists: selectedList ? [list] : [],
    gene_lists: { [analysis]: selectedList ? {
      ids: [list.isgl_id], names: [list.name], display_names: [list.displayname], genes, gene_count: genes.length,
    } : {} },
    findings: positive ? [finding] : [],
    aggregates: positive ? {
      finding_count: 1, has_reportable_findings: true, tier_2_count: 1,
      snv_count: dna ? 1 : 0, fusion_count: dna ? 0 : 1, has_tiered_snvs: dna,
      tier_summaries: dna ? [{ tier: 2, finding_count: 1,
        genes: [{ gene, vaf_percentages: measured ? ["25%"] : [] }] }] : [],
    } : {},
  }
}
