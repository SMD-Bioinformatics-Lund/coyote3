// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState } from "react"
import { ruleSectionLabel } from "./clinical-rule-authoring"
import { SegmentedControl } from "@/components/ui/segmented-control"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { MarkdownComposer } from "@/components/comments/MarkdownComposer"
import { icon } from "@/lib/assets"
import type {
  ClinicalRule,
  FactDefinition,
  RuleBlock
} from "./clinical-rules-types"
import { describeCondition, newPredicate } from "./rule-condition-values"
import { ConditionBuilder } from "./RuleConditionBuilder"
import { OutputEditor } from "./RuleOutputEditor"
import { RuleTerminologyEditor } from "./RuleTerminologyEditor"
import { SentenceOutputEditor } from "./SentenceOutputEditor"
import { RuleHelp } from "./RuleHelp"
import { availableConditionPresets, matchingConditionPreset } from "./rule-condition-presets"

export function RuleEditor({ rule, block, facts, controlledValues, change, terminology = {}, sentenceTerminology = {}, useTierSentences, changeTerminology, onTextError, onExample, readOnly = false }: { rule: ClinicalRule; block: RuleBlock; facts: FactDefinition[]; controlledValues: Record<string, string[]>; change: (rule: ClinicalRule) => void; terminology?: Record<string, unknown>; sentenceTerminology?: Record<string, unknown>; useTierSentences?: () => void; changeTerminology?: (terms: Record<string, unknown>) => void; onTextError?: (error: string) => void; onExample?: () => void; readOnly?: boolean }) {
  const [showAdvanced, setAdvanced] = useState(false)
  const advanced = readOnly || showAdvanced
  const scopedFacts = facts.filter((fact) => fact.scopes.includes(block.evaluation.mode))
  const presets = availableConditionPresets(facts)
  const scenario = matchingConditionPreset(rule.condition, facts)
  const custom = Boolean(rule.condition && !scenario)
  return (
    <div className="space-y-5 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="type-body-sm break-words">
          <span className="text-muted-foreground">Write in </span>
          <strong>{ruleSectionLabel(block.section)}</strong>
          {block.analysis && <span> · {block.analysis}</span>}
          {block.analysis_intent && <span> · {block.analysis_intent}</span>}
        </p>
        {!readOnly && <SegmentedControl ariaLabel="Sentence editor" value={advanced ? "advanced" : "guided"}
          items={[{ label: "Guided", value: "guided" }, { label: "Advanced", value: "advanced" }]}
          onValueChange={mode => setAdvanced(mode === "advanced")} />}
      </div>
      <div className="space-y-3">
        <label className="type-label">Clinical rule name<Input className="mt-1" value={rule.name} onChange={(event) => change({ ...rule, name: event.target.value })} /></label>
        <details><summary className="cursor-pointer type-body-sm text-muted-foreground">Rule details and identifier</summary><div className="mt-2 flex items-center gap-2"><label className="type-label flex-1">Rule identifier<Input className="mt-1" value={rule.rule_id} onChange={(event) => change({ ...rule, rule_id: event.target.value })} /></label><RuleHelp label="Stable rule identifiers">Identifiers connect saved rules to revision history and evaluation traces. New starters include the section and rule purpose. Renaming the visible rule does not change its identifier. Keep identifiers stable so revision history and traces remain easy to follow.</RuleHelp></div></details>
      </div>
      {!rule.enabled && <p className="type-body-sm text-muted-foreground">This rule is not included yet. Review its condition and wording, then enable it below to preview the result.</p>}
      <section><div className="mb-2 flex items-center gap-2"><h3 className="type-section-title">1. When this text applies</h3><RuleHelp label="Choose when to include a sentence">No condition means this sentence applies to every report or item in this section. Start with a common scenario, then refine it below. Match all requires every condition; Match any requires at least one. A preset replaces this rule’s existing condition, not its text.</RuleHelp></div>
        {!custom && <label className="type-label block">Start with a common scenario
          <select className="paper-inset mt-1 w-full rounded-lg p-2 type-body"
            value={scenario?.key || ""} onChange={event => {
              const next = presets.find(item => item.key === event.target.value)
              change({ ...rule, condition: next ? structuredClone(next.condition) : null })
            }}>
            <option value="">Always include when enabled</option>
            {presets.map(preset => <option key={preset.key} value={preset.key}>{preset.label}</option>)}
          </select>
        </label>}
        {scenario && <p className="mt-2 type-body-sm text-muted-foreground">{scenario.hint}</p>}
        {custom && rule.condition && <div className="paper-inset space-y-2 rounded-lg p-3 type-body-sm">
          <p className="font-semibold">Custom condition</p>
          <p className="break-words">{describeCondition(rule.condition, facts)}</p>
          {!advanced && <p>Use Advanced to edit this condition. Editing the sentence keeps every check.</p>}
        </div>}
        {advanced && rule.condition && <div className="mt-3">
          <ConditionBuilder value={rule.condition} facts={scopedFacts} allFacts={facts}
            controlledValues={controlledValues} onChange={condition => change({ ...rule, condition })}
            onRemove={() => change({ ...rule, condition: null })} />
        </div>}
        {!rule.condition && <Button type="button" className="clinical-rule-action mt-2"
          data-action="condition" variant="outline" onClick={() => {
            setAdvanced(true)
            change({ ...rule, condition: newPredicate(scopedFacts) })
          }}><icon.plus /> Add condition</Button>}
      </section>
      <section><div className="mb-2 flex items-center gap-2"><h3 className="type-section-title">2. Report text</h3><RuleHelp label="Write the sentence">Write the whole sentence as you want it to appear. Insert assay, selected-list or finding values at the cursor. Paragraph and bullet placement control layout; conditions control whether the sentence appears. Preview with a sample to resolve actual values.</RuleHelp></div>
        {block.analysis === "SNV" && block.evaluation.mode === "once" && useTierSentences && (terminology.tier_summary || sentenceTerminology.tier_summary) ? <div className="mb-3 space-y-2 rounded-lg border border-border p-3"><p className="type-body-sm text-muted-foreground">Write sentences with inline values, or use grouped SNV sentences to describe the counts, genes and VAFs for each tier. Both produce prose; this does not add a table.</p><Button type="button" variant="outline" size="sm" onClick={useTierSentences}>Use grouped SNV sentences</Button><p className="type-body-sm text-muted-foreground">Replaces this rule’s text. Existing shared wording is preserved; missing Swedish wording is added for review.</p></div> : null}
        <label className="type-label mb-3 block">Text placement<select aria-label="Text placement" disabled={["report_header_suffix", "clinical_question"].includes(block.section)} className="paper-inset mt-1 w-full rounded-lg p-2 type-body" value={rule.presentation || "paragraph"} onChange={event => change({ ...rule, presentation: event.target.value as ClinicalRule["presentation"] })}><option value="paragraph">New paragraph</option><option value="continue">Continue previous sentence</option><option value="line">New line</option><option value="bullet">Bullet point</option><option value="numbered">Numbered list item</option></select></label>
        <SentenceOutputEditor key={rule.rule_id} nodes={rule.output} facts={scopedFacts} onChange={output => change({ ...rule, output })} onErrorChange={onTextError} readOnly={readOnly} />
        <details className="mt-3" open={advanced || undefined} key={String(advanced)}><summary className="cursor-pointer type-body-sm text-muted-foreground">Advanced output parts and formatting</summary><div className="mt-2"><OutputEditor nodes={rule.output} facts={scopedFacts} onChange={(output) => change({ ...rule, output })} readOnly={readOnly} /></div></details>
      </section>
      {[...new Set(rule.output.filter(node => node.type === "renderer").map(node => node.name))].map(name => {
        const terms = terminology[name]
        return <details key={name} className="rounded-lg border p-3"><summary className="cursor-pointer font-medium">Edit {name.replaceAll("_", " ")} wording</summary><p className="my-2 text-sm text-muted-foreground">These phrases compose sentences and are shared throughout the rule set. Preserve intentional spaces between fragments and test the resulting sentences.</p>{terms && typeof terms === "object" && !Array.isArray(terms) && changeTerminology ? <RuleTerminologyEditor value={terms as Record<string, unknown>} change={next => changeTerminology({ ...terminology, [name]: next })} readOnly={readOnly} /> : <div className="space-y-2"><p role="alert" className="text-sm text-destructive">No wording is configured for these sentences. Add wording for review or write your own sentence with inline values.</p>{sentenceTerminology[name] && changeTerminology ? <Button type="button" variant="outline" size="sm" onClick={() => changeTerminology({ ...terminology, [name]: structuredClone(sentenceTerminology[name]) })}>Add Swedish sentence wording</Button> : null}</div>}</details>
      })}
      <section className="rounded-lg border border-border p-3"><div className="mb-2 flex items-center gap-2"><h3 className="type-section-title">3. Include and preview</h3><RuleHelp label="Review the complete output">Enable a reviewed rule to include it in the combined preview. Without a sample the preview shows conditional alternatives together; selecting an authorized sample evaluates their conditions and resolves values. Preview does not publish or save a report. Independent review is required before publication.</RuleHelp></div><label className="flex items-center gap-2 type-body-sm"><input type="checkbox" checked={rule.enabled} onChange={(event) => change({ ...rule, enabled: event.target.checked })} /> Include this rule in generated report text</label><p className="mt-2 type-meta text-muted-foreground">Check the complete report text, then test a saved revision with an example or an authorized sample.</p>
        {onExample && !readOnly && <Button type="button" variant="outline" size="sm" className="mt-2"
          onClick={onExample}>Try an example</Button>}
      </section>
      <details><summary className="cursor-pointer type-body-sm text-muted-foreground">Clinical rationale for reviewers</summary><div className="mt-2 space-y-1"><p className="type-label">Clinical rationale</p><MarkdownComposer label="Clinical rationale" compact value={rule.rationale || ""} onChange={value => change({ ...rule, rationale: value || null })} maxLength={null} readOnly={readOnly} /></div></details>
    </div>
  )
}
