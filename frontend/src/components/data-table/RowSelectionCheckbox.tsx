// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useEffect, useRef, type ChangeEvent } from "react"

type RowSelectionCheckboxProps = {
  checked: boolean
  indeterminate?: boolean
  onChange: (event: ChangeEvent<HTMLInputElement>) => void
  label: string
}

export function RowSelectionCheckbox({
  checked,
  indeterminate = false,
  onChange,
  label,
}: RowSelectionCheckboxProps) {
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    if (inputRef.current) inputRef.current.indeterminate = indeterminate
  }, [indeterminate])

  return (
    <label className="flex min-h-8 w-full min-w-6 cursor-pointer items-center justify-center">
      <input
        ref={inputRef}
        type="checkbox"
        checked={checked}
        onChange={onChange}
        className="table-checkbox"
        aria-label={label}
      />
    </label>
  )
}
