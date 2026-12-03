// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { ReactNode } from "react"
import { cn } from "@/lib/utils"
import { Surface } from "@/components/ui/surface"

export function AnalysisTableCard({
  header,
  filterPanel,
  children,
  className,
}: {
  header?: ReactNode
  filterPanel?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <Surface
      className={cn("flex h-full min-h-0 w-full min-w-0 flex-col overflow-hidden p-3", className)}
      data-testid="analysis-table-card"
    >
      {header ? (
        <div className="finding-table-header mb-2 flex min-h-9 shrink-0 items-center justify-between gap-3 border-b border-border px-1 pb-2">
          {header}
        </div>
      ) : null}
      {filterPanel ? <div className="mb-3 shrink-0">{filterPanel}</div> : null}
      {children}
    </Surface>
  )
}
