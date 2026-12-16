// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

/** Give an undersized desktop app window room on launch. The browser can decline. */
export function sizeStandaloneWindow(win: Window) {
  if (win !== win.top || !win.matchMedia?.("(display-mode: standalone)").matches ||
      win.matchMedia("(pointer: coarse)").matches) return

  const navigation = win.performance.getEntriesByType?.("navigation")[0]
  if (!navigation || !("type" in navigation) || navigation.type !== "navigate") return

  // Both measurements use logical pixels. The work area excludes reserved
  // space such as the macOS Dock, including on scaled displays.
  const { availWidth, availHeight, availLeft, availTop } = win.screen as Screen & {
    availLeft?: number
    availTop?: number
  }
  const { outerWidth, outerHeight } = win
  if (outerWidth <= 0 || outerHeight <= 0 || outerWidth > availWidth || outerHeight > availHeight) return

  // Leave a comfortably sized window alone and keep a margin when growing.
  const grow = (size: number, available: number) =>
    size < available * 0.75 ? Math.round(available * 0.85) : size
  const width = grow(outerWidth, availWidth)
  const height = grow(outerHeight, availHeight)
  if (width === outerWidth && height === outerHeight) return

  try {
    // Keep the window on this display, including displays left of the primary.
    if (availLeft !== undefined && availTop !== undefined) {
      const x = Math.max(availLeft, Math.min(win.screenX, availLeft + availWidth - width))
      const y = Math.max(availTop, Math.min(win.screenY, availTop + availHeight - height))
      if (x !== win.screenX || y !== win.screenY) win.moveTo(x, y)
    }
    win.resizeTo(width, height)
  } catch {
    // Window management may be restricted. The layout fits the actual viewport.
  }
}
