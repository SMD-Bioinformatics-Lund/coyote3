// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { errorPolicy } from "./generated/error-policy.gen"

export function redactDiagnosticText(value: string) {
  return value
    .replace(/-----BEGIN (?:[A-Z0-9 ]+ )?PRIVATE KEY-----[\s\S]*?(?:-----END (?:[A-Z0-9 ]+ )?PRIVATE KEY-----|$)/g, "[redacted]")
    .replace(/([a-z][a-z0-9+.-]*:\/\/)[^\s/@]+@/gi, "$1[redacted]@")
    .replace(/\b(Bearer|Basic) [a-z0-9._~+/=-]+/gi, "$1 [redacted]")
    .replace(/(\b(?:password|passwd|secret|token|access_token|refresh_token|api[_-]?key|authorization|cookie)["']?\s*[:=]\s*)(?:"[^"]*"|'[^']*'|[^\s,;&}]+)/gi, "$1[redacted]")
}

export function publicText(value: unknown, limit = 450): string | undefined {
  if (typeof value !== "string") return undefined
  const text = redactDiagnosticText(value).replace(/[\u0000-\u001f\u007f-\u009f]/g, " ").trim()
  return text.length > limit ? text.slice(0, limit - 1) + "…" : text || undefined
}

export function displayError(error: unknown, fallback: string): string {
  const message = publicText(error instanceof Error ? error.message : error, 2000) || fallback
  const reference = referenceId(recordValue(error).requestId)
  return reference && !message.includes(`Reference: ${reference}`) ? `${message} Reference: ${reference}` : message
}

export function recordValue(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? value as Record<string, unknown> : {}
}

export function referenceId(value: unknown): string | undefined {
  return typeof value === "string" && /^[a-zA-Z0-9._-]{1,128}$/.test(value) ? value : undefined
}

export function decodeErrorBody(body: string): unknown {
  try { return JSON.parse(body) } catch { return body }
}

const privateText = new RegExp(errorPolicy.privateTextPattern, "i")

export function responseMessage(status: number, value: unknown, contentType: string, recovery: string, authentication = false) {
  const body = recordValue(value)
  const nested = recordValue(body.detail)
  const data = Object.keys(nested).length ? { ...body, ...nested } : body
  const rule = errorPolicy.statuses[String(status) as keyof typeof errorPolicy.statuses]
  const fallback = rule?.message || `Request failed (HTTP ${status})`
  if (status === 401) return fallback
  if (status === 503 && data.category === "module_disabled") return errorPolicy.disabled
  const media = contentType.split(";")[0].trim().toLowerCase()
  const problemResponse = media === "application/problem+json"
  let candidate: unknown
  const responseCategory = errorPolicy.responseCategories.some(category => category === data.category)
  if (responseCategory) candidate = data.details
  else if (typeof value === "string") candidate = value
  else if (!rule || problemResponse) candidate = errorPolicy.reasonFields.map(field => data[field]).find(field => typeof field === "string" && field.trim())
  else if (status < 500) candidate = data.reason || data.error_description
  const excerpt = !authentication && !errorPolicy.protectedStatuses.some(code => code === status)
    && typeof candidate === "string" && candidate.length <= errorPolicy.maxResponseCharacters
    && errorPolicy.responseMediaTypes.some(allowed => allowed === media) && !privateText.test(candidate)
    ? publicText(candidate, errorPolicy.excerptCharacters) : undefined
  if (status >= 500 || !rule) return [fallback, excerpt, recovery].filter(Boolean).join(" ")
  if (problemResponse) return [fallback, excerpt, rule.hint].filter(Boolean).join(" ")
  const rawError = publicText(data.error) || publicText(data.message) || publicText(nested.error)
    || publicText(data.title) || publicText(data.detail) || fallback
  const structured = responseCategory ? undefined
    : data.details || nested.details || nested.message || (Array.isArray(data.detail) ? data.detail : null)
  const issues = Array.isArray(structured) ? structured : recordValue(structured).issues
  const details = Array.isArray(issues)
    ? issues.slice(0, 8).map((value: unknown) => {
        const item = recordValue(value)
        const location = item.loc || item.location
        const field = publicText(item.field) || (Array.isArray(location) ? publicText(location.filter((v: unknown) => typeof v === "string" || typeof v === "number").join("."), 100) : "")
        return [field, publicText(item.msg) || publicText(item.message)].filter(Boolean).join(": ")
      }).concat(issues.length > 8 ? [`${issues.length - 8} more field issues`] : []).join("; ")
    : publicText(structured) || ""
  const hint = publicText(data.hint) || publicText(nested.hint) || (status === 408 ? recovery : rule?.hint)
  return [[rawError, details].filter(Boolean).join(": "), excerpt !== rawError && excerpt !== details ? excerpt : undefined, hint].filter(Boolean).join(" ")
}

export { errorPolicy }
