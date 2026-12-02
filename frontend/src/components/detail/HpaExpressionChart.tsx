// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { memo, useMemo, useRef, useState, type RefObject, type PointerEvent } from "react"
import { badgeVariants } from "@/components/ui/badge-variants"
import { SearchInput } from "@/components/ui/search-input"
import { HpaChordPlot } from "./HpaChordPlot"
import { DetailDataTable } from "./DetailEvidenceCards"

type Profile = { transcript: string; tissues: [string, number][] }
const top = 10
const bottom = 148
const zero = 166
const height = 178
const bands = 20
const dotsPerBand = 5

function expressionColumns(profiles: Profile[]) {
  const values = new Map<string, Map<string, number>>()
  for (const profile of profiles) {
    for (const [tissue, value] of profile.tissues) {
      let column = values.get(tissue)
      if (!column) {
        column = new Map()
        values.set(tissue, column)
      }
      column.set(profile.transcript, value)
    }
  }
  return [...values].sort(([a], [b]) => a.localeCompare(b))
    .map(([tissue, measurements]) => ({ tissue, measurements }))
}

type Columns = ReturnType<typeof expressionColumns>

function densityModel(values: Columns) {
  let low = Infinity
  let high = -Infinity
  for (const { measurements } of values) {
    for (const value of measurements.values()) {
      if (value > 0) {
        const log = Math.log10(value)
        low = Math.min(low, log)
        high = Math.max(high, log)
      }
    }
  }
  const minLog = Math.floor(low)
  const maxLog = Math.ceil(high)
  const y = (value: number) => value === 0 ? zero : maxLog === minLog ? (top + bottom) / 2
    : bottom - (Math.log10(value) - minLog) / (maxLog - minLog) * (bottom - top)
  const ticks = [{ value: "0", y: zero }]
  for (let exponent = minLog; exponent <= maxLog; exponent += Math.max(1, Math.ceil((maxLog - minLog) / 4))) {
    const fraction = maxLog === minLog ? 0.5 : (exponent - minLog) / (maxLog - minLog)
    ticks.push({ value: exponent < -3 || exponent > 4 ? `1e${exponent}` : String(10 ** exponent), y: bottom - fraction * (bottom - top) })
  }
  const step = (bottom - top) / bands
  let peak = 1
  const columns = values.map(({ tissue, measurements }) => {
    const bins = new Map<number, { count: number; value: number }>()
    for (const value of measurements.values()) {
      const index = value === 0 ? -1 : Math.min(bands - 1, Math.max(0, Math.floor((y(value) - top) / step)))
      const count = (bins.get(index)?.count ?? 0) + 1
      bins.set(index, { count, value })
      peak = Math.max(peak, count)
    }
    return { tissue, measurements, bins }
  })
  return { columns, ticks, y, step, perDot: Math.ceil(peak / dotsPerBand) }
}

const plotModes = ["Chord", "Dot density"] as const
type PlotMode = typeof plotModes[number]
type Model = ReturnType<typeof densityModel>

const DensityMarks = memo(function DensityMarks({ model }: { model: Model }) {
  const { columns, y, step, perDot } = model
  return columns.map((column, index) => {
    const center = `${(index + 0.5) * 100 / columns.length}%`
    return <g key={column.tissue} fill="var(--status-info)">
      {[...column.bins].map(([bin, { count, value }]) => {
        const start = bin === -1 ? zero - 3 : top + bin * step
        const bandHeight = bin === -1 ? 6 : step
        const label = `${column.tissue.replaceAll("_", " ")} · ${count === 1 ? `1 transcript · ${value}` : `${count} transcripts in this expression band`}`
        const dots = Math.ceil(count / perDot)
        return <g key={bin}>
          <title>{label}</title>
          {Array.from({ length: dots }, (_, i) =>
            <circle key={i} cx={center} cy={count === 1 ? y(value) : start + bandHeight / 2}
              transform={`translate(${(i - (dots - 1) / 2) * 4.5})`} r={2}
              fillOpacity={count - i * perDot < perDot ? 0.55 : 1} />
          )}
        </g>
      })}
    </g>
  })
})

const tissueLabel = (tissue: string) => tissue.replaceAll("_", " ")

function DotDensityPlot({ values, transcript, tissue, setTissue, viewport }: {
  values: Columns
  transcript: string
  tissue: string
  setTissue: (tissue: string) => void
  viewport: RefObject<HTMLDivElement | null>
}) {
  const model = useMemo(() => densityModel(values), [values])
  const { columns, ticks, y, perDot } = model
  const x = (index: number) => (index + 0.5) * 100 / columns.length
  let path = ""
  let connected = false
  const points = columns.flatMap((column, index) => {
    const value = column.measurements.get(transcript)
    if (value === undefined) {
      connected = false
      return []
    }
    path += `${connected ? "L" : "M"}${x(index)} ${y(value)} `
    connected = true
    return [{ x: x(index), y: y(value), tissue: column.tissue }]
  })
  function inspectTissue(event: PointerEvent<SVGSVGElement>) {
    const bounds = event.currentTarget.getBoundingClientRect()
    if (!bounds.width) return
    const index = Math.floor((event.clientX - bounds.left) / bounds.width * columns.length)
    setTissue(columns[Math.max(0, Math.min(columns.length - 1, index))].tissue)
  }
  return <>
      <figcaption className="type-meta text-muted-foreground">Expression (log scale) · {perDot === 1
        ? "Each dot represents one transcript." : `Each full dot represents ${perDot} transcripts. A lighter dot represents the remainder.`}</figcaption>
      <div className="hpa-density-frame">
        <div className="hpa-density-scale" aria-hidden="true">{ticks.map(tick => <span key={tick.value} style={{ top: tick.y }}>{tick.value}</span>)}</div>
        <div className="min-w-0 overflow-x-auto" ref={viewport}>
          <div style={{ minWidth: columns.length * 24 }}>
            <svg width="100%" height={height} onPointerMove={inspectTissue} onPointerDown={inspectTissue} role="img" aria-label={`Dot density across tissues with ${transcript} highlighted`}>
              {ticks.map(tick => <line key={tick.value} x2="100%" y1={tick.y} y2={tick.y} stroke="var(--border)" />)}
              <DensityMarks model={model} />
              <svg pointerEvents="none" width="100%" height={height} viewBox={`0 0 100 ${height}`} preserveAspectRatio="none">
                <path d={path} fill="none" stroke="var(--card)" strokeWidth="5" vectorEffect="non-scaling-stroke" />
                <path d={path} fill="none" stroke="var(--primary)" strokeWidth="2.6" vectorEffect="non-scaling-stroke" />
              </svg>
              {points.map(point => <circle key={point.tissue} cx={`${point.x}%`} cy={point.y} r="2.6" fill="var(--primary)" stroke="var(--card)" />)}
              <rect x={`${100 * columns.findIndex(column => column.tissue === tissue) / columns.length}%`} width={`${100 / columns.length}%`}
                height={height} fill="var(--foreground)" fillOpacity="0.065" pointerEvents="none" />
            </svg>
            <div className="hpa-density-axis type-meta text-muted-foreground" aria-hidden="true">
              {columns.map((column, i) => {
                const last = i === columns.length - 1
                const spacing = 6
                if (i > 0 && !last && (i % spacing || columns.length - 1 - i < spacing)) return null
                return <span key={column.tissue} style={
                  !i ? { left: 0 } : last ? { right: 0 } : { left: `${x(i)}%`, transform: "translateX(-50%)" }
                }>{tissueLabel(column.tissue)}</span>
              })}
            </div>
          </div>
        </div>
      </div>
  </>
}

export function HpaExpressionChart({ profiles, selectedTranscript }: { profiles: Profile[]; selectedTranscript?: string }) {
  const columns = useMemo(() => expressionColumns(profiles), [profiles])
  const [mode, setMode] = useState<PlotMode>("Chord")
  const [search, setSearch] = useState("")
  const viewport = useRef<HTMLDivElement>(null)
  const [chosenTranscript, setTranscript] = useState("")
  const [chosenTissue, setTissue] = useState("")
  const [showValues, setShowValues] = useState(true)
  if (!columns.length) return <p className="text-sm text-muted-foreground">No recorded HPA tissue expression measurements.</p>

  const transcripts = profiles.map(profile => profile.transcript)
  const transcript = [chosenTranscript, selectedTranscript, selectedTranscript?.split(".")[0]]
    .find((id): id is string => !!id && transcripts.includes(id)) ?? profiles.find(profile => profile.tissues.length)!.transcript
  const active = columns.find(column => column.tissue === chosenTissue) ?? columns[0]
  function selectTissue(tissue: string) {
    setTissue(tissue)
    const el = viewport.current
    if (!el) return
    const index = columns.findIndex(column => column.tissue === tissue)
    const center = (index + 0.5) * el.scrollWidth / columns.length
    if (center < el.scrollLeft || center > el.scrollLeft + el.clientWidth) {
      el.scrollLeft = center - el.clientWidth / 2
    }
  }
  const searchable = profiles.length > 6
  const query = searchable ? search.trim().toLowerCase() : ""
  const selectClass = "min-w-0 max-w-full rounded border border-border bg-background px-1 py-0.5 text-foreground"
  return <figure className="hpa-density space-y-2">
    <div className="flex flex-wrap items-center justify-between gap-2 type-meta">
      <div role="group" aria-label="Expression plot" className="flex gap-1">
        {plotModes.map(option =>
          <button type="button" key={option} aria-pressed={mode === option}
            className={badgeVariants({ variant: mode === option ? "info" : "outline" })}
            onClick={() => setMode(option)}>{option}</button>
        )}
      </div>
      <label className="flex min-w-0 items-center gap-1">Transcript
        <select className={selectClass} value={transcript} onChange={event => setTranscript(event.target.value)}>
          {transcripts.map(id => <option key={id}>{id}</option>)}
        </select>
      </label>
      <span>{profiles.length} transcripts · {columns.length} tissues</span>
    </div>
    {mode === "Chord" && <HpaChordPlot columns={columns} transcript={transcript} tissue={active.tissue} onTissue={setTissue} />}
    {mode === "Dot density" && <DotDensityPlot values={columns} transcript={transcript} tissue={active.tissue}
      setTissue={setTissue} viewport={viewport} />}
    <div className="flex flex-wrap items-baseline gap-2 type-body-sm">
      <label>Tissue <select className={selectClass} value={active.tissue} onChange={event => selectTissue(event.target.value)}>
        {columns.map(column => <option key={column.tissue} value={column.tissue}>{tissueLabel(column.tissue)}</option>)}
      </select></label>
      <strong>{active.measurements.get(transcript) ?? "Not measured"}</strong>
      <span className="type-meta text-muted-foreground">{active.measurements.size}/{profiles.length} measured</span>
    </div>
    <details open={showValues} className="type-body-sm" onToggle={event => setShowValues(event.currentTarget.open)}>
      <summary className="cursor-pointer">Transcript values for {tissueLabel(active.tissue)}</summary>
      {showValues && <div className="hpa-transcript-values mt-1 space-y-1">
        {searchable && <SearchInput type="search" aria-label="Search transcripts" placeholder="Search transcripts"
          value={search} onChange={event => setSearch(event.target.value)} />}
        <DetailDataTable rows={query ? profiles.filter(profile => profile.transcript.toLowerCase().includes(query)) : profiles}
          empty="No matching transcripts." tableLayout="fixed" columns={[
          { key: "transcript", header: "Transcript", render: profile => profile.transcript },
          { key: "value", header: "Expression", render: profile => active.measurements.get(profile.transcript) ?? "Not measured" },
        ]} />
      </div>}
    </details>
  </figure>
}
