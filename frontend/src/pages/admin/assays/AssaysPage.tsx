// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import {
  AdminActionDialog,
  AdminListContent,
  AdminListToolbar,
  AdminRowActions,
} from "@/components/admin/AdminListControls";
import { useAdminList } from "@/components/admin/useAdminList";
import { DataTable } from "@/components/data-table/DataTable";
import { PageShell } from "@/components/layout/PageShell";
import { TableBadge } from "@/components/ui/table-badge";
import type { ColumnDef } from "@tanstack/react-table";
import { icon } from "@/lib/assets"
import { Link } from "react-router-dom";
import { adminCell, adminColumnTitle, adminExportValue, adminFields } from "../resource-list";
import { filters, columns as preferredColumns, resource as spec } from "./resource";

export function AssaysPage() {
  const state = useAdminList({ spec, filters, preferredColumns });
  const { data, rows, visibleRows, canCreate } = state;
  const fields = adminFields(preferredColumns, rows);
  const tableColumns: ColumnDef<Record<string, unknown>>[] = [
    ...fields.map((field): ColumnDef<Record<string, unknown>> => field === "covered_genes_count" ? {
      id: field,
      header: "Covered Genes",
      accessorKey: "covered_genes_count",
      cell: ({ row }) => <span className="tabular-nums">{row.original.covered_genes_count as number}</span>,
      meta: { exportValue: (row: Record<string, unknown>) => row.covered_genes_count },
    } : field === "accredited" ? {
      id: field,
      header: "Accredited",
      accessorFn: (row) => row.accredited === true ? "Yes" : row.accredited === false ? "No" : "-",
      cell: ({ getValue }) => (
        <TableBadge className={getValue() === "Yes"
          ? "rounded-full border-pass/60 bg-pass/15 font-semibold text-pass"
          : "rounded-full border-muted-foreground/60 bg-muted font-semibold text-muted-foreground"}>
          {getValue<string>()}
        </TableBadge>
      ),
      meta: { exportValue: (row: Record<string, unknown>) => adminExportValue(field, row) },
    } : ({
      id: field,
      header: adminColumnTitle(field),
      accessorFn: (row) => adminExportValue(field, row),
      cell: ({ row }) =>
        adminCell(field, row.original, {
          roleColors: data?.roles || {},
          primaryIdentifier: field === spec.idKeys[0],
        }),
      meta: {
        exportValue: (row: Record<string, unknown>) => adminExportValue(field, row),
        cellClassName: field === "permissions" ? "min-w-64" : undefined,
      },
    })),
    {
      id: "actions",
      header: "Actions",
      enableSorting: false,
      cell: ({ row }) => <AdminRowActions state={state} spec={spec} row={row.original} />,
    },
  ];
  return (
    <PageShell
      eyebrow="Admin"
      title={spec.title}
      description={spec.description}
      actions={
        <>
          {canCreate && (
            <Link
              to="/admin/asp/create"
              className="inline-flex items-center gap-2 rounded-lg bg-primary px-3 py-2 text-sm font-bold text-primary-foreground shadow-sm"
            >
              <icon.plus className="h-4 w-4" />
              Create
            </Link>
          )}
          <Link
            to="/admin"
            className="rounded-lg border border-border px-3 py-2 text-sm font-semibold hover:bg-muted"
          >
            Admin home
          </Link>
        </>
      }
    >
      <Surface variant="card" className="p-3">
        <AdminListToolbar state={state} spec={spec} />
        <AdminListContent state={state} spec={spec}>
          <DataTable columns={tableColumns} data={visibleRows} filename="asp.csv" rowLabel="assays" emptyMessage={state.emptyMessage} hideSearch />
        </AdminListContent>
      </Surface>

      <AdminActionDialog state={state} spec={spec} />
    </PageShell>
  );
}
