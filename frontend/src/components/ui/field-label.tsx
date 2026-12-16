// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

/** Keep the name stable while showing the state already exposed by native field attributes. */
export function FieldLabel({ htmlFor, children, readOnly = false }: {
  htmlFor: string
  children: string
  readOnly?: boolean
}) {
  return (
    <div className="mb-1 flex flex-wrap items-baseline gap-x-2">
      <label className="type-label" htmlFor={htmlFor}>{children}</label>
      <span className="type-meta text-muted-foreground" aria-hidden="true">{readOnly ? "Read only" : "Required"}</span>
    </div>
  )
}
