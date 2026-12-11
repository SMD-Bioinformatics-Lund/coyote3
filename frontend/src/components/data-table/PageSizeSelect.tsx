// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { TABLE_PAGE_SIZE_OPTIONS } from "@/lib/defaults"
import { cn } from "@/lib/utils"

type PageSizeSelectProps = {
  value: number
  onValueChange: (value: number) => void
  id?: string
  allowAll?: boolean
  sizes?: readonly number[]
  disabled?: boolean
  showPageSuffix?: boolean
  optionLabel?: (value: number) => string
  className?: string
  ariaLabel?: string
}

export function PageSizeSelect({
  value,
  onValueChange,
  id,
  disabled = false,
  allowAll = false,
  sizes = TABLE_PAGE_SIZE_OPTIONS,
  showPageSuffix = false,
  optionLabel,
  className,
  ariaLabel = "Rows per page",
}: PageSizeSelectProps) {
  const options = [...new Set<number>([...sizes, ...(value > 0 ? [value] : [])])].sort((a, b) => a - b)
  return (
    <select
      id={id}
      aria-label={id ? undefined : ariaLabel}
      value={value}
      disabled={disabled}
      onChange={(event) => onValueChange(Number(event.target.value))}
      className={cn(
        "paper-inset rounded-lg px-2 py-1 text-xs font-semibold text-foreground outline-none focus:ring-3 focus:ring-ring/30 disabled:opacity-50",
        className,
      )}
    >
      {options.map((option) => (
        <option key={option} value={option}>
          {optionLabel?.(option) ?? `${option}${showPageSuffix ? " / page" : ""}`}
        </option>
      ))}
      {allowAll && <option value={0}>All</option>}
    </select>
  )
}
