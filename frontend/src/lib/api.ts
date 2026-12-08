// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

// A lightweight typed wrapper around native fetch.

import { decodeErrorBody, errorPolicy, publicText, referenceId, recordValue, redactDiagnosticText, responseMessage } from "@/lib/error-messages"
import { notify } from "@/components/notifications/notification-store"
import { apiPath, appPath } from "@/lib/runtime-paths"
import type { ApiOperations } from "@/lib/generated/operations.gen"

export class ApiClientError extends Error {
  notificationShown = true
  handledInline = false
  status?: number
  endpoint?: string
  code?: string
  requestId?: string
  retryAfter?: string

  constructor(message: string, status?: number, endpoint?: string) {
    super(message)
    this.name = "ApiClientError"
    this.status = status
    this.endpoint = endpoint
  }
}

export type ApiResponse<T> = {
  data: T
  status: number
}

type ApiBody = BodyInit | Record<string, unknown> | unknown[] | null | undefined
export type ApiRequestOptions = RequestInit & {
  responseType?: "json" | "blob"
  errorNotice?: "toast" | "inline"
  /** Optional identity checks on public pages handle anonymous responses locally. */
  redirectOnUnauthorized?: boolean
  /** Background polling has its own identity checks and must not update the foreground session. */
  observeSession?: boolean
}

let csrfToken: string | null = null
let sessionRevision = 0

export function setCsrfToken(token: string | null | undefined) {
  const next = token || null
  if (next !== csrfToken || next === null) sessionRevision += 1
  csrfToken = next
}

let errorReportWindow = 0
let errorReportCount = 0

export async function reportUiError(error: unknown, componentStack = ""): Promise<string | undefined> {
  if (!csrfToken) return
  const now = Date.now()
  if (now - errorReportWindow > 60000) {
    errorReportWindow = now
    errorReportCount = 0
  }
  if (errorReportCount >= 10) return
  errorReportCount += 1
  const message = error instanceof Error ? error.message : String(error || "Unknown UI error")
  const stack = error instanceof Error ? error.stack || "" : ""
  // Reporting failures must never trigger another report or replace the original UI error.
  return fetch(apiPath("/client-errors"), {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrfToken },
    body: JSON.stringify({ message: publicText(message, 4000) || "Browser error", stack: redactDiagnosticText(`${stack}\n${componentStack}`).slice(0, 16000) }),
    keepalive: true,
  }).then(response => response.ok ? referenceId(response.headers.get("X-Request-ID")) : undefined).catch(() => undefined)
}

function isBinaryBody(body: unknown) {
  return body instanceof Blob || body instanceof ArrayBuffer || ArrayBuffer.isView(body)
    || (typeof ReadableStream !== "undefined" && body instanceof ReadableStream)
}

function encodeBody(body: ApiBody): BodyInit | undefined {
  if (body === undefined || body === null) return undefined
  if (body instanceof FormData || body instanceof Blob || body instanceof URLSearchParams || typeof body === "string") return body
  if (isBinaryBody(body)) return body as BodyInit
  return JSON.stringify(body)
}

// Only fixed resource names may enter notifications. Remaining segments can identify a case.
const resourceLabels: Record<string, string> = {
  samples: "samples", reports: "reports", variants: "variants", findings: "findings",
  dashboard: "the dashboard", admin: "administration data", resources: "resources",
  knowledgebase: "knowledgebase evidence", auth: "account information",
  notifications: "notifications", internal: "service data", public: "the public catalog",
  health: "service status", users: "user accounts", system: "system settings",
}

async function request<T = any>(endpoint: string, requestOptions: ApiRequestOptions = {}): Promise<ApiResponse<T>> {
  const { errorNotice = "toast", redirectOnUnauthorized = true, observeSession = true, responseType = "json", ...options } = requestOptions
  const url = apiPath(endpoint)
  const isFormData = options.body instanceof FormData
  const method = (options.method ?? "GET").toUpperCase()
  if (method === "POST" && (endpoint === "/auth/sessions" || endpoint === "/auth/session")) sessionRevision += 1
  const requestSessionRevision = sessionRevision
  const headers = new Headers(options.headers)
  if (!isFormData && !isBinaryBody(options.body) && !(options.body instanceof URLSearchParams) && !headers.has("Content-Type")) headers.set("Content-Type", "application/json")
  if (csrfToken && !["GET", "HEAD", "OPTIONS"].includes(method)) {
    headers.set("X-CSRF-Token", csrfToken)
  }

  const resource = endpoint.split(/[/?#]/)[1] || ""
  const knownResource = Object.hasOwn(resourceLabels, resource)
  const readOnly = ["GET", "HEAD", "OPTIONS"].includes(method)
  const action = endpoint === "/auth/providers" ? "Load sign-in options"
    : method === "POST" && endpoint === "/auth/sessions" ? "Sign in"
    : `${readOnly ? "Load" : method === "DELETE" ? "Delete" : "Submit"} ${knownResource ? resourceLabels[resource] : "request"}`
  const recovery = action === "Sign in" ? "Refresh the page to check your session before signing in again."
    : readOnly ? errorPolicy.readHint : errorPolicy.writeHint
  const source = knownResource ? `${method} /${resource}` : method

  function failure(message: string, status: number, code: string | undefined, title = action,
    requestId?: string, retryAfter?: string) {
    const explanation = [
      message, retryAfter && `Retry after: ${retryAfter}${/^\d+$/.test(retryAfter) ? " seconds" : ""}.`,
      requestId && `Reference: ${requestId}`,
    ].filter(Boolean).join(" ")
    if (errorNotice === "toast") notify({
      tone: status >= 400 && status < 500 ? "warning" : "error",
      title: `Could not ${title.charAt(0).toLowerCase()}${title.slice(1)}`, message: explanation, source,
    })
    const error = new ApiClientError(`${title}: ${explanation}`, status, endpoint)
    error.notificationShown = errorNotice === "toast"
    error.handledInline = errorNotice === "inline"
    error.code = code
    error.requestId = requestId
    error.retryAfter = retryAfter
    return error
  }

  let response: Response
  try {
    response = await fetch(url, { ...options, headers })
  } catch (error) {
    if (recordValue(error).name === "AbortError" || options.signal?.aborted) throw error
    throw failure(`Could not reach Coyote4. ${recovery}`, 0, "network_error")
  }

  // Global 401 interceptor
  if (observeSession && response.status === 401) {
    // A response issued before sign-in/out must not change the replacement session.
    if (requestSessionRevision === sessionRevision) {
      setCsrfToken(null)
      if (redirectOnUnauthorized && window.location.pathname !== appPath("/login")) {
        window.location.href = appPath("/login")
      }
    }
    if (redirectOnUnauthorized) throw new ApiClientError("Unauthorized", 401, endpoint)
  }

  let text: string
  try {
    if (response.ok && responseType === "blob") {
      return { data: await response.blob() as T, status: response.status }
    }
    text = await response.text()
  } catch (error) {
    if (recordValue(error).name === "AbortError" || options.signal?.aborted) throw error
    throw failure(`The response was interrupted. ${recovery}`, 0, "network_error", action,
      referenceId(response.headers.get("X-Request-ID")))
  }
  // Error bodies can be proxy HTML; successful JSON must actually be parseable.
  let data
  if (response.ok) {
    try {
      data = text ? JSON.parse(text) : {}
    } catch {
      throw failure(`The server returned an unreadable response. ${recovery}`, response.status,
        "invalid_response", action, referenceId(response.headers.get("X-Request-ID")))
    }
  } else {
    data = decodeErrorBody(text)
  }

  if (!response.ok) {
    if (observeSession && response.status === 403 && (data?.category || data?.detail?.category) === "password_change_required") {
      if (requestSessionRevision === sessionRevision && window.location.pathname !== appPath("/change-password")) {
        window.location.href = appPath("/change-password")
      }
      throw new ApiClientError("Change your temporary password before continuing.", 403, endpoint)
    }
    const requestId = referenceId(response.headers.get("X-Request-ID")) || referenceId(data?.request_id)
    const retry = response.headers.get("Retry-After")
    let retryAfter: string | undefined
    if (retry && /^\d{1,10}$/.test(retry)) retryAfter = retry
    else if (retry && retry.length <= 64 && !Number.isNaN(Date.parse(retry))) retryAfter = new Date(retry).toUTCString()
    const operation = data?.status === response.status ? publicText(data.operation, 100) : undefined
    throw failure(responseMessage(response.status, data, response.headers?.get("Content-Type") || "", recovery, resource === "auth"), response.status,
      publicText(data?.code, 80), operation || action, requestId, retryAfter)
  }

  if (
    (endpoint === "/auth/sessions" || endpoint === "/auth/session" || endpoint === "/auth/whoami")
    && observeSession && data?.csrf_token
    && requestSessionRevision === sessionRevision
  ) {
    setCsrfToken(data.csrf_token)
  }
  if (endpoint === "/auth/sessions/current" && method === "DELETE" && requestSessionRevision === sessionRevision) setCsrfToken(null)
  return { data: data as T, status: response.status }
}

export const api = {
  getBlob: (endpoint: string, options?: ApiRequestOptions) =>
    request<Blob>(endpoint, { ...options, method: "GET", responseType: "blob" }),
  contract: contractRequest,
  get: <T = any>(url: string, options?: ApiRequestOptions) =>
    request<T>(url, { ...options, method: "GET" }),
  post: <T = any>(url: string, body?: ApiBody, options?: ApiRequestOptions) =>
    request<T>(url, { ...options, method: "POST", body: encodeBody(body) }),
  patch: <T = any>(url: string, body?: ApiBody, options?: ApiRequestOptions) =>
    request<T>(url, { ...options, method: "PATCH", body: encodeBody(body) }),
  put: <T = any>(url: string, body?: ApiBody, options?: ApiRequestOptions) =>
    request<T>(url, { ...options, method: "PUT", body: encodeBody(body) }),
  delete: <T = any>(url: string, options?: ApiRequestOptions) =>
    request<T>(url, { ...options, method: "DELETE" }),
}

type ContractInput<K extends keyof ApiOperations> = Omit<ApiOperations[K]["request"], "url"> & {
  signal?: AbortSignal
}

/** Send a schema-checked operation through the existing session, CSRF and error handling. */
async function contractRequest<K extends keyof ApiOperations>(
  operation: K,
  input: ContractInput<K>,
): Promise<ApiResponse<ApiOperations[K]["response"]>> {
  const separator = operation.indexOf(" ")
  const method = operation.slice(0, separator)
  const parameters = input as { path?: Record<string, unknown>; query?: Record<string, unknown>; headers?: Record<string, unknown>; body?: ApiBody; signal?: AbortSignal }
  const endpoint = operation.slice(separator + 1).replace(/\{([^}]+)\}/g, (_, key: string) => {
    const value = parameters.path?.[key]
    if (value == null) throw new Error(`Missing API path parameter: ${key}`)
    return encodeURIComponent(String(value))
  })
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(parameters.query ?? {})) {
    if (value == null) continue
    for (const item of Array.isArray(value) ? value : [value]) query.append(key, String(item))
  }
  return request<ApiOperations[K]["response"]>(endpoint + (query.size ? `?${query}` : ""), {
    method, signal: parameters.signal, body: encodeBody(parameters.body),
    headers: Object.fromEntries(Object.entries(parameters.headers ?? {})
      .filter(([, value]) => value != null).map(([key, value]) => [key, String(value)])),
  })
}
