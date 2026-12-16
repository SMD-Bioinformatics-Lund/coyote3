// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import { Notice } from "@/components/ui/notice"
import { AppLoader } from "@/components/layout/AppLoader"
import { BulkInstall } from "./BulkInstall"
import { ResourceVersionHistory } from "./ResourceVersionHistory"
import { Button } from "@/components/ui/button"
import { ConfirmationDialog } from "@/components/ui/confirmation-dialog"
import {
  resourceFilterOptionLabel,
  rowDisplayName,
  rowId
} from "@/pages/admin/resource-list"
import {
  isVersionedAssayResource,
  type AdminResourceSpec
} from "@/pages/admin/resource-specs"
import { icon } from "@/lib/assets"
import { SearchInput } from "@/components/ui/search-input"
import type { ReactNode } from "react"
import { Link } from "react-router-dom"
import type { AdminListState } from "./useAdminList"

export function AdminListToolbar({ state, spec }: { state: AdminListState; spec: AdminResourceSpec }) {
  const { q, setQ, resourceFilters, setResourceFilters, listFilterDefinitions, listFilterOptions, visibleRows, rows } = state
  return (
    <div className="mb-3 flex flex-wrap items-end gap-2">
        <SearchInput
          label={`Search ${spec.title.toLowerCase()}`}
          value={q}
          onChange={(event) => setQ(event.target.value)}
          placeholder={`Search ${spec.title.toLowerCase()}...`}
        />
      {listFilterDefinitions.map((definition, index) => (
        <label key={definition.field} className="grid w-52 min-w-0 max-w-full gap-1">
          <span className="type-label text-muted-foreground">{definition.label}</span>
          <select
            value={resourceFilters[definition.field] || ""}
            onChange={(event) => {
              const nextFilters = { ...resourceFilters, [definition.field]: event.target.value }
              listFilterDefinitions.slice(index + 1).forEach(({ field }) => {
                delete nextFilters[field]
              })
              setResourceFilters(nextFilters)
            }}
            className="h-9 rounded-lg border border-input bg-background px-3 text-sm outline-none focus:ring-2 focus:ring-primary/40"
          >
            <option value="">{definition.allLabel}</option>
            {(listFilterOptions[definition.field] || []).map((option) => (
              <option key={option} value={option}>{resourceFilterOptionLabel(definition.field, option)}</option>
            ))}
          </select>
        </label>
      ))}
      {visibleRows.length !== rows.length && <output className="inline-flex responsive-control-height items-center type-body-sm text-muted-foreground">
        {visibleRows.length} of {rows.length} loaded
      </output>}
      {state.canView && ["asp", "aspc", "genelists"].includes(spec.key) && <Button variant="outline" onClick={() => state.setVersionHistory("")}><icon.history />Version history</Button>}
    </div>
  )
}

export function AdminListContent({ state, spec, children }: { state: AdminListState; spec: AdminResourceSpec; children: ReactNode }) {
  const { accessQuery, canList, isLoading, error } = state
  return <>
    {accessQuery.isLoading ? (
      <AppLoader label="Checking administration access" />
    ) : !canList ? (
      <Notice tone="warning">
        You do not have permission to list {spec.title.toLowerCase()}.
      </Notice>
    ) : isLoading ? (
      <AppLoader label={`Loading ${spec.title.toLowerCase()}`} />
    ) : error ? (
      <Notice tone="danger">
        {displayError(error, "Unable to load resource")}
      </Notice>
    ) : (
      <>
        {state.canCreate && (spec.key === "asp" || spec.key === "aspc" || spec.key === "genelists") && <div className="mb-3"><BulkInstall kind={spec.key} /></div>}
        {children}
        {state.canView && state.versionHistory != null && ["asp", "aspc", "genelists"].includes(spec.key) && <ResourceVersionHistory key={`${spec.key}-${state.versionHistory}`} spec={spec} identifier={state.versionHistory} onClose={() => state.setVersionHistory(null)} />}
      </>
    )}
  </>
}

export function AdminRowActions({ state, spec, row, allowInvite = false }: { state: AdminListState; spec: AdminResourceSpec; row: Record<string, unknown>; allowInvite?: boolean }) {
  const { canView, canEdit, canCreate, canDelete, setPendingAction, mutate } = state
  const id = rowId(row, spec)
  const systemManaged = Boolean(row.system_managed || row.system_installed)
  const versionedComponent = isVersionedAssayResource(spec.key)
  const readOnly = systemManaged || (versionedComponent && row.is_active === false)
  return (
    <div className="flex items-center gap-1 *:inline-flex *:size-9 *:shrink-0 *:items-center *:justify-center pointer-coarse:*:size-10">
      {canView && <Link
        to={`/admin/${spec.key}/${encodeURIComponent(id)}/view`}
        className="rounded-md p-1.5 text-primary hover:bg-primary/10"
        title={`View ${id}`}
        aria-label={`View ${id}`}
      >
        <icon.eye className="h-4 w-4" />
      </Link>}
      {canView && versionedComponent && <Button variant="ghost" size="icon-sm" title="Version history" aria-label={`Version history for ${id}`} onClick={() => state.setVersionHistory(id)}><icon.history className="h-4 w-4" /></Button>}
      {canEdit && !readOnly && <Link
        to={`/admin/${spec.key}/${encodeURIComponent(id)}/edit`}
        className="rounded-md p-1.5 text-panel hover:bg-panel/10"
        title="Edit"
        aria-label={`Edit ${id}`}
      >
        <icon.edit className="h-4 w-4" />
      </Link>}
      {spec.canToggle && canEdit && !systemManaged && (
        <button
          onClick={() =>
            setPendingAction({ action: "toggle", id, name: rowDisplayName(row, spec) })
          }
          disabled={mutate.isPending}
          className="rounded-md p-1.5 text-validation hover:bg-validation/10"
          title={row.is_active === false ? "Activate" : "Deactivate"}
          aria-label={`${row.is_active === false ? "Activate" : "Deactivate"} ${id}`}
        >
          <icon.power className="h-4 w-4" />
        </button>
      )}
      {allowInvite && canCreate && (
        <button
          onClick={() => setPendingAction({ action: "invite", id, name: rowDisplayName(row, spec) })}
          disabled={mutate.isPending}
          className="rounded-md p-1.5 text-rna hover:bg-rna/10"
          title="Invite user"
          aria-label={`Invite user ${id}`}
        >
          <icon.mailPlus className="h-4 w-4" />
        </button>
      )}
      {spec.canDelete && canDelete && !readOnly && !(versionedComponent && spec.canToggle && canEdit) && (
        <button
          onClick={() => setPendingAction({ action: "delete", id, name: rowDisplayName(row, spec) })}
          disabled={mutate.isPending}
          className="rounded-md p-1.5 text-destructive hover:bg-destructive/10"
          title={versionedComponent ? "Withdraw" : "Delete"}
          aria-label={`${versionedComponent ? "Withdraw" : "Delete"} ${id}`}
        >
          <icon.trash2 className="h-4 w-4" />
        </button>
      )}
    </div>
  )
}

export function AdminActionDialog({ state, spec }: { state: AdminListState; spec: AdminResourceSpec }) {
  const { pendingAction, setPendingAction, mutate } = state
  const withdrawing = pendingAction?.action === "delete" && isVersionedAssayResource(spec.key)
  return <>
    {pendingAction && (
      <ConfirmationDialog open title={withdrawing ? "Withdraw this resource?" : `Confirm ${pendingAction.action}`}
        variant={pendingAction.action === "delete" ? "destructive" : "default"}
        description={withdrawing ? `${pendingAction.name} will become inactive. Its version history stays available.` : pendingAction.action === "delete"
          ? spec.key === "samples"
            ? `Delete sample ${pendingAction.name}? Its findings, comments, saved reports and report snapshots will be removed. Report files generated by Coyote4 will be permanently erased. Original legacy report files, shared annotations and audit history are retained.`
            : `Delete ${spec.title.toLowerCase()} ${pendingAction.name}? This removes the active resource from the admin workflow.`
          : `Apply ${pendingAction.action} to ${spec.title.toLowerCase()} ${pendingAction.name}?`}
        isPending={mutate.isPending}
        onCancel={() => setPendingAction(null)}
        onConfirm={() => mutate.mutate(pendingAction)}
      />
    )}
  </>
}
