// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { createContext, memo, useContext } from "react"
import { XAxis, YAxis, CartesianGrid, Legend, ResponsiveContainer, ScatterChart, Scatter, type ScatterShapeProps } from "recharts"
import { ChartPanel } from "@/components/plots/ChartPanel"
import { useChartInspection } from "./use-chart-inspection"

const series = [
  { key: "Covered", label: "Covered genes", color: "var(--color-panel)" },
  { key: "Germline", label: "Germline genes", color: "var(--color-germline)" },
] as const

type CoverageRow = { name: string; Covered: number; Germline: number }
const InspectionContext = createContext<ReturnType<typeof useChartInspection> | null>(null)

function CoverageLegend() {
  const inspection = useContext(InspectionContext)!
  const activeSeries = series.find(item => item.key === inspection.active)
  return (
    <div className="flex justify-end gap-2 type-meta">
      {series.map(item => (
        <button type="button" key={item.key} {...inspection.button(item.key)}
          className="recharts-legend-item chart-inspect-control inline-flex items-center gap-1 rounded"
          style={{ opacity: activeSeries && activeSeries.key !== item.key ? 0.5 : 1 }}>
          <svg aria-hidden="true" width="12" height="12"><circle className="recharts-legend-icon" cx="6" cy="6" r="5" fill={item.color} /></svg>
          {item.label}
        </button>
      ))}
    </div>
  )
}

function CoveragePoint({ row, item, cx, cy, radius }: {
  row: CoverageRow
  item: typeof series[number]
  cx: number
  cy: number
  radius: number
}) {
  const inspection = useContext(InspectionContext)!
  const key = `assay:${row.name}`
  const selected = inspection.active === key
  const muted = inspection.active !== null && !selected && inspection.active !== item.key
  return <g {...inspection.svgButton(key)} className="chart-inspect-mark"
    aria-label={`${row.name}, ${item.label}: ${row[item.key]}`}>
    <circle cx={cx} cy={cy} r={Math.max(9, radius)} fill="transparent" />
    <circle cx={cx} cy={cy} r={radius} fill={item.color} opacity={muted ? 0.25 : 1}
      stroke={selected ? "var(--foreground)" : "none"} strokeWidth={1.5} />
  </g>
}

// Preserve the focused SVG mark when the user inspects another series or pins a point.
const CoveragePlot = memo(function CoveragePlot({ data }: { data: CoverageRow[] }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <ScatterChart layout="vertical" margin={{ top: 12, right: 34, left: 16, bottom: 28 }}>
        <CartesianGrid strokeDasharray="3 3" opacity={0.18} horizontal={false} />
        <XAxis type="number" dataKey="genes" name="Genes" allowDecimals={false}
          tick={{ fontSize: 10 }}
          label={{ value: "Gene assignments", position: "insideBottom", offset: -16, fontSize: 10 }} />
        <YAxis type="category" dataKey="name" allowDuplicatedCategory={false} width={148}
          tick={{ fontSize: 10 }} tickLine={false} axisLine={false} />
        <Legend verticalAlign="top" align="right" content={<CoverageLegend />} />
        {series.map(item => (
          <Scatter key={item.key} name={item.label} fill={item.color} isAnimationActive={false}
            data={data.map(row => ({ name: row.name, genes: row[item.key] }))}
            shape={({ cx, cy, width, index }: ScatterShapeProps) => {
              const row = data[index]
              if (!row || cx == null || cy == null) return <g />
              return <CoveragePoint row={row} item={item} cx={cx} cy={cy} radius={width / 2} />
            }} />
        ))}
      </ScatterChart>
    </ResponsiveContainer>
  )
})

export function GeneCoverageChart({ data }: { data: CoverageRow[] }) {
  const inspection = useChartInspection()
  const assay = data.find(row => inspection.active === `assay:${row.name}`)
  return (
    <ChartPanel
      title="Gene coverage per assay"
      description="Covered and germline gene scope from active assay definitions."
      filename="gene_coverage_per_assay"
      data={data}
    >
      <div className="relative h-full min-h-0" onKeyDown={inspection.onKeyDown}>
        <InspectionContext.Provider value={inspection}>
          <CoveragePlot data={data} />
        </InspectionContext.Provider>
        {assay && <div className="dashboard-chart-readout" role="status">
          <strong>{assay.name}</strong> · {assay.Covered.toLocaleString()} covered · {assay.Germline.toLocaleString()} germline
        </div>}
      </div>
    </ChartPanel>
  )
}
