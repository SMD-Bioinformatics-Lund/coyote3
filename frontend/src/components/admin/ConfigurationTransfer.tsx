// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { useEffect, useId, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { icon } from "@/lib/assets"
import { downloadJson } from "@/lib/json-download"
import { configurationContent, configurationWithMetadata } from "@/lib/configuration-transfer"

type Document = Record<string, unknown>

/** Transfer editable configuration; importing stages a document for normal validation. */
export function ConfigurationTransfer({ label, filename, document, metadataDocument, onImport, fields,
  required = [], disabled = false, importLabel = "Import JSON" }: {
  label: string
  filename: string
  document?: unknown
  metadataDocument?: unknown
  onImport?: (document: Document) => void | Promise<void>
  fields?: readonly string[]
  required?: readonly string[]
  disabled?: boolean
  importLabel?: string
}) {
  const input = useRef<HTMLInputElement>(null)
  const errorId = useId()
  const [error, setError] = useState("")
  const [reading, setReading] = useState(false)
  const [includeMetadata, setIncludeMetadata] = useState(false)
  const importGeneration = useRef(0)
  const mounted = useRef(false)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  // A file read must not stage into an editor whose scope or availability changed.
  useEffect(() => () => { importGeneration.current += 1 }, [disabled, onImport])
  return <div className="flex flex-wrap items-center gap-2">
    {onImport && <>
      <input ref={input} type="file" accept="application/json,.json" className="sr-only"
        aria-label={`Import ${label} JSON`} aria-describedby={error ? errorId : undefined}
        disabled={disabled || reading} onChange={async event => {
          const file = event.target.files?.[0]
          event.target.value = ""
          if (!file) return
          const generation = importGeneration.current
          setError(""); setReading(true)
          try {
            if (file.size > 1024 * 1024) throw new Error("File must be no larger than 1 MiB")
            const source = await file.text()
            if (generation !== importGeneration.current || !mounted.current) return
            const value: unknown = JSON.parse(source.replace(/^\uFEFF/, ""))
            if (!value || typeof value !== "object" || Array.isArray(value)) {
              throw new Error("Choose a JSON object exported for this resource")
            }
            const record = configurationContent(value) as Document
            const unknown = fields && Object.keys(record).filter(key => !fields.includes(key))
            if (unknown?.length) throw new Error(`Unsupported fields: ${unknown.join(", ")}`)
            const missing = required.filter(key => record[key] == null)
            if (missing.length) throw new Error(`Missing fields: ${missing.join(", ")}`)
            await onImport(record)
          } catch (failure) {
            if (generation !== importGeneration.current || !mounted.current) return
            setError(failure instanceof SyntaxError ? "The selected file is not valid JSON."
              : displayError(failure, "Unable to import configuration"))
          } finally { if (mounted.current) setReading(false) }
        }} />
      <Button type="button" variant="outline" disabled={disabled || reading}
        onClick={() => input.current?.click()}><icon.upload aria-hidden="true" />{importLabel}</Button>
    </>}
    {document !== undefined && <><label className="flex items-center gap-2 type-body-sm"><input
      type="checkbox" checked={includeMetadata} disabled={disabled || reading}
      onChange={event => setIncludeMetadata(event.target.checked)} />Include metadata</label>
      <Button type="button" variant="outline" disabled={disabled || reading}
      onClick={() => downloadJson(filename, includeMetadata
        ? configurationWithMetadata(configurationContent(document), metadataDocument ?? document)
        : configurationContent(document))}><icon.download aria-hidden="true" />Export JSON</Button></>}
    {error && <p id={errorId} role="alert" className="w-full type-body-sm text-destructive">{error}</p>}
  </div>
}
