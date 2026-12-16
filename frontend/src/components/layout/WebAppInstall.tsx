// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { createContext, useContext, useId, useLayoutEffect, useState, type ReactNode } from "react"
import { icon } from "@/lib/assets"

interface InstallPrompt extends Event {
  prompt(): Promise<unknown>
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>
}

type InstallAction = "hidden" | "guide" | (() => Promise<void>)
const InstallContext = createContext<InstallAction>("hidden")

/** Retain a browser's single-use offer across sign-in and route changes. */
export function WebAppInstallProvider({ children }: { children: ReactNode }) {
  const [offer, setOffer] = useState<InstallPrompt | null>(null)
  const [installed, setInstalled] = useState(false)
  const [pending, setPending] = useState(false)
  const [standalone, setStandalone] = useState(false)

  useLayoutEffect(() => {
    if (!window.isSecureContext) return
    const display = window.matchMedia("(display-mode: standalone)")
    const updateDisplay = () => setStandalone(display.matches || (navigator as Navigator & { standalone?: boolean }).standalone === true)
    const onOffer = (event: Event) => {
      event.preventDefault()
      setOffer(event as InstallPrompt)
      setInstalled(false)
    }
    const onInstalled = () => {
      setOffer(null)
      setInstalled(true)
    }
    updateDisplay()
    display.addEventListener("change", updateDisplay)
    window.addEventListener("beforeinstallprompt", onOffer)
    window.addEventListener("appinstalled", onInstalled)
    return () => {
      display.removeEventListener("change", updateDisplay)
      window.removeEventListener("beforeinstallprompt", onOffer)
      window.removeEventListener("appinstalled", onInstalled)
    }
  }, [])

  async function install() {
    if (!offer || pending) return
    setOffer(null)
    setPending(true)
    try {
      await offer.prompt()
      if ((await offer.userChoice).outcome === "accepted") setInstalled(true)
    } catch {
      // The browser can revoke its offer. Keep manual instructions available.
    } finally {
      setPending(false)
    }
  }

  const hidden = !window.isSecureContext || standalone || installed || pending
  return (
    <InstallContext.Provider value={hidden ? "hidden" : offer ? install : "guide"}>
      {children}
    </InstallContext.Provider>
  )
}

export function WebAppInstall() {
  const action = useContext(InstallContext)
  const [expanded, setExpanded] = useState(false)
  const guideId = useId()
  if (action === "hidden") return null
  const showGuide = action === "guide" && expanded
  return (
    <>
      <button
        type="button"
        className="flex w-full items-center px-4 py-2.5 text-left text-sm font-normal transition-colors hover:bg-muted/80"
        aria-expanded={action === "guide" ? expanded : undefined}
        aria-controls={showGuide ? guideId : undefined}
        onClick={() => {
          if (action === "guide") setExpanded(!expanded)
          else void action()
        }}
      >
        <icon.download className="mr-3 h-4 w-4 text-primary" aria-hidden="true" />
        {action === "guide" ? "How to install Coyote4" : "Install Coyote4"}
      </button>
      {showGuide && (
        <div id={guideId} className="space-y-2 px-4 pb-3 text-xs leading-relaxed text-muted-foreground">
          <p>In Chrome or Edge, look for Install in the address bar or browser menu.</p>
          <p>In Safari, use File → Add to Dock on Mac or Share → Add to Home Screen on iPhone or iPad.</p>
          <p>If installation is unavailable, keep using this site. Both options need a connection to your center.</p>
        </div>
      )}
    </>
  )
}
