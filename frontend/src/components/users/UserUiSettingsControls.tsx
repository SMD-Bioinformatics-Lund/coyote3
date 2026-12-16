// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { Surface } from "@/components/ui/surface"
import type { ReactNode } from "react"
import { icon as appIcon } from "@/lib/assets"
import { SegmentedControl } from "@/components/ui/segmented-control"
import { PageSizeSelect } from "@/components/data-table/PageSizeSelect"
import {
  normalizeUserUiSettings,
  type AnalysisLayout,
  type SampleListLayout,
  type UserUiSettings,
} from "@/lib/user-settings"

const LAYOUT_ITEMS = [
  { value: "classic", label: "Classic" },
  { value: "modern", label: "Modern" },
] as const

export function UserUiSettingsControls({
  value,
  onChange,
  disabled = false,
}: {
  value: Partial<UserUiSettings> | null | undefined
  onChange: (settings: UserUiSettings) => void
  disabled?: boolean
}) {
  const settings = normalizeUserUiSettings(value)

  const updateAnalysisLayout = (layout: AnalysisLayout) => {
    if (disabled) return
    onChange({
      ...settings,
      analysis_layout: layout,
      analysis_modern_view_tried: settings.analysis_modern_view_tried || layout === "modern",
    })
  }

  const updateSampleListLayout = (layout: SampleListLayout) => {
    if (disabled) return
    onChange({
      ...settings,
      sample_list_layout: layout,
      sample_list_modern_view_tried: settings.sample_list_modern_view_tried || layout === "modern",
    })
  }

  return (
    <div className="user-preferences grid gap-4 lg:grid-cols-2">
      <SettingRow icon={appIcon.sunMoon} title="Theme"
        description="Auto follows your local time: light 07:00–19:00, dark overnight. Saved to your account.">
        <SegmentedControl ariaLabel="Theme preference" value={settings.theme}
          onValueChange={(theme: UserUiSettings["theme"]) => { if (!disabled) onChange({ ...settings, theme }) }}
          items={[{ value: "auto", label: "Auto", disabled }, { value: "light", label: "Light", disabled }, { value: "dark", label: "Dark", disabled }]} />
      </SettingRow>
      <SettingRow
        icon={appIcon.layoutGrid}
        title="Analysis workspace"
        description="Choose a combined findings page or separate analysis tabs."
      >
        <SegmentedControl
          ariaLabel="Analysis workspace layout"
          value={settings.analysis_layout}
          onValueChange={updateAnalysisLayout}
          items={LAYOUT_ITEMS.map((item) => ({ ...item, disabled }))}
          className="w-full sm:max-w-64"
        />
      </SettingRow>
      <SettingRow
        icon={appIcon.tableProperties}
        title="Table page size"
        description="Set the default number of rows shown in paginated tables."
      >
        <label className="grid min-w-0 grid-cols-1 gap-1">
          <span className="sr-only">Rows per table page</span>
          <PageSizeSelect
            ariaLabel="Rows per table page"
            value={settings.table_page_size}
            disabled={disabled}
            onValueChange={(tablePageSize) => onChange({ ...settings, table_page_size: tablePageSize })}
            optionLabel={(pageSize) => `${pageSize} rows`}
            className="paper-inset h-9 w-full rounded-lg px-3 text-sm font-medium text-foreground outline-none focus:ring-3 focus:ring-ring/30 sm:max-w-64"
          />
        </label>
      </SettingRow>
      <SettingRow
        icon={appIcon.rows3}
        title="Samples worklist"
        description="Choose a combined worklist or separate live and reported tabs."
      >
        <SegmentedControl
          ariaLabel="Samples worklist layout"
          value={settings.sample_list_layout}
          onValueChange={updateSampleListLayout}
          items={LAYOUT_ITEMS.map((item) => ({ ...item, disabled }))}
          className="w-full sm:max-w-64"
        />
      </SettingRow>
    </div>
  )
}

function SettingRow({
  icon: Icon,
  title,
  description,
  children,
}: {
  icon: typeof appIcon.layoutGrid
  title: string
  description: string
  children: ReactNode
}) {
  return (
    <Surface variant="inset" className="preference-item flex min-w-0 flex-col p-3">
      <div className="mb-3 flex flex-1 items-start gap-2">
        <Icon className="mt-0.5 h-4 w-4 shrink-0 text-primary" />
        <div>
          <h4 className="text-sm font-semibold text-foreground">{title}</h4>
          <p className="text-xs text-muted-foreground">{description}</p>
        </div>
      </div>
      {children}
    </Surface>
  )
}
