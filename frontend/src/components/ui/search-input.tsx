// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useId, type ComponentProps, type ReactNode } from "react"
import { icon } from "@/lib/assets"

import { Input } from "@/components/ui/input"
import { cn } from "@/lib/utils"

/** Consistent search geometry, constrained by the available toolbar or panel width. */
export function SearchInput({
  className,
  label,
  id,
  endAdornment,
  ...props
}: ComponentProps<typeof Input> & { label?: string; endAdornment?: ReactNode }) {
  const generatedId = useId()
  const fieldId = id ?? generatedId
  return (
    <div className={cn("w-full min-w-0 max-w-sm", className)}>
      {label && <label htmlFor={fieldId} className="mb-1 block type-label text-foreground">{label}</label>}
      <div className="relative">
        <icon.search
          className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden="true"
        />
        <Input
          {...props}
          id={fieldId}
          className={cn(
            "pl-9 pr-3 type-body font-normal normal-case tracking-normal",
            endAdornment && "pr-10",
          )}
        />
        {endAdornment && <div className="absolute right-0 top-1/2 -translate-y-1/2">{endAdornment}</div>}
      </div>
    </div>
  )
}
