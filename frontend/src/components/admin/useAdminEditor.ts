// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { displayError } from "@/lib/error-messages"
import type { CurrentUserAccess } from "@/lib/access-control"
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control"
import { api } from "@/lib/api"
import { configurationContent } from "@/lib/configuration-transfer"
import { useDocumentEditor } from "@/hooks/useDocumentEditor"
import { notifyActionError, notifySuccess } from "@/lib/notifications"
import {
  formStateFromSpec
} from "@/pages/admin/resource-list"
import {
  assayRevisionQueryKeys, isVersionedAssayResource,
  type AdminFormMode,
  type AdminResourceSpec,
  type FormSpec
} from "@/pages/admin/resource-specs"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useCallback, useEffect, useMemo, useRef, useState, type ChangeEvent } from "react"
import { useLocation, useNavigate, useParams } from "react-router-dom"
const NO_INVALIDATIONS: string[][] = []
export function useAdminEditor({ spec, mode, documentKey, requestBodyKey, usesSchema = true, schemaVariant = "", createQuery = "", importSchemaVariant, transformForm, copyIdentityKey, invalidateKeys = NO_INVALIDATIONS }: {
  spec: AdminResourceSpec; mode: AdminFormMode; documentKey: string; requestBodyKey: string; usesSchema?: boolean; schemaVariant?: string; createQuery?: string; importSchemaVariant?: (document: Record<string, unknown>) => string | undefined; copyIdentityKey?: string; invalidateKeys?: string[][]; transformForm?: (form: FormSpec, user: CurrentUserAccess | undefined) => FormSpec
}) {
  const { id = "" } = useParams()
  const location = useLocation()
  const accessQuery = useCurrentUserAccess()
  const user = accessQuery.data
  const requiredPermission = mode === "create"
    ? spec.permissions.create
    : mode === "edit"
      ? spec.permissions.edit
      : spec.permissions.view
  const allowed = hasPermission(user, requiredPermission)
  const canEdit = hasPermission(user, spec.permissions.edit)
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const [values, setValues] = useState<Record<string, any>>({})
  const currentValues = useRef(values)
  currentValues.current = values
  const loadedValues = useRef<{ key: string; values: Record<string, unknown> } | null>(null)
  const [editorError, setEditorError] = useState("")
  const [pendingImport, setPendingImport] = useState<{
    document: Record<string, any>
    schemaVariant?: string
  } | null>(null)
  const [hasImportedValues, setHasImportedValues] = useState(false)
  const initialCopyApplied = useRef(false)
  const importInputRef = useRef<HTMLInputElement>(null)

  const contextQuery = useQuery({
    queryKey: ["admin-resource-context", spec.key, mode, id, schemaVariant],
    enabled: allowed && (usesSchema || mode !== "create"),
    retry: false,
    refetchOnWindowFocus: mode !== "edit",
    queryFn: () => {
      if (mode === "create") {
        return api.get(`${spec.endpoint}/create_context${createQuery}`).then((res) => res.data)
      }
      return api.get(`${spec.endpoint}/${encodeURIComponent(id)}/context`).then((res) => res.data)
    },
  })

  const form = useMemo(() => {
    const source = contextQuery.data?.form as FormSpec | undefined
    return source && transformForm ? transformForm(source, user) : source
  }, [contextQuery.data?.form, transformForm, user])
  const doc = contextQuery.data?.[documentKey] || null
  const systemManaged = Boolean(doc?.system_managed || doc?.system_installed)
  const systemPermission = systemManaged
  const versionedComponent = isVersionedAssayResource(spec.key)
  const withdrawn = versionedComponent && doc?.is_active === false
  const documentEditor = useDocumentEditor(spec.key, id, mode === "edit" && allowed && Boolean(doc) && !systemPermission && !withdrawn, async () => {
    const result = await contextQuery.refetch()
    if (result.error) throw result.error
  })
  const effectiveMode: AdminFormMode = (systemPermission || withdrawn || !documentEditor.owned) && mode === "edit" ? "view" : mode

  const stageImport = useCallback((source: unknown) => {
    if (!source || typeof source !== "object" || Array.isArray(source)) {
      setEditorError("The selected file must contain one JSON configuration object.")
      return
    }
    const imported = configurationContent(source) as Record<string, unknown>
    if ((spec.key === "users" && "password" in imported)
      || Object.keys(imported).some(key => form?.fields[key]?.display_type === "password")) {
      setEditorError("Import account configuration without passwords. Use the account credential workflow.")
      return
    }
    const importedVariant = importSchemaVariant?.(imported)
    setHasImportedValues(false)
    setPendingImport({ document: imported, schemaVariant: importedVariant })
    setEditorError("")
  }, [form, importSchemaVariant, spec.key])

  const handleImportFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const file = event.target.files?.[0]
    event.target.value = ""
    if (!file) return
    if (file.size > 1024 * 1024) {
      setEditorError("File must be no larger than 1 MiB")
      return
    }
    try {
      stageImport(JSON.parse(await file.text()))
    } catch {
      setEditorError("The selected file is not valid JSON. Export a configuration from Coyote4 or correct the JSON file and try again.")
    }
  }

  useEffect(() => {
    if (!form) return
    const key = `${spec.key}/${mode}/${id}/${schemaVariant}`
    if (mode === "create" && pendingImport) {
      if (
        pendingImport.schemaVariant
        && (pendingImport.schemaVariant !== schemaVariant || contextQuery.isFetching)
      ) return
      setValues(formStateFromSpec(form, pendingImport.document))
      setPendingImport(null)
      setHasImportedValues(true)
      return
    }
    if (mode === "create" && hasImportedValues) return
    if (mode === "create" && !initialCopyApplied.current) {
      const copiedDocument = (location.state as { copiedDocument?: unknown } | null)?.copiedDocument
      if (copiedDocument) {
        initialCopyApplied.current = true
        const identityKey = copyIdentityKey || spec.idKeys[0]
        stageImport({ ...(copiedDocument as Record<string, unknown>), [identityKey]: "" })
        return
      }
      initialCopyApplied.current = true
    }
    const loaded = loadedValues.current
    // Preserve unsaved fields and their revision together; saves still check the lease/version.
    if (mode !== "view" && loaded?.key === key
      && JSON.stringify(currentValues.current) !== JSON.stringify(loaded.values)) return
    const nextValues = formStateFromSpec(form, mode === "edit" || mode === "view" ? doc : null)
    loadedValues.current = { key, values: structuredClone(nextValues) }
    setValues(nextValues)
  }, [id, schemaVariant, contextQuery.isFetching, doc, form, hasImportedValues, location.state, mode, pendingImport, spec.key, spec.idKeys, copyIdentityKey, stageImport])

  const saveMutation = useMutation({
    mutationFn: (payload: any) => {
      const body = { [requestBodyKey]: payload }
      if (mode === "create") return api.post(spec.endpoint, body)
      const versioned = versionedComponent && typeof doc?.version === "number"
      return api.put(`${spec.endpoint}/${encodeURIComponent(id)}`, versioned ? { ...body, expected_version: doc.version } : body, documentEditor.options())
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["admin-resource", spec.key] })
      if (versionedComponent) {
        for (const queryKey of assayRevisionQueryKeys) {
          void queryClient.invalidateQueries({ queryKey })
        }
      }
      for (const queryKey of invalidateKeys) queryClient.invalidateQueries({ queryKey })
      const resourceName = String(values.name || values.username || values.email || values.role_id || values.permission_id || values.asp_id || values.aspc_id || values.isgl_id || id || spec.title)
      notifySuccess(
        `${spec.title} ${mode === "create" ? "created" : "updated"}`,
        `${resourceName} was ${mode === "create" ? "created" : "updated"} successfully.`,
        `Admin ${spec.key}`,
        { type: spec.key, id: id || resourceName, name: resourceName }
      )
      navigate(`/admin/${spec.key}`)
    },
    onError: (error) => {
      setEditorError(displayError(error, "Unable to save resource."))
      notifyActionError(`Unable to save ${spec.title.toLowerCase()}`, error, `Admin ${spec.key}`, {
        type: spec.key,
        id,
        name: String(values.name || values.username || values.email || id || spec.title),
      })
    },
  })

  return { id, accessQuery, user, requiredPermission, allowed, canEdit, navigate, values, setValues, editorError, setEditorError, importInputRef, handleImportFile, contextQuery, form, doc, systemManaged, systemPermission, withdrawn, effectiveMode, saveMutation, documentEditor }
}
export type AdminEditorState = ReturnType<typeof useAdminEditor>
