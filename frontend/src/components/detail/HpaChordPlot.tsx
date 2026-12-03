// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState } from "react"

type ExpressionColumn = { tissue: string; measurements: Map<string, number> }

type PlotSelection = { columns: ExpressionColumn[]; transcript: string; tissue: string }
const tissueName = (tissue: string) => tissue.replaceAll("_", " ")

function polar(angle: number, radius: number) {
  return `${Math.cos(angle) * radius} ${Math.sin(angle) * radius}`
}

// Sequential expression scale shared by the ribbons and the legend.
const heatColors = ["#61439b", "#a03991", "#d35271", "#ef8651", "#edbd43"]

function heatColor(fraction: number) {
  const position = fraction * (heatColors.length - 1)
  const index = Math.min(Math.floor(position), heatColors.length - 2)
  return `color-mix(in srgb, ${heatColors[index + 1]} ${(position - index) * 100}%, ${heatColors[index]})`
}

/** One transcript sector feeds a separate sector for each tissue with a positive measurement. */
export function HpaChordPlot({ columns, transcript, tissue, onTissue }: PlotSelection & {
  onTissue: (tissue: string) => void
}) {
  const [hovered, setHovered] = useState<string | null>(null)
  const preview = hovered === null ? undefined : columns.find(column => column.tissue === hovered)
  const values = columns.map(column => column.measurements.get(transcript))
  const max = values.reduce<number>((largest, value) => Math.max(largest, value ?? 0), 0)
  const weights = values.map(value => max && value ? value / max : 0)
  const sum = weights.reduce((total, weight) => total + weight, 0)
  const step = Math.PI / columns.length
  const gap = Math.min(0.022, step * 0.14)
  const sourceStart = Math.PI * 0.65
  const sourceSpan = Math.PI * 0.70
  let sourceEnd = sourceStart + sourceSpan
  return <>
    <figcaption className="type-meta text-muted-foreground">Ribbon width and color show expression within this transcript. Hover to inspect a tissue or click to select it.</figcaption>
    <div className="relative">
      {preview && <div role="tooltip" className="pointer-events-none absolute start-1 top-1 z-10 max-w-[55%] rounded-md border border-border bg-card px-2 py-1 text-foreground shadow-sm">
        <div className="type-body-sm font-semibold">{tissueName(preview.tissue)}</div>
        <div className="type-meta">Expression · {preview.measurements.get(transcript) ?? "Not measured"}</div>
      </div>}
      <svg className="hpa-chord" viewBox="-180 -115 360 230" role="img" aria-label={`Chord diagram for ${transcript} across tissues`}>
        <path d={`M ${polar(sourceStart, 91)} A 91 91 0 0 1 ${polar(sourceStart + sourceSpan, 91)}`}
          fill="none" stroke="var(--primary)" strokeWidth="8" />
        <text x="-99" y="0" textAnchor="end" fill="var(--foreground)" fontSize="9">Transcript</text>
        {columns.map(({ tissue: name }, i) => {
          const start = -Math.PI / 2 + i * step + gap
          const end = start + step - 2 * gap
          const middle = (start + end) / 2
          const weight = weights[i]
          const halfWidth = (end - start) * weight / 2
          const previous = sourceEnd
          if (weight) sourceEnd -= sourceSpan * weight / sum
          const highlighted = name === (hovered ?? tissue)
          const value = values[i]
          const color = weight > 0 ? heatColor(weight) : "var(--muted-foreground)"
          return <g key={name} aria-label={`${tissueName(name)} · ${value ?? "Not measured"}`}
            onPointerEnter={event => { if (event.pointerType !== "touch") setHovered(name) }}
            onPointerLeave={() => setHovered(null)}
            onClick={() => onTissue(name)} className="cursor-pointer">
            {weight > 0 && <path d={`M ${polar(previous, 87)} A 87 87 0 0 0 ${polar(sourceEnd, 87)}
              Q 0 0 ${polar(middle + halfWidth, 87)} A 87 87 0 0 0 ${polar(middle - halfWidth, 87)}
              Q 0 0 ${polar(previous, 87)} Z`}
              fill={color} stroke="transparent" strokeWidth="4" vectorEffect="non-scaling-stroke" />}
            <path d={`M ${polar(start, 91)} A 91 91 0 0 1 ${polar(end, 91)}`}
              fill="none" stroke={color} strokeWidth={highlighted ? 10 : 7} strokeDasharray={value === undefined ? "2 2" : undefined} />
            {(columns.length <= 8 || highlighted) && <text x={Math.cos(middle) * 100} y={Math.sin(middle) * 100}
              dominantBaseline="middle" fill="var(--foreground)" fontSize="8">
              {tissueName(name).length > 18 ? tissueName(name).slice(0, 17) + "…" : tissueName(name)}
            </text>}
          </g>
        })}
      </svg>
    </div>
    {max > 0 ? <div className="flex flex-wrap items-center justify-center gap-2 type-meta text-muted-foreground" role="group" aria-label="Expression color scale">
      <span>Expression</span><span>0</span>
      <span aria-hidden="true" className="h-2 w-24 rounded-full" style={{ background: `linear-gradient(to right in srgb, ${heatColors.join(", ")})` }} />
      <span>{max}</span>
    </div> : <p className="text-center type-meta text-muted-foreground">
      {values.some(value => value === 0) ? "All recorded values are zero for this transcript." : "No recorded expression for this transcript."}
    </p>}
  </>
}
