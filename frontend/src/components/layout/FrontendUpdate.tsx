// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState } from "react"
import { useIsMutating, useQuery } from "@tanstack/react-query"
import { Button } from "@/components/ui/button"
import { ConfirmationDialog } from "@/components/ui/confirmation-dialog"
import { appPath } from "@/lib/runtime-paths"

/** A missing marker, login redirect or network outage cannot establish an update. */
async function deployedBuild(signal: AbortSignal): Promise<string | null> {
  try {
    const response = await fetch(appPath("/build.json"), {
      signal: AbortSignal.any ? AbortSignal.any([signal, AbortSignal.timeout(15_000)]) : signal,
      cache: "no-store",
      mode: "same-origin",
      redirect: "error",
      referrerPolicy: "no-referrer",
    })
    if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) return null
    const data = await response.json()
    return typeof data?.build === "string" && /^[a-f0-9]{64}$/.test(data.build) ? data.build : null
  } catch {
    return null
  }
}

/** Offer a deliberate reload without interrupting review or an active save. */
export function FrontendUpdate() {
  const current = document.querySelector<HTMLMetaElement>('meta[name="coyote-build"]')?.content
  const [dismissed, setDismissed] = useState<string>()
  const { data: build } = useQuery({
    queryKey: ["frontend-build"],
    queryFn: ({ signal }) => deployedBuild(signal),
    enabled: Boolean(current),
    staleTime: 60_000,
    refetchInterval: 5 * 60_000,
    refetchOnWindowFocus: true,
    refetchOnReconnect: "always",
    meta: { backgroundIndicator: false },
  })
  if (!current || !build || build === current || build === dismissed) return null
  return <UpdateNotice key={build} onDismiss={() => setDismissed(build)} />
}

function UpdateNotice({ onDismiss }: { onDismiss: () => void }) {
  const [confirming, setConfirming] = useState(false)
  const saving = useIsMutating() > 0
  return (
    <>
      <div className="badge-info relative z-30 flex shrink-0 flex-wrap items-center justify-center gap-2 border-b px-3 py-1 text-sm">
        <output>A Coyote4 update is available. Save your work before reloading.</output>
        <Button size="xs" variant="outline" onClick={() => setConfirming(true)}>Reload…</Button>
        <Button size="xs" variant="ghost" onClick={onDismiss}>Later</Button>
      </div>
      <ConfirmationDialog
        open={confirming}
        title="Reload Coyote4?"
        description={saving
          ? "Wait for pending changes to finish before reloading."
          : "Reloading discards unsaved changes in this window. Cancel if you still need to save your work."}
        confirmLabel="Reload"
        confirmDisabled={saving}
        onCancel={() => setConfirming(false)}
        onConfirm={() => window.location.reload()}
      />
    </>
  )
}
