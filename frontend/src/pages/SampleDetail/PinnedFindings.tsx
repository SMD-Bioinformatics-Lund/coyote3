// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useMemo, useState } from "react"
import { flexRender, getCoreRowModel, useReactTable } from "@tanstack/react-table"
import { useLocation } from "react-router-dom"
import { DetailNavigationButton } from "@/components/data-table/DetailNavigationButton"
import { columnAlign, defaultColumnClass, tableCellClass } from "@/components/data-table/table-column-style"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { icon } from "@/lib/assets"
import { cn } from "@/lib/utils"
import { findingRowClass } from "@/lib/variant-helpers"
import { MAX_PINNED_FINDINGS, type Comparison } from "./finding-comparison"

function PinnedRow({ finding, first, remove }: { finding: Comparison; first: boolean; remove: (anchor: string) => void }) {
  const data = useMemo(() => [finding.record], [finding.record])
  const table = useReactTable({ data, columns: finding.columns, getCoreRowModel: getCoreRowModel() })
  const location = useLocation()
  const row = table.getRowModel().rows[0]
  const [outside, setOutside] = useState(false)
  return <>
    {first && <TableHeader><TableRow>
      {table.getLeafHeaders().map(header => <TableHead key={header.id} data-column-id={header.column.id}
        className={cn(columnAlign(header.column.id) === "center" ? "text-center" : "text-left",
          defaultColumnClass(header.column.id), (header.column.columnDef.meta as { headerClassName?: string })?.headerClassName)}>
        {flexRender(header.column.columnDef.header, header.getContext())}
      </TableHead>)}
      <TableHead><span className="sr-only">Actions</span></TableHead>
    </TableRow></TableHeader>}
    <TableBody><TableRow className={findingRowClass(finding.record)}>
      {row.getVisibleCells().map(cell => <TableCell key={cell.id} data-column-id={cell.column.id}
        className={tableCellClass(cell.column.id, (cell.column.columnDef.meta as { cellClassName?: string })?.cellClassName)}>
        {flexRender(cell.column.columnDef.cell, cell.getContext())}
      </TableCell>)}
      <TableCell><div className="flex items-center gap-1.5">
        <button type="button" aria-label={`Unpin ${finding.label}`} title="Unpin" className="finding-pin-button" aria-pressed="true"
          onClick={() => remove(finding.anchor)}><icon.bookmark className="size-4" /></button>
        {finding.href && <DetailNavigationButton to={finding.href} state={{ from: location.pathname + location.search }}
          label={`Open pinned ${finding.label}`} description="Open finding details" />}
        <button type="button" title="Back to row" aria-label="Back to row"
          className="finding-pin-button" onClick={() => {
            const target = document.getElementById(finding.anchor)
            setOutside(!target)
            target?.scrollIntoView({ block: "center" })
            target?.focus({ preventScroll: true })
          }}><icon.arrowDown className="size-4" /></button>
        {outside && <span role="status" className="text-xs">Row outside current results</span>}
      </div></TableCell>
    </TableRow></TableBody>
  </>
}

export function PinnedFindings({ pinned, remove }: { pinned: Comparison[]; remove: (anchor: string) => void }) {
  if (!pinned.length) return null
  const labels = new Set(pinned.map(item => item.label))
  return <section aria-label="Pinned findings" className="pinned-findings">
    <h3 className="flex items-center gap-1.5 px-2 py-1 text-sm font-semibold"><icon.bookmark className="size-4" />
      Pinned findings ({pinned.length}/{MAX_PINNED_FINDINGS})</h3>
    <div className="max-h-[36dvh] overflow-auto">
      {Array.from(labels, label => <Table key={label} aria-label={`Pinned ${label}`}
        className="data-table-grid table-auto type-numeric" density="compact">
        <caption className="px-2 pt-1 text-left text-xs font-semibold">{label}</caption>
        {pinned.filter(item => item.label === label).map((item, index) => <PinnedRow key={item.anchor} finding={item} first={index === 0} remove={remove} />)}
      </Table>)}
    </div>
  </section>
}
