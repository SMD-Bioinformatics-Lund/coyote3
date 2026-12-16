// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import { icon } from "@/lib/assets"
import { DataTable } from "@/components/data-table/DataTable"
import { PageShell } from "@/components/layout/PageShell"
import { Badge } from "@/components/ui/badge"
import {
  routeEmptyState,
  routeErrorState,
  routeExpectedFields,
  uiRouteRegistry,
  type UiRouteAudit,
} from "@/lib/routes/ui-route-registry"
import type { ColumnDef } from "@tanstack/react-table"

const areaTone: Record<UiRouteAudit["area"], string> = {
  clinical: "border-dna/30 bg-dna/10 text-dna",
  public: "border-panel/30 bg-panel/10 text-panel",
  admin: "border-warn/30 bg-warn/10 text-warn",
  account: "border-primary/30 bg-primary/10 text-primary",
  system: "border-muted-foreground/30 bg-muted text-muted-foreground",
}

const columns: ColumnDef<UiRouteAudit, any>[] = [
  {
    accessorKey: "path",
    header: "Route",
    cell: ({ row }) => <span className="font-medium text-link">{row.original.path}</span>,
  },
  {
    accessorKey: "page",
    header: "Page",
    cell: ({ row }) => <span className="font-medium">{row.original.page}</span>,
  },
  {
    accessorKey: "area",
    header: "Area",
    cell: ({ row }) => (
      <Badge variant="outline" className={`capitalize  ${areaTone[row.original.area]}`}>
        {row.original.area}
      </Badge>
    ),
  },
  {
    id: "api",
    header: "API Dependencies",
    accessorFn: (row) => row.api.join(" "),
    cell: ({ row }) => (
      <div className="flex flex-wrap gap-1">
        {row.original.api.length ? (
          row.original.api.map((item) => (
            <Badge key={item} variant="outline" className="max-w-full whitespace-normal type-body-sm">
              {item}
            </Badge>
          ))
        ) : (
          <span className="text-muted-foreground">No remote data</span>
        )}
      </div>
    ),
  },
  {
    id: "dataUsed",
    header: "Expected Fields",
    accessorFn: (row) => row.dataUsed.join(" "),
    cell: ({ row }) => (
      <div className="leading-5 text-muted-foreground">
        {routeExpectedFields(row.original).join(", ")}
      </div>
    ),
  },
  {
    id: "states",
    header: "Empty / Error States",
    accessorFn: (row) => `${routeEmptyState(row)} ${routeErrorState(row)}`,
    cell: ({ row }) => (
      <div className="space-y-1 leading-5 text-muted-foreground">
        <p><span className="font-medium text-foreground">Empty:</span> {routeEmptyState(row.original)}</p>
        <p><span className="font-medium text-foreground">Error:</span> {routeErrorState(row.original)}</p>
      </div>
    ),
  },
]

export function UiRouteAuditPage() {
  const apiBacked = uiRouteRegistry.filter((route) => route.api.length).length
  return (
    <PageShell
      eyebrow="Admin"
      title="UI Route & Data Audit"
      description="Registered client routes, their API dependencies, expected response fields, and defined empty and error states."
      actions={
        <div className="inline-flex items-center gap-2 rounded-lg border border-border bg-card px-3 py-2 text-sm font-medium shadow-sm">
          <icon.shieldCheck className="h-4 w-4 text-primary" />
          {apiBacked}/{uiRouteRegistry.length} API-backed
        </div>
      }
    >
      <Surface as="section" variant="panel" className="route-audit p-3">
        <DataTable
          columns={columns}
          data={uiRouteRegistry}
          filename="coyote4-ui-route-audit.csv"
          rowLabel="routes"
          searchLabel="Search routes, endpoints and fields"
          searchPlaceholder="Route, endpoint or field…"
        />
      </Surface>
    </PageShell>
  )
}
