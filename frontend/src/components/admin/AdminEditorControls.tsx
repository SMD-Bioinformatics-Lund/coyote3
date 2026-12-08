// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Surface } from "@/components/ui/surface"
import { AppLoader } from "@/components/layout/AppLoader"
import { DocumentEditorNotice } from "@/components/admin/DocumentEditorNotice"
import { Button } from "@/components/ui/button"
import { downloadJson } from "@/lib/json-download"
import { configurationContent, configurationWithMetadata } from "@/lib/configuration-transfer"
import {
  submitPayload
} from "@/pages/admin/resource-list"
import {
  type AdminFormMode,
  type AdminResourceSpec
} from "@/pages/admin/resource-specs"
import { icon } from "@/lib/assets"
import { useState, type ReactNode } from "react"
import { Link } from "react-router-dom"
import type { AdminEditorState } from "./useAdminEditor"

export function AdminEditorActions({ state, spec, mode, supportsConfigurationTransfer = false }: { state: AdminEditorState; spec: AdminResourceSpec; mode: AdminFormMode; supportsConfigurationTransfer?: boolean }) {
  const { id, canEdit, systemPermission, importInputRef, handleImportFile, doc, form, values } = state
  const [includeMetadata, setIncludeMetadata] = useState(false)
  const transferDocument = () => Object.fromEntries(
    Object.entries(submitPayload(form, values, "create"))
      .filter(([key]) => form?.fields[key]?.display_type !== "password"),
  )
  return (
    <div className="flex flex-wrap items-center gap-2">
      {mode === "view" && canEdit && !systemPermission && !state.withdrawn && (
        <Link
          to={`/admin/${spec.key}/${encodeURIComponent(id)}/edit`}
          className="inline-flex items-center gap-2 rounded-lg bg-primary px-3 py-2 text-sm font-bold text-primary-foreground shadow-sm"
        >
          <icon.edit className="h-4 w-4" />
          Edit
        </Link>
      )}
      {supportsConfigurationTransfer && mode === "create" && (
        <>
          <input
            ref={importInputRef}
            type="file"
            accept="application/json,.json"
            className="sr-only"
            aria-label="Import configuration JSON"
            disabled={!form}
            onChange={handleImportFile}
          />
          <Button
            type="button"
            variant="outline"
            disabled={!form}
            onClick={() => importInputRef.current?.click()}
          >
            <icon.upload className="h-4 w-4" />
            Import JSON
          </Button>
        </>
      )}
      {supportsConfigurationTransfer && mode !== "create" && doc && (
        <><label className="flex items-center gap-2 type-body-sm"><input type="checkbox"
          checked={includeMetadata} onChange={event => setIncludeMetadata(event.target.checked)} />Include metadata</label><button
          type="button"
          onClick={() => downloadJson(`${spec.key}_${String(id)}`, includeMetadata
            ? configurationWithMetadata(configurationContent(transferDocument()), doc)
            : configurationContent(transferDocument()))}
          className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:bg-muted"
        >
          <icon.download className="h-4 w-4" />
          Export JSON
        </button></>
      )}
      {supportsConfigurationTransfer && mode !== "create" && doc && canEdit && (
        <Link
          to={`/admin/${spec.key}/create`}
          state={{ copiedDocument: spec.key === "users" ? transferDocument() : doc }}
          className="inline-flex items-center gap-2 rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:bg-muted"
        >
          <icon.copyPlus className="h-4 w-4" />
          Copy as new
        </Link>
      )}
      <Link to={`/admin/${spec.key}`} className="rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:bg-muted">
        Back to list
      </Link>
    </div>
  )
}

export function SystemRecordNotice({ state }: { state: AdminEditorState }) {
  const { systemPermission } = state
  return <>
    {systemPermission && (
      <Surface as="section" variant="panel" className="flex items-start gap-3 p-3">
        <icon.lockKeyhole className="mt-0.5 h-4 w-4 shrink-0 text-muted-foreground" />
        <div>
          <h2 className="text-sm font-semibold">System-installed record</h2>
          <p className="text-xs text-muted-foreground">
            This record is maintained by Coyote4 installation tools. Administrative edits, deactivation, and deletion are disabled. Account passwords use the dedicated password workflow.
          </p>
        </div>
      </Surface>
    )}

  </>
}

export function AdminEditorContent({ state, usesSchema = true, children }: { state: AdminEditorState; usesSchema?: boolean; children: ReactNode }) {
  const { accessQuery, allowed, requiredPermission, contextQuery, form, doc } = state
  if (accessQuery.isLoading || (allowed && contextQuery.isLoading)) {
    return (
      <Surface as="section" variant="panel" className="flex justify-center p-10">
        <AppLoader label={accessQuery.isLoading ? "Checking administration access" : "Loading admin form"} />
      </Surface>
    )
  }
  if (!allowed) {
    return (
      <Surface as="section" variant="panel" className="p-4">
        <h2 className="text-lg font-bold">Access not assigned</h2>
        <p className="mt-2 rounded-lg border border-warn/30 bg-warn/10 p-3 text-sm text-warn">
          Your roles do not include <code>{requiredPermission}</code>.
        </p>
      </Surface>
    )
  }
  if (contextQuery.error || (usesSchema ? !form : !doc)) {
    return (
      <Surface as="section" variant="panel" className="p-4">
        <h2 className="text-lg font-bold">Unable to load form</h2>
        <p className="mt-2 rounded-lg border border-destructive/30 bg-destructive/10 p-3 text-sm text-destructive">
          {displayError(contextQuery.error, "The form schema was not returned by the backend.")}
        </p>
        <p className="mt-2 text-sm text-muted-foreground">
          A 403 means the backend denied access to this workflow. A 404 means the requested record was not found; for users, reopen edit from the Users table so the username business key is used.
        </p>
      </Surface>
    )
  }
  return <><DocumentEditorNotice editor={state.documentEditor} />{children}</>
}
