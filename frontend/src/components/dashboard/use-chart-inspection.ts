// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState, type KeyboardEvent } from "react"

/** Preview a mark on hover or focus, or retain it on click until toggled or dismissed. */
export function useChartInspection() {
  const [preview, setPreview] = useState<string | null>(null)
  const [pinned, setPinned] = useState<string | null>(null)

  function toggle(key: string) {
    setPreview(null)
    setPinned(current => current === key ? null : key)
  }

  function onKeyDown(event: KeyboardEvent) {
    if (event.key === "Escape") {
      setPinned(null)
      setPreview(null)
    }
  }

  function button(key: string) {
    return {
      "aria-pressed": pinned === key,
      onMouseEnter: () => setPreview(key),
      onMouseLeave: () => setPreview(null),
      onFocus: () => setPreview(key),
      onBlur: () => setPreview(null),
      onClick: () => toggle(key),
    }
  }

  function svgButton(key: string) {
    return {
      ...button(key),
      role: "button",
      tabIndex: 0,
      onKeyDown(event: KeyboardEvent<SVGElement>) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault()
          toggle(key)
        }
      },
    }
  }

  return { active: pinned ?? preview, button, svgButton, setPreview, toggle, onKeyDown }
}
