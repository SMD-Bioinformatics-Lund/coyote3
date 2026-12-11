// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { createContext } from "react"
import type { AppNotification, NotificationInput } from "./notification-store"

export type NotificationContextValue = {
  notifications: AppNotification[]
  historyWindow: { page: number, ids: Set<string>, hasNext: boolean }
  changeHistoryPage: (page: number) => void
  clinicalUpdatesDegraded?: boolean
  inboxError?: string
  unreadCount: number
  push: (input: NotificationInput) => AppNotification | null
  markRead: (id: string) => void
  markUnread: (id: string) => void
  markAllRead: () => void
  remove: (id: string) => void
  clear: () => void
}

export const NotificationContext = createContext<NotificationContextValue | null>(null)
