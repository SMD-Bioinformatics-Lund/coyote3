// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { ChartPanel } from "@/components/plots/ChartPanel"
import { useChartInspection } from "./use-chart-inspection"

export function PanelAnalysisCapabilityChart({
  data,
}: {
  data: Array<{ name: string; Enabled: number; Reportable: number }>
}) {
  const inspection = useChartInspection()
  const rows = data.map((row) => {
    const enabled = Math.max(0, row.Enabled)
    const reportable = Math.min(enabled, Math.max(0, row.Reportable))
    const percentage = enabled ? Math.round((reportable / enabled) * 100) : 0

    return {
      ...row,
      Enabled: enabled,
      Reportable: reportable,
      "Enabled only": enabled - reportable,
      percentage,
    }
  })
  const accessibleSummary = rows
    .map((row) => `${row.name}: ${row.Reportable} of ${row.Enabled} reportable, ${row.Enabled ? Math.round((row.Reportable / row.Enabled) * 100) : 0} percent`)
    .join("; ")
  const canvasWidth = Math.max(360, rows.length * 160)

  const selected = rows.find(row => inspection.active === `analysis:${row.name}`)
  const enabledOnlySelected = inspection.active === "enabledOnly"

  return (
    <ChartPanel
      title="Panel analysis capability"
      description="Enabled and reportable analysis sections across active targeted-panel configurations."
      filename="panel_analysis_capability"
      data={data}
    >
      <div className="relative h-full" onKeyDown={inspection.onKeyDown}>
        <div
          className="h-full min-h-0 overflow-x-auto"
          role="group"
          aria-label={`Panel analysis capability. ${accessibleSummary}`}
        >
          <svg
            viewBox={`0 0 ${canvasWidth} 260`}
            className="h-full min-h-[230px] w-full"
            style={{ minWidth: canvasWidth }}
            preserveAspectRatio="xMinYMid meet"
            role="group" aria-label="Analysis rings and legend"
          >
            {rows.map((row, index) => {
              const cellWidth = canvasWidth / Math.max(rows.length, 1)
              const centerX = cellWidth * index + cellWidth / 2
              const centerY = 112
              const radius = 58
              const circumference = 2 * Math.PI * radius
              const progress = row.Enabled ? circumference * row.Reportable / row.Enabled : 0
              const enabledOnly = row["Enabled only"]

              return (
                <g key={row.name} {...inspection.svgButton(`analysis:${row.name}`)}
                  aria-label={`${row.name}: ${row.Reportable} of ${row.Enabled} reportable, ${enabledOnly} enabled only`}
                  className="chart-inspect-mark" opacity={selected && selected.name !== row.name ? 0.45 : 1}>
                  <rect x={centerX - cellWidth / 2 + 2} y="4" width={cellWidth - 4} height="197" rx="6" fill="transparent" />
                  <text
                    x={centerX}
                    y="20"
                    textAnchor="middle"
                    fill="var(--foreground)"
                    fontSize="11"
                    fontWeight="600"
                  >
                    {row.name.replaceAll("_", " ")}
                  </text>
                  <circle
                    cx={centerX}
                    cy={centerY}
                    r={radius}
                    fill="none"
                    className="panel-capability-track"
                    opacity={enabledOnlySelected && !enabledOnly ? 0 : inspection.active === "reportable" ? 0.35 : 1}
                    stroke="var(--chart-track)"
                    strokeWidth="15"
                    strokeDasharray={enabledOnlySelected ? `${circumference - progress} ${progress}` : undefined}
                    strokeDashoffset={enabledOnlySelected ? -progress : undefined}
                    transform={enabledOnlySelected ? `rotate(-90 ${centerX} ${centerY})` : undefined}
                  />
                  {progress > 0 && <circle
                    cx={centerX}
                    cy={centerY}
                    r={radius}
                    fill="none"
                    stroke="var(--color-pass)"
                    className="panel-capability-progress" opacity={enabledOnlySelected ? 0.25 : 1}
                    strokeWidth="15"
                    strokeLinecap="round"
                    strokeDasharray={`${progress} ${circumference - progress}`}
                    transform={`rotate(-90 ${centerX} ${centerY})`}
                  />}
                  <text
                    x={centerX}
                    y={centerY - 1}
                    textAnchor="middle"
                    dominantBaseline="middle"
                    fill="var(--foreground)"
                    fontSize="19"
                    fontWeight="600"
                  >
                    {enabledOnlySelected ? enabledOnly : row.Reportable}/{row.Enabled}
                  </text>
                  <text
                    x={centerX}
                    y={centerY + 19}
                    textAnchor="middle"
                    fill="var(--muted-foreground)"
                    fontSize="10.5"
                  >
                    {enabledOnlySelected ? `${row.Enabled ? Math.round(enabledOnly / row.Enabled * 100) : 0}% enabled only` : `${row.percentage}% reportable`}
                  </text>
                  <text
                    x={centerX}
                    y="190"
                    textAnchor="middle"
                    fill="var(--muted-foreground)"
                    fontSize="10"
                  >
                    {enabledOnly} enabled only
                  </text>
                </g>
              )
            })}
            <g transform={`translate(${(canvasWidth - 324) / 2} 239)`}>
              {[
                { key: "reportable", text: "Reportable", color: "var(--color-pass)", x: 0 },
                { key: "enabledOnly", text: "Enabled, not reportable", color: "var(--chart-track)", x: 128 },
              ].map(item => <g key={item.key} transform={`translate(${item.x} 0)`}
                {...inspection.svgButton(item.key)} className="chart-inspect-mark" aria-label={item.text}>
                <rect x="-7" y="-10" width={item.x ? 136 : 90} height="20" fill="transparent" />
                <circle r="5" fill={item.color} />
                <text x="10" y="3.5" fill="var(--muted-foreground)" fontSize="10">{item.text}</text>
              </g>)}
            </g>
          </svg>
        </div>
        {selected && <div role="status" className="dashboard-chart-readout">
          <strong>{selected.name.replaceAll("_", " ")}</strong> · {selected.Enabled} enabled · {selected.Reportable} reportable · {selected["Enabled only"]} enabled only
        </div>}
      </div>
    </ChartPanel>
  )
}
