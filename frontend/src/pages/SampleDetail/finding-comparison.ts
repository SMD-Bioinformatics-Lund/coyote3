// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { createContext, useContext, useEffect } from "react"
import type { ColumnDef } from "@tanstack/react-table"

export const MAX_PINNED_FINDINGS = 5

export type Comparison = {
  anchor: string
  label: string
  href?: string
  record: any
  columns: ColumnDef<any, any>[]
}

export const FindingsReview = createContext<{
  pinned: Comparison[]
  pin: (finding: Comparison) => void
  remove: (anchor: string) => void
  refresh: (finding: Comparison) => void
  count: (section: string, matches: number | undefined) => void
} | null>(null)

export function useFindingCount(section: string, matches: number | undefined) {
  const count = useContext(FindingsReview)?.count
  useEffect(() => { count?.(section, matches) }, [count, section, matches])
}
