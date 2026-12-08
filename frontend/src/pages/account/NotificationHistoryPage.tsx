// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import { icon } from "@/lib/assets"
import { PageShell } from "@/components/layout/PageShell"
import { Button } from "@/components/ui/button"
import { TimeDisplay } from "@/components/ui/time-display"
import { MarkdownText } from "@/components/comments/MarkdownText"
import { NotificationRowActions } from "@/components/notifications/NotificationRowActions"
import { NotificationSeverityBadge } from "@/components/notifications/NotificationSeverityBadge"
import { useNotifications } from "@/components/notifications/use-notifications"

export function NotificationHistoryPage() {
  const { notifications, inboxError, unreadCount, markRead, markAllRead, clear } = useNotifications()
  return <PageShell eyebrow="Account" title="Notifications" actions={<>
    <Button variant="outline" onClick={markAllRead} disabled={!unreadCount}><icon.checkCheck className="h-4 w-4" />Mark read</Button>
    <Button variant="outline" onClick={clear} disabled={!notifications.length} title="Remove notifications from your inbox"><icon.trash2 className="h-4 w-4" />Clear</Button>
  </>}>
    <Surface as="section" variant="panel" className="divide-y divide-border overflow-hidden">
      {inboxError && <output className="block px-3 py-2 text-sm text-muted-foreground">{inboxError}</output>}
      {!notifications.length && !inboxError && <div className="flex min-h-48 items-center justify-center gap-3 text-muted-foreground"><icon.bell className="h-6 w-6" /><p>No notifications yet</p></div>}
      {notifications.map((notification) => <article key={notification.id} data-read={Boolean(notification.read)} className="notification-row flex items-start gap-2 px-3 py-3">
        <details className="min-w-0 flex-1" onToggle={(event) => { if (event.currentTarget.open && !notification.read) markRead(notification.id) }}>
          <summary className="cursor-pointer rounded px-2 py-1 focus-visible:outline-2 focus-visible:outline-ring">
            <span className="ml-1 inline-flex max-w-full flex-wrap items-center gap-2 align-middle"><NotificationSeverityBadge notification={notification} /><span className="notification-title min-w-0 break-words text-sm [overflow-wrap:anywhere]"><span className="sr-only">{notification.read ? "Read: " : "Unread: "}</span>{notification.title}</span></span>
          </summary>
          <div className="space-y-3 overflow-auto px-3 py-3">
            {notification.isBroadcast ? <MarkdownText text={notification.message} className="break-words [overflow-wrap:anywhere]" /> : <p className="whitespace-pre-wrap break-words text-sm">{notification.message}</p>}
            {notification.resource?.uri && <a className="link-text" href={notification.resource.uri}>Open details</a>}
            <div className="flex flex-wrap gap-3 type-meta text-muted-foreground"><span>{notification.read ? "Read" : "Unread"}</span><span>{notification.source}</span><TimeDisplay value={notification.createdAt} mode="full" />{notification.expiresAt && <span>Expires <TimeDisplay value={notification.expiresAt} mode="full" /></span>}</div>
          </div>
        </details>
        <NotificationRowActions notification={notification} />
      </article>)}
    </Surface>
  </PageShell>
}
