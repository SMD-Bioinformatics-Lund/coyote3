// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import type { ColumnDef } from "@tanstack/react-table"
import { fireEvent, render, screen, within } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { describe, expect, it, vi } from "vitest"

import { DataTable } from "./DataTable"
import { resolveTableDensity, resolveTableMinimumWidth } from "./table-density"
import { csvCellText } from "@/lib/csv-export"

type Row = { gene: string; tier: number; note: string }

const columns: ColumnDef<Row>[] = [
  { accessorKey: "gene", header: "Gene" },
  { accessorKey: "tier", header: "Tier" },
  { accessorKey: "note", header: "Note", enableSorting: false },
]

const data: Row[] = [
  { gene: "TP53", tier: 2, note: "second" },
  { gene: "ABL1", tier: 1, note: "first" },
]

describe("DataTable", () => {
  it("keeps the active search focused and distinguishes pending results from no matches", async () => {
    const progressive = { hasMore: true, busy: false, failed: false, load: vi.fn() }
    const props = { columns, data, rowLabel: "findings", totalCount: 1234, progressive,
      perPage: 0, findingPageSizes: true, onPageChange: vi.fn(), onPerPageChange: vi.fn() }
    const view = render(<DataTable {...props} />)
    const search = screen.getByRole("textbox")
    const user = userEvent.setup()
    await user.click(search)
    await user.hover(screen.getByText("TP53"))
    expect(progressive.load).not.toHaveBeenCalled()
    expect(screen.getAllByText("2 of 1,234 findings loaded")[0]).toBeVisible()
    expect(screen.getByRole("combobox", { name: "Rows per page" })).toHaveValue("0")
    view.rerender(<DataTable {...props} loading data={[]} />)
    expect(search).toHaveFocus()
    expect(screen.getByRole("status")).toHaveTextContent("Loading findings")
    expect(screen.queryByText("No results found.")).toBeNull()
    view.rerender(<DataTable {...props} data={[]} totalCount={0} progressive={{ ...progressive, hasMore: false }} />)
    expect(search).toHaveFocus()
    expect(screen.getByText("No results found.")).toBeVisible()
  })
  it("does not export a rendered header's JavaScript source", async () => {
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
    render(<DataTable data={data} columns={[{ accessorKey: "gene", header: () => <span>Gene</span> }]} />)
    fireEvent.click(screen.getByRole("button", { name: "Export to CSV" }))
    const blob = vi.mocked(URL.createObjectURL).mock.calls.at(-1)?.[0] as Blob
    expect((await blob.text()).split("\n")[0]).toBe('"gene"')
    vi.mocked(URL.createObjectURL).mockClear()
    vi.mocked(HTMLAnchorElement.prototype.click).mockRestore()
  })
  it("honors an explicit client page size", () => {
    render(<DataTable data={Array.from({ length: 30 }, (_, index) => ({ gene: `GENE${index}`, tier: 1, note: "" }))}
      columns={columns} perPage={25} />)
    expect(screen.queryByText("GENE25")).not.toBeInTheDocument()
  })

  it("does not transfer selection to another record occupying the same row index", () => {
    const toolbar = (table: import("@tanstack/react-table").Table<Row>) => <>
      <button onClick={() => table.getRowModel().rows[0].toggleSelected()}>Select first</button>
      <output aria-label="Selected genes">{table.getSelectedRowModel().rows.map(row => row.original.gene).join(",")}</output>
    </>
    const view = render(<DataTable data={data} columns={columns} renderToolbar={toolbar} />)
    fireEvent.click(screen.getByRole("button", { name: "Select first" }))
    expect(screen.getByLabelText("Selected genes")).toHaveTextContent("TP53")
    view.rerender(<DataTable data={[data[1], data[0]]} columns={columns} renderToolbar={toolbar} />)
    expect(screen.getByLabelText("Selected genes")).not.toHaveTextContent("ABL1")
  })
  it("ignores malformed persisted sorting instead of crashing the table", () => {
    window.sessionStorage.setItem("coyote4.table.broken.sorting", '{"id":"gene"}')
    render(<DataTable data={data} columns={columns} stateKey="broken" />)
    expect(screen.getByText("TP53")).toBeVisible()
  })
  it("searches nullable, numeric, list and display-only columns without searching excluded fields", () => {
    const rows = [{ name: "First", note: null, count: 0, tags: [] }, { name: "Second", note: "unique note", count: 23, tags: ["Fusion"] }]
    render(<DataTable data={rows} columns={[
      { accessorKey: "name", header: "Name" }, { accessorKey: "note", header: "Note" },
      { accessorKey: "count", header: "Count" }, { accessorKey: "tags", header: "Tags" },
      { id: "label", header: "Label", meta: { searchValue: (row: typeof rows[number]) => row.name === "Second" ? "Published" : "Draft" }, cell: () => null },
      { id: "private", accessorFn: () => "hidden-secret", enableGlobalFilter: false, cell: () => null },
      { id: "actions", accessorFn: () => "action-only", cell: () => null },
    ]} />)
    const input = screen.getByPlaceholderText("Search all columns...")
    for (const value of [" UNIQUE NOTE ", "23", "fusion", "published"]) {
      fireEvent.change(input, { target: { value } })
      expect(screen.getByText("Second")).toBeVisible()
      expect(screen.queryByText("First")).not.toBeInTheDocument()
    }
    for (const value of ["hidden-secret", "action-only"]) {
      fireEvent.change(input, { target: { value } })
      expect(screen.getByText("No results found.")).toBeVisible()
    }
  })

  it("combines column filters with global search and matches status options exactly", () => {
    const rows = [{ name: "First", active: true }, { name: "Second", active: false }]
    render(<DataTable data={rows} showColumnFilters columns={[
      { accessorKey: "name", header: "Name" },
      { accessorKey: "active", header: "Status", meta: { searchValue: (row: typeof rows[number]) => row.active ? "Active" : "Inactive", filterOptions: ["Active", "Inactive"] } },
    ]} />)
    fireEvent.change(screen.getByLabelText("Filter Status"), { target: { value: "Active" } })
    expect(screen.getByText("First")).toBeVisible()
    expect(screen.queryByText("Second")).not.toBeInTheDocument()
    fireEvent.change(screen.getByPlaceholderText("Search all columns..."), { target: { value: "Second" } })
    expect(screen.getByText("No results found.")).toBeVisible()
    fireEvent.click(screen.getByRole("button", { name: "Clear column filters" }))
    expect(screen.getByText("Second")).toBeVisible()
    expect(screen.queryByText("First")).not.toBeInTheDocument()
  })

  it("selects table density from both available width and column count", () => {
    expect(resolveTableDensity(17, 1700)).toBe("compact")
    expect(resolveTableDensity(17, 2200)).toBe("standard")
    expect(resolveTableDensity(17, 2700)).toBe("relaxed")
    expect(resolveTableDensity(14, 0)).toBe("compact")
    expect(resolveTableDensity(9, 0)).toBe("standard")
    expect(resolveTableDensity(5, 0)).toBe("relaxed")

    const minimum = (count: number) => parseFloat(resolveTableMinimumWidth(count, "compact"))
    expect(minimum(17)).toBeGreaterThan(minimum(14))
    expect(minimum(17) / 17).toBeGreaterThanOrEqual(minimum(14) / 14)
    expect(minimum(3)).toBe(minimum(2))
  })

  it("deduplicates list-valued CSV cells while preserving their order", () => {
    expect(csvCellText(["fusioncatcher", "FusionCatcher", "starfusion"])).toBe(
      "fusioncatcher | starfusion",
    )
    expect(csvCellText(["PASS", "WARN", "PASS"])).toBe("PASS | WARN")
  })

  it("filters rows, persists search, and reports empty results", async () => {
    const user = userEvent.setup()
    const { rerender } = render(<DataTable columns={columns} data={data} filename="variants.csv" />)
    const search = screen.getByPlaceholderText("Search all columns...")
    await user.type(search, "TP53")
    expect(screen.getByText("TP53")).toBeVisible()
    expect(screen.queryByText("ABL1")).not.toBeInTheDocument()
    expect(sessionStorage.getItem("coyote4.table.variants.csv.search")).toBeNull()

    rerender(<DataTable columns={columns} data={data} filename="variants.csv" />)
    expect(search).toHaveValue("TP53")
    await user.clear(search)
    await user.type(search, "missing")
    expect(screen.getByText("No results found.")).toBeVisible()
    expect(screen.getByText("Try another search or clear the search field.")).toBeVisible()
    expect(screen.queryByText(/^Showing/)).not.toBeInTheDocument()
    expect(screen.getByRole("button", { name: "Export to CSV" })).toBeDisabled()
  })

  it("supports additive multi-column sorting and stores its state", async () => {
    const user = userEvent.setup()
    render(<DataTable columns={columns} data={data} stateKey="variant-list" />)
    await user.click(screen.getByText("Gene"))
    await user.click(screen.getByText("Tier"))
    expect(JSON.parse(sessionStorage.getItem("coyote4.table.variant-list.sorting") || "[]")).toEqual([
      { id: "gene", desc: false },
      { id: "tier", desc: true },
    ])
    expect(screen.getAllByText(/[12]/).length).toBeGreaterThan(1)
  })

  it("sorts with Enter and Space and exposes the sort direction to assistive technology", async () => {
    const user = userEvent.setup()
    render(<DataTable columns={columns} data={data} />)
    const header = screen.getByRole("columnheader", { name: /Gene/ })
    const control = within(header).getByRole("button")
    control.focus()
    await user.keyboard("{Enter}")
    expect(header).toHaveAttribute("aria-sort", "ascending")
    expect(screen.getAllByRole("row")[1]).toHaveTextContent("ABL1")
    await user.keyboard(" ")
    expect(header).toHaveAttribute("aria-sort", "descending")
    expect(screen.getAllByRole("row")[1]).toHaveTextContent("TP53")
    expect(within(screen.getByRole("columnheader", { name: "Note" })).queryByRole("button"))
      .not.toBeInTheDocument()
  })

  it("uses controlled search and server pagination callbacks", async () => {
    const user = userEvent.setup()
    const onSearchChange = vi.fn()
    const onPageChange = vi.fn()
    const onPerPageChange = vi.fn()
    render(
      <DataTable
        columns={columns}
        data={data}
        totalCount={12}
        page={2}
        perPage={2}
        hasNext
        hasPrevious
        onPageChange={onPageChange}
        onPerPageChange={onPerPageChange}
        searchValue="TP"
        onSearchChange={onSearchChange}
        hideExport
      />,
    )

    await user.type(screen.getByPlaceholderText("Search all columns..."), "5")
    expect(onSearchChange).toHaveBeenCalledWith("TP5")
    await user.click(screen.getByRole("button", { name: "Previous" }))
    await user.click(screen.getByRole("button", { name: "Next" }))
    expect(onPageChange).toHaveBeenNthCalledWith(1, 1)
    expect(onPageChange).toHaveBeenNthCalledWith(2, 3)
    await user.selectOptions(screen.getByRole("combobox"), "100")
    expect(onPerPageChange).toHaveBeenCalledWith(100)
    expect(screen.getByText("Showing 3-4 of 12 rows")).toBeVisible()
  })

  it("paginates local result sets without dropping rows from the result count", async () => {
    const user = userEvent.setup()
    const rows = Array.from({ length: 205 }, (_, index) => ({
      gene: `GENE${index + 1}`,
      tier: (index % 4) + 1,
      note: `row ${index + 1}`,
    }))
    render(<DataTable columns={columns} data={rows} hideExport />)

    expect(screen.getByText("GENE1")).toBeVisible()
    expect(screen.queryByText("GENE201")).not.toBeInTheDocument()
    expect(screen.getByText("Showing 1-200 of 205 rows")).toBeVisible()

    await user.click(screen.getByRole("button", { name: "Next" }))
    expect(screen.getByText("GENE201")).toBeVisible()
    expect(screen.queryByText("GENE1")).not.toBeInTheDocument()
    expect(screen.getByText("Showing 201-205 of 205 rows")).toBeVisible()
  })

  it("exports visible values and excludes action columns", () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
    const exportColumns: ColumnDef<Row>[] = [
      ...columns,
      { id: "actions", header: "Actions", cell: () => "Open" },
    ]
    render(<DataTable columns={exportColumns} data={data} filename="findings.csv" />)
    fireEvent.click(screen.getByRole("button", { name: "Export to CSV" }))
    expect(URL.createObjectURL).toHaveBeenCalledOnce()
    expect(click).toHaveBeenCalledOnce()
  })

  it("uses explicit export columns and keeps missing values empty", async () => {
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {})
    render(
      <DataTable
        columns={columns}
        data={data}
        filename="samples.csv"
        exportColumns={[
          { header: "Gene", value: (row) => row.gene },
          { header: "Biomarker HRD.sum", value: () => "" },
        ]}
      />,
    )

    fireEvent.click(screen.getByRole("button", { name: "Export to CSV" }))

    const blob = vi.mocked(URL.createObjectURL).mock.calls.at(-1)?.[0] as Blob
    expect(await blob.text()).toBe('"Gene","Biomarker HRD.sum"\n"TP53",""\n"ABL1",""')
    expect(click).toHaveBeenCalledOnce()
  })

  it("applies row classes and optional toolbar content", () => {
    render(
      <DataTable
        columns={columns}
        data={data}
        hideSearch
        hideExport
        getRowClassName={(row) => row.gene === "TP53" ? "flagged" : ""}
        renderToolbar={() => <button>Bulk action</button>}
      />,
    )
    expect(screen.getByRole("button", { name: "Bulk action" })).toBeVisible()
    expect(within(screen.getByText("TP53").closest("tr") as HTMLElement).getByText("second")).toBeVisible()
    expect(screen.getByText("TP53").closest("tr")).toHaveClass("flagged")
  })

  it("keeps table and pagination in the same container and exposes column semantics", () => {
    const { container } = render(<DataTable columns={columns} data={data} hideExport />)
    const frame = container.querySelector(".data-table-frame")
    const viewport = container.querySelector(".data-table-viewport")
    const footer = container.querySelector(".data-table-footer")
    const table = container.querySelector(".data-table-grid")

    expect(frame).toContainElement(viewport as HTMLElement)
    expect(frame).toContainElement(footer as HTMLElement)
    expect(viewport).toContainElement(table as HTMLElement)
    expect(screen.getByRole("columnheader", { name: "Gene" })).toHaveAttribute("scope", "col")
    expect(within(table as HTMLElement).getByRole("cell", { name: "TP53" })).toBeVisible()
  })
})
