// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState } from "react"
import { useQuery } from "@tanstack/react-query"
import { MarkdownText } from "@/components/comments/MarkdownText"
import { api } from "@/lib/api"
import { displayError } from "@/lib/error-messages"
import type { ClinicalRuleEvaluation } from "@/lib/generated/types.gen"
import type { ClinicalRuleSet, FactDefinition } from "./clinical-rules-types"
import { ruleSectionLabel } from "./clinical-rule-authoring"
import { describeCondition } from "./rule-condition-values"
import { exampleFacts, type Scenario } from "./rule-example-facts"

export function RuleDecisions({ evaluation, draft, facts }: {
  evaluation: ClinicalRuleEvaluation; draft: ClinicalRuleSet; facts: FactDefinition[]
}) {
  const trace = evaluation.trace || []
  return <details className="paper-inset rounded-lg p-3 type-body-sm">
    <summary className="cursor-pointer font-semibold">Why sentences appeared · {trace.filter(row => row.matched).length} of {trace.length} matched</summary>
    <p className="mt-2 text-muted-foreground">Disabled rules, skipped branches and sections without applicable items may have no checks.</p>
    {trace.map((row, index) => {
      const block = draft.blocks.find(item => item.block_id === row.block_id)
      const rule = block?.rules.find(item => item.rule_id === row.rule_id)
      return <div key={index} className="mt-2 space-y-1 break-words border-t border-border pt-2">
        <p className="font-semibold">{rule?.name || row.rule_id} · {row.matched ? "Matched" : "Did not match"}</p>
        {row.item_identity && <p>{row.item_identity}</p>}
        {rule && <p>{rule.condition ? describeCondition(rule.condition, facts) : "Applies unconditionally."}</p>}
        {Boolean(row.missing_facts?.length) && <p className="text-warn">Missing data · {row.missing_facts?.join(", ")}</p>}
        {row.matched && !row.rendered_text && <p>No wording was produced.</p>}
        {row.rendered_text && <MarkdownText text={row.rendered_text} />}
      </div>
    })}
  </details>
}

export function RuleScenarioTest({ draft, facts, saved }: {
  draft: ClinicalRuleSet; facts: FactDefinition[]; saved: boolean
}) {
  const [scenario, setScenario] = useState<Scenario>("empty")
  const [paired, setPaired] = useState(false)
  const [accredited, setAccredited] = useState(false)
  const [selectedList, setSelectedList] = useState(false)
  const [compare, setCompare] = useState(false)
  const input = exampleFacts(draft, scenario, { paired, accredited, selectedList })
  const comparing = compare && draft.status === "draft"
  const versions = useQuery({
    queryKey: ["clinical-comparison", draft.rule_set_id],
    enabled: saved && comparing,
    staleTime: 0,
    queryFn: ({ signal }) => api.get<{ items: ClinicalRuleSet[] }>(
      `/admin/clinical-rule-sets/${encodeURIComponent(draft.rule_set_id)}/versions`,
      { signal, errorNotice: "inline" }).then(response => response.data.items),
    retry: false,
  })
  const published = versions.data?.find(item => item.status === "published" && item.active
    && item.rule_set_id === draft.rule_set_id && item._id !== draft._id)
  const preview = (version: ClinicalRuleSet | undefined) => ({
    queryKey: ["clinical-example", version?._id, version?.revision, input],
    gcTime: 0,
    enabled: saved && Boolean(version),
    queryFn: ({ signal }: { signal: AbortSignal }) => api.post<ClinicalRuleEvaluation>(
      `/admin/clinical-rule-sets/drafts/${version!._id}/preview`, { facts: input },
      { signal, errorNotice: "inline" }).then(response => response.data),
    retry: false,
    refetchOnWindowFocus: false,
  })
  const current = useQuery(preview(draft))
  const previous = useQuery(preview(comparing ? published : undefined))
  const dna = draft.scope.analyte === "dna"
  const sections = current.data?.sections || {}
  const baseline = comparing && previous.isSuccess && !previous.isFetching && versions.isSuccess && !versions.isFetching
    ? previous.data.sections || {} : undefined
  const names = [...new Set([...Object.keys(sections), ...Object.keys(baseline || {})])]
  return <div className="space-y-3 type-body-sm">
    <p className="text-muted-foreground">Synthetic inputs only. No sample is opened and no report is saved. Other facts use empty or default values.</p>
    <label className="type-label block">Example findings
      <select className="paper-inset mt-1 w-full rounded-lg p-2 type-body" value={scenario}
        onChange={event => setScenario(event.target.value as Scenario)}>
        <option value="empty">No reportable findings</option>
        <option value="positive">{dna ? "Tier II SNV · 25% VAF" : "Tier II fusion · 10 spanning reads"}</option>
        <option value="missing">{dna ? "SNV without VAF" : "Fusion without read count"}</option>
      </select>
    </label>
    <label className="flex items-center gap-2"><input type="checkbox" checked={paired}
      onChange={event => setPaired(event.target.checked)} /> Paired control</label>
    <label className="flex items-center gap-2"><input type="checkbox" checked={accredited}
      onChange={event => setAccredited(event.target.checked)} /> Accredited assay</label>
    <label className="flex items-center gap-2"><input type="checkbox" checked={selectedList}
      onChange={event => setSelectedList(event.target.checked)} /> One {dna ? "SNV" : "fusion"} gene list selected</label>
    {draft.status === "draft" && <label className="flex items-center gap-2"><input type="checkbox" checked={compare}
      onChange={event => setCompare(event.target.checked)} /> Compare with published wording</label>}
    {!saved ? <output>Waiting for valid edits to save before testing.</output>
      : current.isFetching ? <output>Testing the saved revision…</output>
      : current.error ? <p role="alert">{displayError(current.error, "This example could not be evaluated.")}</p>
      : current.data && <>
        <h3 className="type-section-title">Example output · revision {draft.revision}</h3>
        {comparing && (versions.isFetching || previous.isFetching ? <output>Checking published wording…</output>
          : versions.error || previous.error ? <p role="alert">Unable to compare the published version.</p>
          : !published ? <p>No active publication for this rule set.</p>
          : <p>Compared with published version {published.content_version} using the same example.</p>)}
        {!names.length && <p>No sentences were produced for this example.</p>}
        {names.map(name => {
          const changed = baseline && JSON.stringify(baseline[name] || []) !== JSON.stringify(sections[name] || [])
          return <div key={name} className="paper-inset space-y-2 break-words rounded-lg p-3">
            <h4 className="font-semibold">{ruleSectionLabel(name)}{baseline && (changed ? " · Changed" : " · Unchanged")}</h4>
            {changed && <><p className="type-label">Published</p>
              <MarkdownText text={baseline[name]?.join("\n\n") || "No wording."} /><p className="type-label">Draft</p></>}
            <MarkdownText text={sections[name]?.join("\n\n") || "No wording."} />
          </div>
        })}
        <RuleDecisions evaluation={current.data} draft={draft} facts={facts} />
      </>}
  </div>
}
