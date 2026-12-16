// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Table, TableHeader, TableRow, TableHead, TableBody, TableCell } from "@/components/ui/table"
import {
  ColumnDef,
  flexRender,
  getCoreRowModel,
  useReactTable,
  getSortedRowModel,
  SortingState,
  getFilteredRowModel,
  getPaginationRowModel,
  type PaginationState,
  type OnChangeFn,
  type Table as ReactTable,
  type FilterFn,
  type ColumnFiltersState,
  type Row,
  type RowSelectionState,
} from "@tanstack/react-table";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { icon } from "@/lib/assets"
import { SearchInput } from "@/components/ui/search-input";
import { Button } from "@/components/ui/button";
import { shortCount } from "@/lib/detail-formatters";
import { cn } from "@/lib/utils";
import { DEFAULT_TABLE_PAGE_SIZE, FINDING_PAGE_SIZE_OPTIONS } from "@/lib/defaults";
import { csvCellText, escapeCsvCell } from "@/lib/csv-export";
import { TableBadge } from "@/components/ui/table-badge";
import { useTablePreferences } from "@/components/data-table/table-preferences";
import {
  resolveTableDensity,
  resolveTableMinimumWidth,
} from "@/components/data-table/table-density";
import { columnAlign, defaultColumnClass, tableCellClass } from "./table-column-style";
import { PageSizeSelect } from "@/components/data-table/PageSizeSelect";
import { SESSION_CHANGED_EVENT } from "@/lib/session-state";
import { notifyActionError } from "@/lib/notifications";
import { downloadText } from "@/lib/browser-download";

export interface CsvExportColumn<TData> {
  header: string;
  value: (row: TData) => unknown;
}

interface DataTableColumnMeta<TData> {
  exportValue?: (row: TData) => unknown;
  searchValue?: (row: TData) => unknown;
  filterOptions?: string[];
  headerClassName?: string;
  cellClassName?: string;
}

interface DataTableProps<TData, TValue> {
  columns: ColumnDef<TData, TValue>[];
  data: TData[];
  filename?: string;
  rowLabel?: string;
  totalCount?: number;
  page?: number;
  perPage?: number;
  hasNext?: boolean;
  hasPrevious?: boolean;
  onPageChange?: (page: number) => void;
  onPerPageChange?: (perPage: number) => void;
  toolbarHeading?: ReactNode;
  renderToolbar?: (table: ReactTable<TData>) => ReactNode;
  renderExportButton?: (table: ReactTable<TData>) => ReactNode;
  hideExport?: boolean;
  hideSearch?: boolean;
  loading?: boolean;
  showColumnFilters?: boolean;
  searchValue?: string;
  onSearchChange?: (value: string) => void;
  searchPlaceholder?: string;
  searchLabel?: string;
  emptyMessage?: string;
  getRowClassName?: (row: NoInfer<TData>) => string;
  sortingState?: SortingState;
  onSortingChange?: (sorting: SortingState) => void;
  manualSorting?: boolean;
  stateKey?: string;
  enablePagination?: boolean;
  findingPageSizes?: boolean;
  progressive?: { hasMore: boolean; busy: boolean; failed: boolean; errorMessage?: string; load: () => void };
  exportColumns?: CsvExportColumn<TData>[];
  prepareExport?: (rows: TData[], signal: AbortSignal) => Promise<{ rows: TData[]; columns: CsvExportColumn<TData>[] }>;
}

export function DataTable<TData, TValue>({
  columns,
  data,
  filename = "export.csv",
  rowLabel = "rows",
  totalCount,
  page = 1,
  perPage,
  hasNext = false,
  hasPrevious = false,
  onPageChange,
  onPerPageChange,
  toolbarHeading,
  renderToolbar,
  renderExportButton,
  hideExport = false,
  hideSearch = false,
  loading = false,
  showColumnFilters = false,
  searchValue,
  onSearchChange,
  searchPlaceholder = "Search all columns...",
  searchLabel,
  emptyMessage = "No results found.",
  getRowClassName,
  sortingState,
  onSortingChange,
  manualSorting = false,
  stateKey,
  enablePagination = true,
  findingPageSizes = false,
  progressive,
  exportColumns,
  prepareExport,
}: DataTableProps<TData, TValue>) {
  const tableContainerRef = useRef<HTMLDivElement>(null);
  const viewportRef = useRef<HTMLDivElement>(null);
  const [scrollable, setScrollable] = useState(false);
  const [tableContainerWidth, setTableContainerWidth] = useState(0);
  const { pageSize: preferredPageSize, setPageSize: persistPageSize } = useTablePreferences();
  const serverPaginated = Boolean(onPageChange);
  const [localFindingSize, setLocalFindingSize] = useState<number>(DEFAULT_TABLE_PAGE_SIZE);
  const chosenSize = perPage ?? (findingPageSizes ? localFindingSize : preferredPageSize);
  const effectivePageSize = chosenSize || Math.max(1, data.length);
  const moreRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const target = moreRef.current;
    if (!target || !progressive?.hasMore || progressive.busy || progressive.failed || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) progressive.load();
    }, { rootMargin: "0px 0px 160px" });
    observer.observe(target);
    return () => observer.disconnect();
  }, [progressive]);
  const tableStateKey = `coyote4.table.${stateKey || filename}`;
  const [internalSorting, setInternalSorting] = useState<SortingState>(() => {
    if (typeof window === "undefined" || sortingState) return [];
    try {
      const raw = window.sessionStorage.getItem(`${tableStateKey}.sorting`);
      const stored: unknown = raw ? JSON.parse(raw) : [];
      return Array.isArray(stored) ? stored.filter((item): item is SortingState[number] =>
        item !== null && typeof item === "object" && typeof item.id === "string" && typeof item.desc === "boolean"
      ) : [];
    } catch {
      return [];
    }
  });
  const [globalFilter, setGlobalFilter] = useState("");
  const [columnFilters, setColumnFilters] = useState<ColumnFiltersState>([]);
  const [selectionState, setSelectionState] = useState<{ data: TData[]; selection: RowSelectionState }>({ data, selection: {} });
  // Appending an All batch keeps the preceding rows and their selection indices intact.
  const selectionStillApplies = (previous: TData[]) => previous === data || (
    progressive && previous.length < data.length && previous.every((row, index) => row === data[index])
  );
  const rowSelection = selectionStillApplies(selectionState.data) ? selectionState.selection : {};
  const setRowSelection: OnChangeFn<RowSelectionState> = updater => {
    setSelectionState(current => {
      const previous = selectionStillApplies(current.data) ? current.selection : {};
      return { data, selection: typeof updater === "function" ? updater(previous) : updater };
    });
  };
  const [clientPagination, setClientPagination] = useState<PaginationState>({
    pageIndex: 0,
    pageSize: effectivePageSize,
  });
  const controlledSearch = typeof onSearchChange === "function";
  const displayedSearchValue = controlledSearch ? (searchValue ?? "") : (globalFilter ?? "");
  const sorting = sortingState ?? internalSorting;
  const handleSortingChange: OnChangeFn<SortingState> = (updater) => {
    const nextSorting = typeof updater === "function" ? updater(sorting) : updater;
    if (onSortingChange) {
      onSortingChange(nextSorting);
      return;
    }
    setInternalSorting(nextSorting);
  };

  const searchableColumns = useMemo(() => columns.map(column => {
    const meta = column.meta as DataTableColumnMeta<TData> | undefined;
    const value = meta?.searchValue ?? meta?.exportValue;
    return value && !("accessorKey" in column) && !("accessorFn" in column)
      ? { ...column, accessorFn: value, enableSorting: column.enableSorting ?? false }
      : column;
  }), [columns]);
  const cellSearchText = (row: Row<TData>, columnId: string) => {
    const column = searchableColumns.find(item => item.id === columnId || ("accessorKey" in item && item.accessorKey === columnId));
    const meta = column?.meta as DataTableColumnMeta<TData> | undefined;
    const value = meta?.searchValue ?? meta?.exportValue;
    return csvCellText(value ? value(row.original) : row.getValue(columnId)).toLocaleLowerCase();
  };
  const matchesText: FilterFn<TData> = (row, columnId, query) =>
    cellSearchText(row, columnId).includes(String(query ?? "").trim().toLocaleLowerCase());
  const table = useReactTable({
    data,
    columns: searchableColumns,
    defaultColumn: { filterFn: (row, columnId, query) => {
      const column = searchableColumns.find(item => item.id === columnId || ("accessorKey" in item && item.accessorKey === columnId));
      return (column?.meta as DataTableColumnMeta<TData> | undefined)?.filterOptions
        ? cellSearchText(row, columnId) === String(query ?? "").trim().toLocaleLowerCase()
        : matchesText(row, columnId, query, () => {});
    } },
    globalFilterFn: matchesText,
    getColumnCanGlobalFilter: column => !["actions", "select"].includes(column.id),
    manualFiltering: serverPaginated,
    getCoreRowModel: getCoreRowModel(),
    getFilteredRowModel: getFilteredRowModel(),
    ...(!serverPaginated && enablePagination
      ? { getPaginationRowModel: getPaginationRowModel() }
      : {}),
    ...(manualSorting ? {} : { getSortedRowModel: getSortedRowModel() }),
    manualSorting,
    enableMultiSort: true,
    isMultiSortEvent: () => true,
    onSortingChange: handleSortingChange,
    onGlobalFilterChange: setGlobalFilter,
    onColumnFiltersChange: setColumnFilters,
    onRowSelectionChange: setRowSelection,
    onPaginationChange: setClientPagination,
    manualPagination: serverPaginated,
    state: {
      sorting,
      globalFilter: displayedSearchValue,
      columnFilters,
      rowSelection,
      pagination: serverPaginated
        ? { pageIndex: Math.max(0, page - 1), pageSize: effectivePageSize }
        : clientPagination,
    },
  });

  const [exporting, setExporting] = useState(false);
  const exportRequest = useRef<AbortController | null>(null);
  const hasAsyncExport = Boolean(prepareExport);
  useEffect(() => {
    if (!hasAsyncExport) return;
    const cancel = () => exportRequest.current?.abort();
    window.addEventListener(SESSION_CHANGED_EVENT, cancel);
    return () => {
      window.removeEventListener(SESSION_CHANGED_EVENT, cancel);
      cancel();
    };
  }, [hasAsyncExport]);

  const exportToCSV = async () => {
    if (prepareExport || exportColumns?.length) {
      const visibleRows = table.getPrePaginationRowModel().rows.map(row => row.original);
      if (exportRequest.current) return;
      const controller = new AbortController();
      try {
        if (prepareExport) {
          exportRequest.current = controller;
          setExporting(true);
        }
        const { rows, columns } = prepareExport ? await prepareExport(visibleRows, controller.signal)
          : { rows: visibleRows, columns: exportColumns ?? [] };
        if (controller.signal.aborted) return;
        const headers = columns.map(({ header }) => escapeCsvCell(header, true)).join(",");
        const lines = rows.map(row => columns.map(({ value }) => escapeCsvCell(value(row), true)).join(","));
        downloadCsv(`${headers}\n${lines.join("\n")}`, filename);
      } catch (error) {
        if (!controller.signal.aborted) notifyActionError("Unable to export CSV", error, "Export");
      } finally {
        if (prepareExport) {
          exportRequest.current = null;
          setExporting(false);
        }
      }
      return;
    }
    const headers = table
      .getAllLeafColumns()
      .filter((col) => col.id !== "actions" && col.id !== "select")
      .map((col) => {
        return escapeCsvCell(typeof col.columnDef.header === "string" ? col.columnDef.header : col.id, true);
      })
      .join(",");

    const rows = table
      .getPrePaginationRowModel()
      .rows.map((row) => {
        return table
          .getAllLeafColumns()
          .filter((col) => col.id !== "actions" && col.id !== "select")
          .map((col) => {
            const exportValue = (col.columnDef.meta as DataTableColumnMeta<TData> | undefined)?.exportValue;
            const val =
              typeof exportValue === "function" ? exportValue(row.original) : row.getValue(col.id);
            return escapeCsvCell(val, true);
          })
          .join(",");
      })
      .join("\n");

    downloadCsv(`${headers}\n${rows}`, filename);
  };

  const downloadCsv = (csvContent: string, downloadFilename: string) => {
    downloadText(csvContent, downloadFilename, "text/csv;charset=utf-8");
  };

  const visibleColumnCount = table.getVisibleLeafColumns().length;
  const tableDensity = resolveTableDensity(visibleColumnCount, tableContainerWidth);
  const tableMinimumWidth = resolveTableMinimumWidth(visibleColumnCount, tableDensity);
  const allFilteredRows = table.getPrePaginationRowModel().rows;
  const visibleRows = table.getRowModel().rows;
  const returnedCount = totalCount ?? allFilteredRows.length;
  const countLabel = returnedCount === 1
    ? rowLabel.replace(/diagnoses$|classes$|s$/, suffix => suffix === "diagnoses" ? "diagnosis" : suffix === "classes" ? "class" : "")
    : rowLabel;
  const clientPage = clientPagination.pageIndex + 1;
  const clientPageCount = Math.max(
    1,
    Math.ceil(allFilteredRows.length / clientPagination.pageSize),
  );
  const paginated =
    serverPaginated || (enablePagination && allFilteredRows.length > clientPagination.pageSize);
  const rangeStart = returnedCount === 0 ? 0 : (page - 1) * effectivePageSize + 1;
  const rangeEnd = Math.min(returnedCount, (page - 1) * effectivePageSize + visibleRows.length);

  useEffect(() => {
    const container = tableContainerRef.current;
    const viewport = viewportRef.current;
    if (!container || !viewport) return;

    const updateWidth = (width?: number) => {
      const nextWidth = Math.round(width ?? container.getBoundingClientRect().width);
      setTableContainerWidth((current) => (current === nextWidth ? current : nextWidth));
      setScrollable(viewport.scrollWidth > viewport.clientWidth + 1);
    };
    const handleWindowResize = () => updateWidth();
    updateWidth();

    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", handleWindowResize);
      return () => window.removeEventListener("resize", handleWindowResize);
    }

    const observer = new ResizeObserver(() => updateWidth());
    observer.observe(container);
    if (viewport.firstElementChild) observer.observe(viewport.firstElementChild);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    setClientPagination((current) => ({
      pageIndex: 0,
      pageSize: serverPaginated ? current.pageSize : effectivePageSize,
    }));
  }, [data.length, displayedSearchValue, columnFilters, effectivePageSize, serverPaginated, sorting]);

  useEffect(() => {
    if (typeof window === "undefined" || sortingState) return;
    try {
      window.sessionStorage.setItem(`${tableStateKey}.sorting`, JSON.stringify(internalSorting));
    } catch {
      // Sorting remains usable when browser storage is disabled.
    }
  }, [internalSorting, sortingState, tableStateKey]);

  return (
    <div
      ref={tableContainerRef}
      className="flex min-w-0 flex-col"
      data-table-density={tableDensity}
    >
      {/* Table Toolbar */}
      <div className={cn("flex flex-wrap justify-between gap-2 px-1.5 pb-3 pt-1", hideSearch ? "items-center" : "items-end", toolbarHeading && "mb-2 rounded-md border border-border bg-muted/60 px-3 py-2")}>
        <div className={cn("contents sm:flex sm:min-w-0 sm:flex-1 sm:flex-wrap sm:gap-2", hideSearch ? "sm:items-center" : "sm:items-end")}>
          {toolbarHeading}
          {!hideSearch && (
              <SearchInput
                className="max-sm:max-w-none sm:flex-[1_1_16rem]"
                label={searchLabel ?? searchPlaceholder.replace(/(\.\.\.|…)$/, "")}
                placeholder={searchPlaceholder}
                value={displayedSearchValue}
                onChange={(event) => {
                  const value = event.target.value;
                  if (controlledSearch) {
                    onSearchChange?.(value);
                    return;
                  }
                  setGlobalFilter(value);
                }}
              />
          )}
          {!loading && (
            <span className="inline-flex responsive-control-height items-center">
              <TableBadge className="border-border bg-muted/70 font-semibold text-foreground shadow-none">
                {progressive
                  ? `${visibleRows.length.toLocaleString()} of ${returnedCount.toLocaleString()} ${countLabel} loaded`
                  : `${findingPageSizes ? returnedCount.toLocaleString() : shortCount(returnedCount)} ${countLabel}`}
              </TableBadge>
            </span>
          )}
          {findingPageSizes && <PageSizeSelect value={chosenSize} allowAll showPageSuffix sizes={serverPaginated ? FINDING_PAGE_SIZE_OPTIONS : undefined}
            onValueChange={size => {
              if (onPerPageChange) onPerPageChange(size);
              else setLocalFindingSize(size);
            }} />}
          {!loading && renderToolbar && renderToolbar(table)}
          {showColumnFilters && columnFilters.length > 0 && <Button variant="outline" size="sm" onClick={() => setColumnFilters([])}>Clear column filters</Button>}
        </div>
        {!loading && !hideExport && (
          <div className="ml-auto flex responsive-control-height min-w-0 max-w-full flex-wrap items-center">
            {renderExportButton ? (
              renderExportButton(table)
            ) : (
              <Button
                type="button" size="sm" variant="outline"
                onClick={exportToCSV} disabled={exporting || !allFilteredRows.length}
              >
                <icon.arrowDownToLine className="h-4 w-4" />
                Export to CSV
              </Button>
            )}
          </div>
        )}
      </div>

      {/* Table Area */}
      <div className="data-table-frame table-frame [contain:paint]">
        {scrollable && <p className="border-b border-border px-3 py-1 type-meta text-muted-foreground">Scroll horizontally for more columns.</p>}
        <div ref={viewportRef} className="data-table-viewport max-w-full overflow-x-auto overscroll-x-contain focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring"
          tabIndex={scrollable ? 0 : undefined} role={scrollable ? "region" : undefined}
          aria-label={scrollable ? `Scrollable table of ${rowLabel}` : undefined}>
          <Table
            className="data-table-grid table-auto type-numeric"
            density={tableDensity}
            data-column-count={visibleColumnCount}
            style={{ minWidth: `var(--table-min-width, ${tableMinimumWidth})` }}
          >
            <TableHeader className="text-foreground align-middle text-center">
              {table.getHeaderGroups().map((headerGroup) => (
                <TableRow key={headerGroup.id}>
                  {headerGroup.headers.map((header) => {
                    const align = columnAlign(header.column.id);
                    const meta = header.column.columnDef.meta as DataTableColumnMeta<TData> | undefined;
                    const sortedIcon =
                      {
                        asc: <icon.arrowUp className="size-3 shrink-0" />,
                        desc: <icon.arrowDown className="size-3 shrink-0" />,
                      }[header.column.getIsSorted() as string] ??
                      (header.column.getCanSort() ? (
                        <icon.arrowUpDown className="size-3 shrink-0 opacity-70" />
                      ) : null);
                    const sortIndex = sorting.findIndex((item) => item.id === header.column.id);
                    const HeaderControl = header.column.getCanSort() ? "button" : "div";
                    return (
                      <TableHead
                        key={header.id}
                        data-column-id={header.column.id}
                        aria-sort={header.column.getIsSorted() === "asc" ? "ascending" : header.column.getIsSorted() === "desc" ? "descending" : header.column.getCanSort() ? "none" : undefined}
                        className={cn(
                          "whitespace-normal py-1 align-middle leading-tight",
                          align === "center" ? "text-center" : "text-left",
                          defaultColumnClass(header.column.id),
                          meta?.headerClassName,
                        )}
                      >
                        {header.isPlaceholder ? null : (
                          <HeaderControl
                            type={header.column.getCanSort() ? "button" : undefined}
                            className={cn(
                              "flex min-h-9 items-center gap-1 text-left",
                              align === "center" ? "justify-center" : "justify-start",
                              header.column.getCanSort()
                                ? "cursor-pointer select-none hover:text-foreground transition-colors"
                                : "",
                            )}
                            title={
                              header.column.getCanSort()
                                ? "Click to add or cycle this column in the multi-column sort order."
                                : undefined
                            }
                            onClick={header.column.getToggleSortingHandler()}
                          >
                            <span
                              className={cn(
                                "leading-tight whitespace-nowrap",
                              )}
                            >
                              {flexRender(header.column.columnDef.header, header.getContext())}
                            </span>
                            {sortedIcon}
                            {sortIndex >= 0 && sorting.length > 1 && (
                              <span className="ml-0.5 rounded-full bg-primary/15 px-1 type-label font-semibold leading-4 text-primary">
                                {sortIndex + 1}
                              </span>
                            )}
                          </HeaderControl>
                        )}
                      </TableHead>
                    );
                  })}
                </TableRow>
              ))}
              {showColumnFilters && !serverPaginated && <TableRow>
                {table.getVisibleLeafColumns().map(column => {
                  const meta = column.columnDef.meta as DataTableColumnMeta<TData> | undefined;
                  const label = typeof column.columnDef.header === "string" ? column.columnDef.header : column.id;
                  return <TableHead key={column.id}>
                    {column.getCanFilter() && !["actions", "select"].includes(column.id) && (meta?.filterOptions
                      ? <select aria-label={`Filter ${label}`} className="paper-inset w-full rounded-md p-2 type-body-sm" value={String(column.getFilterValue() ?? "")} onChange={event => column.setFilterValue(event.target.value)}>
                        <option value="">All</option>{meta.filterOptions.map(value => <option key={value} value={value}>{value}</option>)}
                      </select>
                      : <SearchInput aria-label={`Filter ${label}`} placeholder={`Filter ${label}`} value={String(column.getFilterValue() ?? "")} onChange={event => column.setFilterValue(event.target.value)} />)}
                  </TableHead>;
                })}
              </TableRow>}
            </TableHeader>
            <TableBody>
              {loading ? (
                <TableRow><TableCell colSpan={columns.length} className="h-36 text-center">
                  <output>Loading {rowLabel}…</output>
                </TableCell></TableRow>
              ) : visibleRows.length ? (
                visibleRows.map((row) => (
                  <TableRow
                    key={row.id}
                    data-state={row.getIsSelected() ? "selected" : undefined}
                    className={getRowClassName?.(row.original)}
                  >
                    {row.getVisibleCells().map((cell) => {
                      const meta = cell.column.columnDef.meta as DataTableColumnMeta<TData> | undefined;
                      return (
                        <TableCell
                          key={cell.id}
                          data-column-id={cell.column.id}
                          data-label={typeof cell.column.columnDef.header === "string" ? cell.column.columnDef.header : undefined}
                          className={tableCellClass(cell.column.id, meta?.cellClassName)}
                        >
                          {flexRender(cell.column.columnDef.cell, cell.getContext())}
                        </TableCell>
                      );
                    })}
                  </TableRow>
                ))
              ) : (
                <TableRow>
                  <TableCell
                    colSpan={columns.length}
                    className="h-36 text-center text-muted-foreground font-medium"
                  >
                    <div className="sticky left-0 flex max-w-[calc(100cqw-2rem)] flex-col items-center gap-2 px-4 py-6">
                      <span className="rounded-xl border border-border bg-muted/50 p-2.5"><icon.searchX className="size-5" aria-hidden="true" /></span>
                      <p className="type-body text-foreground">{emptyMessage}</p>
                      {displayedSearchValue.trim() && <p className="type-body-sm">Try another search or clear the search field.</p>}
                      {columnFilters.length > 0 && <p className="type-body-sm">Change or clear the column filters.</p>}
                    </div>
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
        {!loading && (visibleRows.length > 0 || hasPrevious || hasNext || progressive?.hasMore) && <div className="data-table-footer flex min-h-11 flex-wrap items-center justify-end gap-2 border-t border-border/60 bg-card px-2 py-2 text-xs font-medium text-muted-foreground">
          <span>
            {progressive
              ? `${visibleRows.length.toLocaleString()} of ${returnedCount.toLocaleString()} ${countLabel} loaded`
              : !visibleRows.length ? "No rows on this page."
              : serverPaginated
              ? `Showing ${rangeStart}-${rangeEnd} of ${shortCount(returnedCount)} ${countLabel}`
              : paginated
                ? `Showing ${clientPagination.pageIndex * clientPagination.pageSize + 1}-${Math.min((clientPagination.pageIndex + 1) * clientPagination.pageSize, allFilteredRows.length)} of ${allFilteredRows.length} ${countLabel}`
                : `Showing ${visibleRows.length} of ${allFilteredRows.length} ${countLabel}`}
          </span>
          {progressive?.hasMore && <div ref={moreRef} className="flex items-center gap-1">
            {progressive.failed && <span role="alert">Could not load more findings. {progressive.errorMessage}</span>}
            <Button type="button" size="sm" variant="outline" disabled={progressive.busy} onClick={progressive.load}>
              {progressive.failed ? "Retry" : progressive.busy ? "Loading…" : "Load more"}
            </Button>
          </div>}
          {serverPaginated && onPerPageChange && !findingPageSizes && (
            <PageSizeSelect
              value={chosenSize}
              onValueChange={(nextPageSize) => {
                persistPageSize(nextPageSize);
                onPerPageChange(nextPageSize);
              }}
              showPageSuffix
            />
          )}
          {serverPaginated && !progressive && (
            <div className="flex items-center gap-1">
              <Button
                type="button" size="sm" variant="outline"
                disabled={!hasPrevious}
                onClick={() => onPageChange?.(Math.max(1, page - 1))}
              >
                Previous
              </Button>
              <span className="px-1 font-semibold text-foreground">Page {page}</span>
              <Button
                type="button" size="sm" variant="outline"
                disabled={!hasNext}
                onClick={() => onPageChange?.(page + 1)}
              >
                Next
              </Button>
            </div>
          )}
          {!serverPaginated && paginated && (
            <>
              {!findingPageSizes && <PageSizeSelect
                value={clientPagination.pageSize}
                onValueChange={(nextPageSize) => {
                  persistPageSize(nextPageSize);
                  setClientPagination({ pageIndex: 0, pageSize: nextPageSize });
                }}
                showPageSuffix
              />}
              <Button
                type="button" size="sm" variant="outline"
                disabled={clientPage <= 1}
                onClick={() =>
                  setClientPagination((current) => ({
                    ...current,
                    pageIndex: Math.max(0, current.pageIndex - 1),
                  }))
                }
              >
                Previous
              </Button>
              <span className="px-1 font-semibold text-foreground">Page {clientPage}</span>
              <Button
                type="button" size="sm" variant="outline"
                disabled={clientPage >= clientPageCount}
                onClick={() =>
                  setClientPagination((current) => ({
                    ...current,
                    pageIndex: Math.min(clientPageCount - 1, current.pageIndex + 1),
                  }))
                }
              >
                Next
              </Button>
            </>
          )}
        </div>}
      </div>
    </div>
  );
}
