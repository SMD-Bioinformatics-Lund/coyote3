// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

/** Fit the sticky panel below the sample header and above the application footer. */
export function fitFindingFilters(panel: HTMLElement | null) {
  const viewport = panel?.closest("main")
  if (!panel || !viewport) return

  const measure = () => {
    const bounds = viewport.getBoundingClientRect()
    const top = Math.max(bounds.top, panel.getBoundingClientRect().top)
    panel.style.maxHeight = `calc(${Math.max(0, bounds.bottom - top)}px - 0.75rem)`
  }
  measure()
  const observer = new ResizeObserver(measure)
  observer.observe(viewport)
  if (viewport.firstElementChild) observer.observe(viewport.firstElementChild)
  viewport.addEventListener("scroll", measure, { passive: true })
  return () => {
    observer.disconnect()
    viewport.removeEventListener("scroll", measure)
  }
}
