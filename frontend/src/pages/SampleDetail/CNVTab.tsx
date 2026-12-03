// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import { useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { useLocation } from "react-router-dom";
import { api } from "@/lib/api";
import { icon } from "@/lib/assets"
import { DataTable } from "@/components/data-table/DataTable";
import { DetailNavigationButton } from "@/components/data-table/DetailNavigationButton";
import { FINDING_NAVIGATION_COLUMN_META } from "@/components/data-table/detail-navigation-column";
import { BulkActionDropdown } from "@/components/data-table/BulkActionDropdown";
import { ServerCsvButton } from "@/components/data-table/ServerCsvButton";
import { AppLoader } from "@/components/layout/AppLoader";
import { ColumnDef } from "@tanstack/react-table";
import { findingRowClass, normalizedCallerList, statusLabels } from "@/lib/variant-helpers";
import { useBulkFindingAction } from "@/hooks/useFindingActions";
import { findingBulkActionOptions, previewBulkAnnotationText } from "@/lib/finding-actions";
import { tieringIsEnabled, useApplicationModules } from "@/lib/app-module-state";
import { sampleFileName, hasSampleFile } from "@/lib/sample-shape";
import { apiPath } from "@/lib/runtime-paths";
import { gensSampleUrl } from "@/lib/external-links";
import { ResizableSplitPane } from "@/components/layout/ResizableSplitPane";
import { Button } from "@/components/ui/button";
import { RotatableImage } from "@/components/detail/RotatableImage";
import {
  ArtefactFrequencyBadges,
  CallerBadges,
  CopyNumberBadge,
  FilterFlagBadges,
  StatusBadges,
} from "@/lib/variant-ui";
import { findingDetailPath } from "@/lib/sample-routing";
import { PinFinding } from "./PinFinding";
import { useFindingCount } from "./finding-comparison";
import { useFindingResults } from "@/hooks/useFindingResults";
import { AnalysisTableCard } from "./AnalysisTableCard";
import { hasPermission, useCurrentUserAccess } from "@/lib/access-control";
import { createRowSelectionColumn } from "@/components/data-table/row-selection-column";
import { matchedKnowledgebaseGenes } from "@/lib/knowledgebase-markers";
import { cnvCopyNumber, cnvRatio, purityAdjustedCopyNumber } from "@/lib/cnv-metrics";

function structuralReadEvidence(cnv: any): string {
  const value = cnv?.SR ?? cnv?.sr ?? cnv?.INFO?.SR;
  if (Array.isArray(value)) return value.length ? value.join(",") : "-";
  return value === null || value === undefined || value === "" ? "-" : String(value);
}

function artefactExportValue(cnv: any): string {
  return Object.keys(cnv || {})
    .filter((key) => key.startsWith("AFRQ_"))
    .map((key) => {
      const label = key.slice("AFRQ_".length);
      const frequency = Number(cnv[key]);
      if (!Number.isFinite(frequency)) return "";
      const count = cnv[`ACOUNT_${label}`];
      const countText =
        count === null || count === undefined || count === "" ? "" : ` (${count} cases)`;
      return `${label}: ${(frequency * 100).toFixed(1)}%${countText}`;
    })
    .filter(Boolean)
    .join(" | ");
}

export function CNVTab({
  sampleId,
  header,
  filterPanel,
}: {
  sampleId: string;
  header?: ReactNode;
  filterPanel?: ReactNode;
}) {
  const controlsQuery = useApplicationModules();
  const { data: filterFlagMetadata } = useQuery({
    queryKey: ["filter-flag-metadata"],
    queryFn: () => api.get("/public/filter-flags/metadata").then((res) => res.data),
    staleTime: 10 * 60 * 1000,
  });
  const cnvBulkActions = findingBulkActionOptions("cnv", {
    tieringEnabled: tieringIsEnabled(controlsQuery.data, "cnv"),
  });
  const bulkAction = useBulkFindingAction(sampleId, "cnv");
  const access = useCurrentUserAccess();
  const canManage = hasPermission(access.data, "cnv:manage");
  const location = useLocation();
  const dialog = useRef<HTMLDialogElement>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [hideProfile, setHideProfile] = useState(false);
  const [profileRotation, setProfileRotation] = useState(0);
  const { page, perPage, tableProps, data, isLoading, error } = useFindingResults(sampleId, "cnvs");

  useFindingCount("cnvs", data?.meta?.count);
  if (isLoading) return <AppLoader label="Loading CNVs" />;
  if (error)
    return (
      <div className="text-destructive p-4 flex gap-2">
        <icon.alertTriangle /> Error loading CNVs
      </div>
    );

  const cnvs = data?.cnvs || [];
  const cnvCount = Number(data?.meta?.count ?? cnvs.length);
  const hasNext = Boolean(data?.meta?.has_next);
  const hasPrevious = Boolean(data?.meta?.has_previous);
  const sample = data?.sample || {};
  const cnvProfileName = sampleFileName(sample, "cnvprofile");
  const hasCnvImage = hasSampleFile(sample, "cnvprofile") && cnvProfileName;
  const gensUrl = gensSampleUrl(sample.name);
  const cosmicCancerGeneMap = data?.cosmic_cancer_gene_map || {};

  const columns: ColumnDef<any, any>[] = [
    createRowSelectionColumn<any>(),
    {
      id: "genes",
      header: "Genes",
      accessorFn: (row) =>
        row.genes
          ?.filter((g: any) => g.class)
          .map((g: any) => g.gene)
          .join(", ") || "",
      cell: ({ row }) => {
        const genesList = row.original.genes || [];
        const primaryGenes = genesList.filter((g: any) => g.class).map((g: any) => g.gene);
        const otherGenesCount = genesList.length - primaryGenes.length;
        return (
          <div className="leading-tight">
            <div
              className="max-w-[120px] wrap-break-word font-medium text-primary"
              title={primaryGenes.join(", ")}
            >
              {primaryGenes.join(", ") || "-"}
            </div>
            {otherGenesCount > 0 && (
              <div className="type-table-value leading-tight text-muted-foreground">
                + {otherGenesCount} other genes
              </div>
            )}
          </div>
        );
      },
    },
    {
      id: "region",
      header: "Region & Size",
      accessorFn: (row) => `${row.chr}:${row.start}-${row.end}`,
      cell: ({ row }) => {
        const cnv = row.original;
        const region = `${cnv.chr}:${cnv.start}-${cnv.end}`;
        return (
          <div className="flex flex-col items-start gap-0.5 text-left leading-tight tabular-nums">
            <span className="type-table-value font-medium whitespace-nowrap">{region}</span>
            <span className="type-table-value text-muted-foreground">
              {cnv.size == null ? "-" : `${Math.abs(cnv.size).toLocaleString()} bp`}
            </span>
          </div>
        );
      },
    },
    {
      id: "callers",
      header: "Callers",
      accessorFn: (row) => normalizedCallerList(row.callers).join(", "),
      cell: ({ row }) => <CallerBadges value={row.original.callers} />,
    },
    {
      id: "filter_flags",
      header: "Filter flags",
      enableSorting: false,
      cell: ({ row }) => <FilterFlagBadges value={row.original.FILTER} metadata={filterFlagMetadata} analysis="cnv" callers={row.original.callers} />,
    },
    {
      id: "copy_number",
      header: "CN",
      accessorFn: (row) => cnvCopyNumber(row),
      cell: ({ row }) => {
        const cnv = row.original;
        const ratio = cnvRatio(cnv);
        const copyNumber = cnvCopyNumber(cnv);
        if (ratio === null || copyNumber === null)
          return <span className="text-muted-foreground">-</span>;
        return (
          <div className="flex items-center gap-2 leading-tight">
            <CopyNumberBadge value={ratio > 0 ? "gain" : "loss"} label={copyNumber.toFixed(2)} />
            <span className="type-table-value text-muted-foreground">({ratio.toFixed(2)})</span>
          </div>
        );
      },
    },
    {
      id: "purity",
      header: sample.purity ? `Purity ${sample.purity}` : "Purity",
      accessorFn: (row) => purityAdjustedCopyNumber(row, sample.purity),
      enableSorting: false,
      cell: ({ row }) => {
        const adjusted = purityAdjustedCopyNumber(row.original, sample.purity);
        return (
          <span className="type-table-value text-muted-foreground">
            {adjusted === null ? "-" : adjusted.toFixed(2)}
          </span>
        );
      },
    },
    {
      id: "sr",
      header: "SR (ref/alt)",
      accessorFn: (row) => structuralReadEvidence(row),
      cell: ({ row }) => (
        <span className="type-table-value text-muted-foreground">
          {structuralReadEvidence(row.original)}
        </span>
      ),
    },
    {
      id: "status",
      header: "Status",
      accessorFn: (row) =>
        [statusLabels(row), row.noteworthy ? "Noteworthy" : "", row.NORMAL ? "Normal" : ""]
          .filter(Boolean)
          .join(" | "),
      meta: {
        exportValue: (row: any) =>
          [statusLabels(row), row.noteworthy ? "Noteworthy" : "", row.NORMAL ? "Normal" : ""]
            .filter(Boolean)
            .join(" | "),
      },
      cell: ({ row }) => (
        <StatusBadges
          finding={row.original}
          cosmicCancerGenes={matchedKnowledgebaseGenes(
            (row.original.genes || []).map((gene: any) => gene?.gene || gene?.name),
            cosmicCancerGeneMap,
          )}
        />
      ),
    },
    {
      id: "artefact",
      header: "Artefact",
      accessorFn: artefactExportValue,
      meta: { exportValue: artefactExportValue },
      cell: ({ row }) => <ArtefactFrequencyBadges finding={row.original} />,
    },
    {
      id: "actions",
      header: "",
      meta: FINDING_NAVIGATION_COLUMN_META,
      cell: ({ row, table }) => {
        const href = findingDetailPath(sampleId, "cnv", row.original._id);
        return (
          <div className="flex items-center justify-center gap-1.5">
            <PinFinding row={row} table={table} label={"CNV"} href={href} />
            <DetailNavigationButton
              to={href}
              state={{ from: `${location.pathname}${location.search}` }}
              label="View CNV details"
              description="Open the complete CNV record, evidence, comments, and classification controls."
            />
          </div>
        );
      },
    },
  ];

  const tablePane = (
    <AnalysisTableCard header={<div className="flex flex-wrap items-center gap-2">
      {header || <h2 className="type-card-title">CNVs</h2>}
      {hasCnvImage && <button type="button" className="cnv-profile-open link-text text-xs" aria-haspopup="dialog"
        onClick={() => { setDialogOpen(true); dialog.current?.showModal() }}>View profile</button>}
      {hasCnvImage && <button type="button" className="cnv-profile-toggle link-text text-xs" aria-expanded={!hideProfile}
        onClick={() => setHideProfile(value => !value)}>{hideProfile ? "Show profile" : "Hide profile"}</button>}
    </div>} filterPanel={filterPanel}>
      <DataTable
        columns={columns}
        data={cnvs}
        rowLabel="CNVs"
        totalCount={cnvCount}
        page={Number(data?.meta?.page ?? page)}
        perPage={perPage === 0 ? 0 : Number(data?.meta?.per_page ?? perPage)}
        hasNext={hasNext}
        hasPrevious={hasPrevious}
        {...tableProps}
        filename={`cnvs_${sampleId}.csv`}
        getRowClassName={findingRowClass}
        renderToolbar={
          canManage
            ? (table) => (
                <BulkActionDropdown
                  selectedIds={table.getSelectedRowModel().rows.map(row => String(row.original._id))}
                  actions={cnvBulkActions}
                  isPending={bulkAction.isPending}
                  automaticTextAvailable
                  onPreviewAutomaticText={action => previewBulkAnnotationText(sampleId, action, table.getSelectedRowModel().rows.map(row => String(row.original._id)), "cnv")}
                  onAction={(action, options) =>
                    bulkAction.mutateAsync({
                      action,
                      includeAutomaticText: options?.includeAutomaticText,
                      annotationRuleHash: options?.annotationRuleHash,
                      resourceIds: table
                        .getSelectedRowModel()
                        .rows.map((row: any) => String(row.original._id)),
                    })
                  }
                />
              )
            : undefined
        }
        hideExport={!hasPermission(access.data, "cnv:download")}
        renderExportButton={() => (
          <ServerCsvButton
            endpoint={`/samples/${sampleId}/cnvs/exports/context`}
            fallbackFilename={`${sampleId}.filtered.cnvs.csv`}
            label="Export to CSV"
          />
        )}
      />
    </AnalysisTableCard>
  );

  const profilePane = hasCnvImage ? (
    <Surface variant="card" className="cnv-profile-column w-full min-w-0">
      <div className="cnv-profile-sticky">
        <div className="flex items-center justify-between border-b border-border/50 bg-muted/50 p-2">
          <h4 className="flex items-center gap-2 text-sm font-semibold">
            <icon.image className="size-4" /> CNV Profile
          </h4>
          <div className="flex items-center gap-2">
            <span className="text-xs type-numeric text-muted-foreground">{profileRotation}°</span>
            <Button
              type="button"
              variant="outline"
              size="icon-sm"
              title={
                profileRotation === 0 ? "Rotate profile 90 degrees" : "Restore original orientation"
              }
              aria-label={
                profileRotation === 0
                  ? "Rotate CNV profile 90 degrees"
                  : "Restore CNV profile orientation"
              }
              onClick={() => setProfileRotation((rotation) => (rotation === 0 ? 90 : 0))}
            >
              <icon.rotateCw aria-hidden="true" />
            </Button>
          </div>
        </div>
        <div className="flex min-w-0 flex-col p-1">
          <RotatableImage
            key={cnvProfileName}
            src={apiPath(`/samples/${sampleId}/plots/${cnvProfileName}`)}
            href={apiPath(`/samples/${sampleId}/plots/${cnvProfileName}`)}
            alt={`CNV profile for ${sample.name || sampleId}`}
            rotation={profileRotation}
            fit="width"
            className="p-2"
          />
          {gensUrl ? (
            <div className="mt-3 flex justify-center">
              <a
                href={gensUrl}
                target="_blank"
                rel="noreferrer"
                className="rounded bg-primary/10 px-3 py-1.5 text-xs font-bold text-primary transition-colors hover:bg-primary/20"
              >
                Open in GENS
              </a>
            </div>
          ) : null}
        </div>
      </div>
    </Surface>
  ) : null;

  return (
    <div className="cnv-findings">
      {hasCnvImage && <dialog ref={dialog} onClose={() => setDialogOpen(false)} className="cnv-profile-dialog" aria-label="CNV profile">
        <button type="button" className="link-text m-2" onClick={() => dialog.current?.close()}>Close profile</button>
        {dialogOpen && profilePane}
      </dialog>}
      {profilePane && !hideProfile ? (
        <Surface variant="inset" className="rounded-xl p-1">
          <ResizableSplitPane
            primary={tablePane}
            secondary={profilePane}
            storageKey="coyote4:cnv-profile-split"
            initialPrimarySize={65}
            minPrimarySize={35}
            maxPrimarySize={80}
            separatorLabel="Resize CNV table and profile panes"
          />
        </Surface>
      ) : (
        tablePane
      )}
    </div>
  );
}
