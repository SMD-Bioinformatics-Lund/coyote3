// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { logo } from "@/lib/assets"
import { appPath } from "@/lib/runtime-paths"
import { cn } from "@/lib/utils"

/** The surrounding status or button supplies the operation's accessible name. */
export function LoadingIndicator({ className }: { className?: string }) {
  return (
    <svg
      viewBox="0 0 192 212"
      aria-hidden="true"
      focusable="false"
      className={cn("coyote-loader size-4 shrink-0", className)}
    >
      {/* Use the animal from the approved emblem, pivoting at its open muzzle. */}
      <g transform="translate(-82 3)">
        <use
          href={`${appPath(logo.coyoteEmblem.src)}#original-howling-coyote`}
          transform="rotate(-8 175 92)"
        />
        <g transform="translate(175 92) rotate(-45)" fill="none" strokeLinecap="round">
          {[0.16, 0.31, 0.46, 0.61, 0.76].map((radius, index) => (
            <path
              key={radius}
              className="coyote-howl-wave"
              d="M 86.6 -50 A 100 100 0 0 1 86.6 50"
              vectorEffect="non-scaling-stroke"
              transform={`scale(${radius})`}
              style={{ animationDelay: `${index * 240}ms` }}
            />
          ))}
        </g>
      </g>
    </svg>
  )
}
