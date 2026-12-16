// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { fireEvent, render, screen } from "@testing-library/react"
import { describe, expect, it, vi } from "vitest"
import { useState } from "react"
import userEvent from "@testing-library/user-event"
import { AdminManagedForm } from "./AdminManagedForm"
import { FormControl } from "./FormControl"
import { parseCellValue, submitPayload } from "./resource-list"
import type { AdminResourceSpec, FormField, FormSpec } from "./resource-specs"

describe("Resource Form UI", () => {
  it.each([
    ["int", "1e3", 1000],
    ["int", "1.5", "1.5"],
    ["int", "12oops", "12oops"],
    ["float", "0.5oops", "0.5oops"],
    ["float", "Infinity", "Infinity"],
    ["float", "0.005", 0.005],
  ] as const)("submits %s input %s without silently changing its meaning", (data_type, input, expected) => {
    const form = { fields: { threshold: { data_type } } } as FormSpec
    expect(submitPayload(form, { threshold: input }, "edit")).toEqual({ threshold: expected })
  })

  it("shows tiers only for selected report sections and retains hidden tier settings", () => {
    const changed = vi.fn()
    const field: FormField = { display_type: "reporting-structured", groups: [{
      title: "Report sections", fields: [{ key: "report_sections", label: "Sections", type: "checkbox-group", options: ["SNV", "CNV", "TRANSLOCATION", "FUSION"] }],
    }, { title: "Reportable tiers", fields: ["SNV", "CNV", "TRANSLOCATION", "FUSION"].map(type => ({
      key: `reportable_tiers.${type}`, label: `${type} tiers`, type: "checkbox-group", options: ["1", "2"],
    })) }] }
    const value = { report_sections: ["SNV"], reportable_tiers: { SNV: [1], CNV: [2], TRANSLOCATION: [1], FUSION: [2] } }
    const { rerender } = render(<FormControl name="reporting" field={field} value={value} mode="edit" onChange={changed} />)
    expect(screen.getByText("SNV tiers")).toBeVisible()
    expect(screen.queryByText("CNV tiers")).not.toBeInTheDocument()
    expect(screen.queryByText("TRANSLOCATION tiers")).not.toBeInTheDocument()
    expect(screen.queryByText("FUSION tiers")).not.toBeInTheDocument()
    rerender(<FormControl name="reporting" field={field} value={{ ...value, report_sections: ["CNV", "FUSION"] }} mode="view" onChange={changed} />)
    expect(screen.getByText("CNV tiers")).toBeVisible()
    expect(screen.getByText("FUSION tiers")).toBeVisible()
    expect(screen.queryByText("SNV tiers")).not.toBeInTheDocument()
    expect(changed).not.toHaveBeenCalled()
  })

  it("displays retained report sections in view mode even when current options exclude them", () => {
    const changed = vi.fn()
    render(<FormControl name="report_sections" field={{ label: "Report sections", display_type: "checkbox-group",
      options: ["SNV", "CNV"], options_from_field: "analysis_types", show_unavailable_options: true,
    }} value={["CNV", "FUSION"]} formValues={{ analysis_types: ["SNV"] }} mode="view" onChange={changed} />)
    expect(screen.getByRole("checkbox", { name: "CNV" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "FUSION" })).toBeChecked()
    expect(screen.getByRole("checkbox", { name: "FUSION" })).toBeDisabled()
    expect(changed).not.toHaveBeenCalled()
  })

  it("preserves decimal zeros while editing structured filters and submits numbers", async () => {
    const changed = vi.fn()
    function FilterForm() {
      const [value, setValue] = useState({ threshold: 0.05 })
      return <><FormControl name="filters" field={{ display_type: "filters-structured", groups: [{
        title: "Thresholds", fields: [{ key: "threshold", label: "Max Control AF", type: "float" }],
      }] }} value={value} mode="edit" onChange={next => { setValue(next); changed(next) }} />
        <button onClick={() => setValue({ threshold: 0.2 })}>Reset threshold</button></>
    }
    const user = userEvent.setup()
    render(<FilterForm />)
    const input = screen.getByRole("spinbutton", { name: /Max Control AF$/ }) as HTMLInputElement
    await user.clear(input)
    fireEvent.change(input, { target: { value: "0.0" } })
    expect(input.value).toBe("0.0")
    fireEvent.change(input, { target: { value: "0.005" } })
    expect(input.value).toBe("0.005")
    expect(changed).toHaveBeenLastCalledWith({ threshold: 0.005 })
    await user.tab()
    expect(input.value).toBe("0.005")
    await user.click(screen.getByRole("button", { name: "Reset threshold" }))
    expect(input.value).toBe("0.2")
    await user.clear(input)
    expect(input.value).toBe("")
    expect(changed).toHaveBeenLastCalledWith({ threshold: "" })
  })

  it.each([
    { text: "[101, 202]", value: [101, 202] },
    { text: "[]", value: [] },
    { text: '{"positions":[101,202]}', value: { positions: [101, 202] } },
    { text: "[101,", value: "[101," },
    { text: "{unfinished", value: "{unfinished" },
    { text: "Reference text", value: "Reference text" },
    { text: "true", value: true },
    { text: "0.05", value: 0.05 },
  ])("preserves JSON cell types and unfinished text: $text", ({ text, value }) => {
    expect(parseCellValue(text)).toEqual(value)
  })

  it("submits pasted verification positions as integer lists while retaining other samples", () => {
    const field: FormField = { label: "Verification Samples", data_type: "json", display_type: "jsoneditor" }
    const form: FormSpec = { fields: { verification_samples: field } }
    let submitted: unknown
    function VerificationForm() {
      const [values, setValues] = useState<Record<string, unknown>>({
        verification_samples: { SYNTHETIC_A: [101, 202], SYNTHETIC_B: [303] },
      })
      return <><FormControl name="verification_samples" field={field}
        value={values.verification_samples} mode="edit"
        onChange={next => setValues({ verification_samples: next })} />
        <button onClick={() => { submitted = submitPayload(form, values, "edit") }}>Save sample lists</button></>
    }
    render(<VerificationForm />)
    fireEvent.change(screen.getAllByRole("textbox", { name: "Value" })[0], { target: { value: "[404, 505]" } })
    fireEvent.click(screen.getByRole("button", { name: "Save sample lists" }))
    expect(submitted).toEqual({ verification_samples: { SYNTHETIC_A: [404, 505], SYNTHETIC_B: [303] } })
  })

  it.each([
    { type: "int", value: 5, step: undefined, next: 6 },
    { type: "int", value: 100, step: undefined, next: 101 },
    { type: "float", value: 0.02, step: undefined, next: 0.021 },
    { type: "float", value: 0.05, step: undefined, next: 0.051 },
    { type: "float", value: 0.01, step: undefined, next: 0.011 },
    { type: "float", value: 0.02, step: 0.001, next: 0.021 },
    { type: "float", value: -0.4, step: 0.01, next: -0.39 },
  ])("uses the configured increment for $type filters starting at $value", ({ type, value, step, next }) => {
    render(<FormControl name="filters" field={{ display_type: "filters-structured", groups: [{
      title: "Thresholds", fields: [{ key: "somatic.snv.threshold", label: "Threshold", type, step }],
    }] }} value={{ somatic: { snv: { threshold: value } } }} mode="edit" onChange={vi.fn()} />)
    const input = screen.getByRole("spinbutton", { name: /Threshold$/ }) as HTMLInputElement
    expect(input).toHaveAttribute("step", String(step ?? (type === "float" ? 0.001 : 1)))
    input.stepUp()
    expect(input.valueAsNumber).toBe(next)
  })

  it.each(["textarea", "jsoneditor-or-upload"])("preserves typed commas and newlines in %s list fields", async (display_type) => {
    const changed = vi.fn()
    function ListForm() {
      const [values, setValues] = useState<string[]>(["FL"])
      return <><FormControl name="aliases" field={{ label: "Alternative names", data_type: "list", display_type }}
        value={values} mode="edit" onChange={(next) => { setValues(next); changed(next) }} />
        <button onClick={() => setValues(["Reset name"])}>Reset</button></>
    }
    const user = userEvent.setup()
    render(<ListForm />)
    const input = screen.getByRole("textbox", { name: "Alternative names" })
    await user.type(input, ", ")
    expect(input).toHaveValue("FL, ")
    await user.type(input, "Follicular lymphoma{Enter}")
    expect(input).toHaveValue("FL, Follicular lymphoma\n")
    await user.type(input, "Follicular lymphoma panel")
    expect(changed).toHaveBeenLastCalledWith(["FL", "Follicular lymphoma", "Follicular lymphoma panel"])
    await user.click(screen.getByRole("button", { name: "Reset" }))
    expect(input).toHaveValue("Reset name")
    await user.clear(input)
    expect(changed).toHaveBeenLastCalledWith([])
  })

  it("validates new identifiers without restricting existing reference choices", () => {
    const props = { name: "asp_id", field: { label: "Assay ID" }, value: "old--assay", mode: "create" as const, onChange: vi.fn() }
    const { rerender } = render(<FormControl {...props} />)
    expect(screen.getByRole("textbox")).toHaveAttribute("aria-invalid", "true")
    rerender(<FormControl {...props} value="new_assay" />)
    expect(screen.getByRole("textbox")).not.toHaveAttribute("aria-invalid")
    rerender(<FormControl {...props} mode="edit" />)
    expect(screen.getByRole("textbox")).not.toHaveAttribute("pattern")
    rerender(<FormControl {...props} value="old-assay" field={{ label: "Assay", display_type: "select", options: ["old-assay"] }} />)
    expect(screen.getByRole("combobox", { name: "Assay" })).toHaveValue("old-assay")
    expect(screen.queryByText(/Use lowercase letters/)).not.toBeInTheDocument()
  })

  it("derives a read-only ASPC ID live instead of retaining a copied ID", () => {
    const field: FormField = {
      label: "ASPC ID", readonly: true,
      derive_from: ["asp_id", "diagnosis_id", "environment"],
    }
    const props = { name: "aspc_id", field, value: "copied_old_id", mode: "create" as const, onChange: vi.fn() }
    const { rerender } = render(<FormControl {...props} formValues={{ asp_id: "ASSAY", environment: "production" }} />)
    expect(screen.getByRole("textbox")).toHaveValue("assay::base::production")
    expect(screen.getByRole("textbox")).toBeDisabled()
    rerender(<FormControl {...props} formValues={{ asp_id: "other", diagnosis_id: "panel", environment: "development" }} />)
    expect(screen.getByRole("textbox")).toHaveValue("other::panel::development")
    rerender(<FormControl {...props} formValues={{ asp_id: "", environment: "development" }} />)
    expect(screen.getByRole("textbox")).toHaveValue("")
  })

  const dummySpec: AdminResourceSpec = {
    key: "test_resource",
    title: "Test Resource",
    description: "A test resource",
    endpoint: "/test-resources",
    listKey: "items",
    idKeys: ["id"],
    permissions: {
      list: "test:list",
      view: "test:view",
      create: "test:create",
      edit: "test:edit",
      delete: "test:delete",
    },
  }

  const dummyForm: FormSpec = {
    fields: {
      name: {
        data_type: "string",
        display_type: "input",
        required: true,
      },
      status: {
        data_type: "string",
        display_type: "select",
        options: ["active", "inactive"],
      }
    },
    sections: {
      General: ["name", "status"]
    }
  }

  describe("AdminManagedForm", () => {
    it("renders create mode with Save button", () => {
      render(
        <AdminManagedForm
          mode="create"
          spec={dummySpec}
          form={dummyForm}
          values={{}}
          setValues={vi.fn()}
          onSave={vi.fn()}
          onCancel={vi.fn()}
          isSaving={false}
          error=""
        />
      )
      expect(screen.getByText("Create Test Resource")).toBeInTheDocument()
      expect(screen.getByRole("button", { name: /save/i })).toBeInTheDocument()
    })

    it("renders edit mode with Save button", () => {
      render(
        <AdminManagedForm
          mode="edit"
          spec={dummySpec}
          form={dummyForm}
          values={{}}
          setValues={vi.fn()}
          onSave={vi.fn()}
          onCancel={vi.fn()}
          isSaving={false}
          error=""
        />
      )
      expect(screen.getByText("Edit Test Resource")).toBeInTheDocument()
      expect(screen.getByRole("button", { name: /save/i })).toBeInTheDocument()
    })

    it("renders view mode without Save button", () => {
      render(
        <AdminManagedForm
          mode="view"
          spec={dummySpec}
          form={dummyForm}
          values={{}}
          setValues={vi.fn()}
          onSave={vi.fn()}
          onCancel={vi.fn()}
          isSaving={false}
          error=""
        />
      )
      expect(screen.getByText("View Test Resource")).toBeInTheDocument()
      expect(screen.queryByRole("button", { name: /save/i })).not.toBeInTheDocument()
    })

    it("displays error message if provided", () => {
      render(
        <AdminManagedForm
          mode="create"
          spec={dummySpec}
          form={dummyForm}
          values={{}}
          setValues={vi.fn()}
          onSave={vi.fn()}
          onCancel={vi.fn()}
          isSaving={false}
          error="Test validation error"
        />
      )
      expect(screen.getByText("Test validation error")).toBeInTheDocument()
    })
  })

  describe("FormControl", () => {
    it("renders input field and updates value", () => {
      const onChange = vi.fn()
      const field: FormField = { data_type: "string", display_type: "input" }
      render(
        <FormControl
          name="test"
          field={field}
          value="initial"
          mode="edit"
          onChange={onChange}
        />
      )

      const input = screen.getByRole("textbox")
      expect(input).toHaveValue("initial")

      fireEvent.change(input, { target: { value: "updated" } })
      expect(onChange).toHaveBeenCalledWith("updated")
    })

    it("disables input in view mode", () => {
      const field: FormField = { data_type: "string", display_type: "input" }
      render(
        <FormControl
          name="test"
          field={field}
          value="initial"
          mode="view"
          onChange={vi.fn()}
        />
      )

      const input = screen.getByRole("textbox")
      expect(input).toBeDisabled()
    })

    it("renders and updates structured user interface settings", () => {
      const onChange = vi.fn()
      const field: FormField = { data_type: "json", display_type: "user-settings" }
      render(
        <FormControl
          name="ui_settings"
          field={field}
          value={{ analysis_layout: "classic", sample_list_layout: "modern" }}
          mode="edit"
          onChange={onChange}
        />
      )

      expect(screen.getByRole("tablist", { name: "Analysis workspace layout" })).toBeVisible()
      expect(screen.getByRole("tablist", { name: "Samples worklist layout" })).toBeVisible()
      fireEvent.click(screen.getAllByRole("tab", { name: "Modern" })[0])

      expect(onChange).toHaveBeenCalledWith(expect.objectContaining({
        analysis_layout: "modern",
        sample_list_layout: "modern",
        analysis_modern_view_tried: true,
      }))
    })

    it("makes structured user settings read-only in view mode", () => {
      const field: FormField = { data_type: "json", display_type: "user-settings" }
      render(
        <FormControl
          name="ui_settings"
          field={field}
          value={{ analysis_layout: "classic", sample_list_layout: "classic" }}
          mode="view"
          onChange={vi.fn()}
        />
      )

      screen.getAllByRole("tab").forEach((tab) => expect(tab).toBeDisabled())
    })
  })
})
