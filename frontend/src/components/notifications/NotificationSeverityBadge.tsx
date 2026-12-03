// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Badge } from "@/components/ui/badge"
import { icon } from "@/lib/assets"
import { cn } from "@/lib/utils"
import type { AppNotification } from "./notification-store"

const severities = {
  info: { Icon: icon.info, style: "badge-info" },
  success: { Icon: icon.checkCircle2, style: "badge-success" },
  warning: { Icon: icon.alertTriangle, style: "badge-warning" },
  error: { Icon: icon.xCircle, style: "badge-danger" },
  critical: { Icon: icon.siren, style: "border-destructive/60 bg-destructive/15 text-destructive" },
  important: { Icon: icon.megaphone, style: "badge-signal" },
}

export function NotificationSeverityBadge({ notification, iconOnly = false }: {
  notification: Pick<AppNotification, "severity" | "tone" | "isBroadcast">
  iconOnly?: boolean
}) {
  // Ordinary inbox entries can carry the server's default info severity alongside an error tone.
  const explicit = notification.severity
  const tone = Object.hasOwn(severities, notification.tone) ? notification.tone : "info"
  const severity = explicit && Object.hasOwn(severities, explicit) && (explicit !== "info" || notification.isBroadcast)
    ? explicit
    : tone
  const { Icon, style } = severities[severity]
  return <Badge variant="outline" className={cn("uppercase", style, iconOnly && "size-6 rounded-full p-0")} title={iconOnly ? severity : undefined}>
    <Icon aria-hidden="true" />
    <span className={iconOnly ? "sr-only" : undefined}>{severity}</span>
  </Badge>
}
