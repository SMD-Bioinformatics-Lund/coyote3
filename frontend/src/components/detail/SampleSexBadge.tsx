// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Badge } from "@/components/ui/badge"
import { icon } from "@/lib/assets"
import type { SamplesDoc } from "@/lib/generated/types.gen"

export function SampleSexBadge({ sex }: { sex: SamplesDoc["sex"] }) {
  if (sex === "unknown") return <Badge variant="neutral">Sex unknown</Badge>
  if (sex !== "male" && sex !== "female") return null

  const Icon = sex === "female" ? icon.venus : icon.mars
  return <Badge variant="neutral">
    <Icon aria-hidden="true" />
    <span className="sr-only">Sex: </span>{sex === "female" ? "Female" : "Male"}
  </Badge>
}
