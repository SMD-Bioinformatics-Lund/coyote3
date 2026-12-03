// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Button } from "@/components/ui/button"
import { icon } from "@/lib/assets"
import type { AppNotification } from "./notification-store"
import { useNotifications } from "./use-notifications"

export function NotificationRowActions({ notification, beforeDismiss }: {
  notification: AppNotification
  beforeDismiss?: () => void
}) {
  const { markRead, markUnread, remove } = useNotifications()
  const label = notification.read ? "Mark notification as unread" : "Mark notification as read"
  const ToggleIcon = notification.read ? icon.mail : icon.checkCheck
  return <div role="group" aria-label={notification.title} className="flex shrink-0 items-center gap-0.5 text-muted-foreground">
    <Button variant="ghost" size="icon-sm" aria-label={label} title={label}
      onClick={() => (notification.read ? markUnread : markRead)(notification.id)}>
      <ToggleIcon aria-hidden="true" />
    </Button>
    <Button variant="ghost" size="icon-sm" aria-label="Remove notification from your inbox" title="Remove notification"
      onClick={() => { beforeDismiss?.(); remove(notification.id) }}>
      <icon.x aria-hidden="true" />
    </Button>
  </div>
}
