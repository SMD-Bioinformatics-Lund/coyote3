// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

/** Keep workspace density tied to the current display across window resizes. */
export function trackDisplayLayout(win: Window) {
  const style = win.document.documentElement.style
  let previousWidth = 0
  let previousHeight = 0

  function update() {
    // Screen dimensions already account for OS scaling. Using the full screen
    // also keeps the scale stable when the Dock or browser chrome disappears.
    const { width, height } = win.screen
    if (width === previousWidth && height === previousHeight) return
    previousWidth = width
    previousHeight = height
    if (width <= 0 || height <= 0) {
      style.removeProperty("--workspace-unit")
      style.removeProperty("--workspace-max-width")
      return
    }

    const referenceWidth = Math.min(width, height * 16 / 9)
    style.setProperty("--workspace-unit", `${referenceWidth / 100}px`)
    // Keep standard and 4K desktops fluid. On panoramic displays, center
    // a 16:9 working area up to the width of a QHD desktop.
    if (width >= height * 2) {
      style.setProperty("--workspace-max-width", `${Math.min(2560, referenceWidth)}px`)
    } else {
      style.removeProperty("--workspace-max-width")
    }
  }

  update()
  // Some browsers expose Screen as a plain object without change events.
  const screenEvents = win.screen instanceof EventTarget ? win.screen : undefined
  screenEvents?.addEventListener("change", update)
  win.addEventListener("resize", update)
  win.addEventListener("focus", update)
  win.addEventListener("pageshow", update)
  return () => {
    screenEvents?.removeEventListener("change", update)
    win.removeEventListener("resize", update)
    win.removeEventListener("focus", update)
    win.removeEventListener("pageshow", update)
  }
}
