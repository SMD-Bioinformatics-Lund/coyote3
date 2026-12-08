// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { notify } from "@/components/notifications/notification-store"
import type { NotificationResource } from "@/components/notifications/notification-store"
import { ApiClientError } from "@/lib/api"
import { displayError } from "@/lib/error-messages"

export function notifySuccess(title: string, message?: string, source?: string, resource?: NotificationResource) {
  notify({ tone: "success", title, message, source, resource })
}

export function notifyWarning(title: string, message?: string, source?: string, resource?: NotificationResource) {
  notify({ tone: "warning", title, message, source, resource })
}

export function notifyActionError(title: string, error: unknown, source?: string, resource?: NotificationResource) {
  if (error instanceof ApiClientError && (error.notificationShown || error.handledInline)) return
  notify({
    tone: "error",
    title,
    message: displayError(error, "The action could not be completed."),
    source,
    resource,
  })
}
