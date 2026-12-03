// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { cn } from "@/lib/utils"

export function columnAlign(id: string) {
  return id === "tier" || id === "select" ? "center" : "left"
}

export function defaultColumnClass(id: string) {
  if (id === "badges") return "w-14 min-w-14 max-w-14"
  if (id === "tier") return "w-14 min-w-14"
  return ""
}

export function tableCellClass(id: string, extra?: string) {
  return cn("min-w-0 overflow-hidden align-middle", columnAlign(id) === "center" ? "text-center" : "text-left", defaultColumnClass(id), extra)
}
