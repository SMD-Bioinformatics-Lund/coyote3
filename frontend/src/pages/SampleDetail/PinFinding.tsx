// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useCallback, useContext, useEffect } from "react"
import type { CellContext } from "@tanstack/react-table"
import { icon } from "@/lib/assets"
import { FindingsReview, MAX_PINNED_FINDINGS, type Comparison } from "./finding-comparison"

type Props = Pick<CellContext<any, unknown>, "row" | "table"> & { label: string; href?: string; recordKey?: string }

export function PinFinding({ row, table, label, href, recordKey }: Props) {
  const review = useContext(FindingsReview)
  const anchor = `pin-${label.replaceAll(" ", "-")}-${recordKey ?? row.original._id}`
  const current = review?.pinned.find(item => item.anchor === anchor)
  const record = row.original
  const capture = useCallback((): Comparison => ({
    anchor, href, label, record,
    columns: table.getVisibleLeafColumns()
      .filter(column => column.id !== "actions" && column.id !== "select")
      .map(column => column.columnDef),
  }), [anchor, href, label, record, table])
  const refresh = review?.refresh
  useEffect(() => {
    if (current && current.record !== record) refresh?.(capture())
  }, [current, record, refresh, capture])
  if (!review) return null
  const full = !current && review.pinned.length >= MAX_PINNED_FINDINGS
  const title = current ? `Unpin ${label}` : full ? "Unpin a finding to compare another" : `Pin ${label} for comparison`
  return <button id={anchor} type="button" className="finding-pin-button" disabled={full}
    title={title} aria-label={title} aria-pressed={Boolean(current)}
    onClick={() => current ? review.remove(anchor) : review.pin(capture())}>
    <icon.bookmark aria-hidden="true" className="size-4" />
  </button>
}
