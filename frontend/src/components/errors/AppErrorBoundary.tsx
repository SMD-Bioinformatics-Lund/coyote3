// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Component, type ErrorInfo, type ReactNode } from "react"
import { icon } from "@/lib/assets"

import { Button } from "@/components/ui/button"
import { AppFooter } from "@/components/layout/AppFooter"
import { reportUiError } from "@/lib/api"
import { displayError } from "@/lib/error-messages"

type Props = { children: ReactNode }
type State = { error: Error | null; reference?: string }

export class AppErrorBoundary extends Component<Props, State> {
  state: State = { error: null }

  static getDerivedStateFromError(error: Error): State {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Uncaught UI error", displayError(error, "Page rendering failed."))
    void reportUiError(error, info.componentStack || "").then(reference => {
      if (reference) this.setState({ reference })
    })
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="flex h-dvh flex-col overflow-hidden bg-background">
        <main className="app-scroll-viewport flex min-h-0 flex-1 overflow-y-auto p-6">
          <section className="m-auto w-full max-w-lg shrink-0 rounded-lg border border-border bg-card p-6 shadow-sm">
            <icon.alertTriangle className="mb-4 h-8 w-8 text-destructive" aria-hidden="true" />
            <h1 className="text-xl font-bold text-foreground">This view could not be displayed</h1>
            <p className="mt-2 text-sm text-muted-foreground">
              Reload this page. If you were saving a change, check the record after reloading.
              If the error persists, contact support.
            </p>
            {this.state.reference && <p className="mt-2 text-sm">Support reference: {this.state.reference}</p>}
            <Button className="mt-5" onClick={() => window.location.reload()}>
              <icon.refreshCw className="h-4 w-4" />
              Reload page
            </Button>
          </section>
        </main>
        <AppFooter />
      </div>
    )
  }
}
