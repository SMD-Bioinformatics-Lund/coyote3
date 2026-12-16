// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { useState, useRef, useEffect, useLayoutEffect, useMemo } from "react"
import { Outlet, Link, useLocation, useNavigate, useNavigationType, useSearchParams } from "react-router-dom"
import { useIsFetching, useQuery, useQueryClient } from "@tanstack/react-query"
import { clearSessionState } from "@/lib/session-state"
import { ThemeToggle } from "./theme-toggle"
import { EnvironmentBanner } from "./EnvironmentBanner"
import { WebAppInstall } from "./WebAppInstall"
import { FrontendUpdate } from "./FrontendUpdate"
import { icon } from "@/lib/assets"
import { cn } from "@/lib/utils"
import { Button } from "@/components/ui/button"
import { api, ApiClientError } from "@/lib/api"
import type { SampleNavigationCountsPayload } from "@/lib/generated"
import { appPath } from "@/lib/runtime-paths"
import { runtimeConfig } from "@/lib/runtime-config"
import { NotificationBell } from "@/components/notifications/NotificationBell"
import { useNotifications } from "@/components/notifications/use-notifications"
import { GlobalLoadingIndicator } from "@/components/layout/AppLoader"
import { BrandLogo } from "@/components/layout/BrandLogo"
import { AppFooter } from "@/components/layout/AppFooter"
import { ADMIN_ENTRY_PERMISSIONS, hasAnyPermission, hasPermission, type CurrentUserAccess } from "@/lib/access-control"
import { moduleIsEnabled, useApplicationModules } from "@/lib/app-module-state"
import { DEFAULT_ENVIRONMENT } from "@/lib/defaults"
import { USER_UI_DEFAULTS } from "@/lib/defaults"
import { useTheme } from "next-themes"
import { useUpdateUiSettings } from "@/lib/user-settings"
import { notifyActionError } from "@/lib/notifications"

type PublicContactPayload = {
  support?: Record<string, string>
  codebase?: Record<string, string>
  links?: Array<Record<string, string>>
}

function navigationAccessDenied(error: Error | null): boolean {
  return Boolean(error && "status" in error && (error.status === 401 || error.status === 403))
}

export function Layout() {
  const { setTheme } = useTheme()
  const updateUiSettings = useUpdateUiSettings()
  const queryClient = useQueryClient()
  const location = useLocation()
  const navigationType = useNavigationType()
  const navigate = useNavigate()
  const [searchParams, setSearchParams] = useSearchParams()
  const isPublicRoute =
    location.pathname === "/about" ||
    location.pathname === "/about/vep" ||
    location.pathname === "/contact" ||
    location.pathname === "/public" ||
    location.pathname.startsWith("/public/")
  const [desktopCollapsed, setDesktopCollapsed] = useState(true)
  const [compact, setCompact] = useState(() => window.matchMedia("(width < 48rem)").matches)
  const [menuOpen, setMenuOpen] = useState(false)
  const isCollapsed = compact ? !menuOpen : desktopCollapsed
  const sidebarTrigger = useRef<HTMLButtonElement>(null)
  const [headerMenu, setHeaderMenu] = useState<"user" | "notifications" | null>(null)
  const [activeAssayCategory, setActiveAssayCategory] = useState<string | null>(null)
  const headerControls = useRef<HTMLDivElement>(null)
  const userMenuRef = useRef<HTMLDivElement>(null)
  const assayMenuRef = useRef<HTMLDivElement>(null)
  const mainScrollRef = useRef<HTMLElement>(null)
  const scrollPositions = useRef(new Map<string, number>())
  const previousPath = useRef(location.pathname)
  const [showBackToTop, setShowBackToTop] = useState(false)
  const { appVersion } = runtimeConfig
  const { unreadCount, clinicalUpdatesDegraded } = useNotifications()
  const backgroundFetches = useIsFetching({
    predicate: (query) => query.state.data !== undefined && query.meta?.backgroundIndicator !== false,
  })
  const modulesQuery = useApplicationModules()
  const modules = modulesQuery.data

  const { data: user } = useQuery<CurrentUserAccess | null>({
    queryKey: ['whoami'],
    queryFn: async () => {
      if (!isPublicRoute) return api.get('/auth/whoami').then(res => res.data)
      try {
        const response = await api.get<CurrentUserAccess>('/auth/whoami', {
          credentials: "same-origin", errorNotice: "inline", redirectOnUnauthorized: false,
        })
        return response.data
      } catch (error) {
        if (error instanceof ApiClientError && error.status) return null
        throw error
      }
    },
  })

  const accountTheme = user?.ui_settings?.theme || USER_UI_DEFAULTS.theme
  useEffect(() => {
    if (user?.username) setTheme(accountTheme)
  }, [user?.username, accountTheme, setTheme])

  useEffect(() => {
    if (user?.must_change_password) navigate("/change-password", { replace: true })
  }, [user?.must_change_password, location.pathname, navigate])

  const navigationProfileScope = searchParams.get("profile_scope") === "all" ? "all" : DEFAULT_ENVIRONMENT
  const canViewSamples = hasPermission(user, "sample:view")
  const canViewFindings = hasPermission(user, "gene.annotation:view")
  const canViewReports = hasPermission(user, "report:view")
  const navigationQuery = useQuery({
    queryKey: ['sample-navigation-counts', navigationProfileScope],
    queryFn: () => api.get<SampleNavigationCountsPayload>(
      `/samples/navigation-counts?profile_scope=${encodeURIComponent(navigationProfileScope)}`,
    ).then(res => res.data),
    enabled: !isPublicRoute && canViewSamples && !user?.must_change_password,
    staleTime: 0,
    retry: (failureCount, error) => !navigationAccessDenied(error) && failureCount < 1,
    refetchOnWindowFocus: (query) => navigationAccessDenied(query.state.error) ? false : "always",
    refetchOnReconnect: (query) => navigationAccessDenied(query.state.error) ? false : "always",
  })

  const navigationCounts = navigationQuery.data
  const { data: contactData } = useQuery({
    queryKey: ["public-contact"],
    queryFn: () => api.get<PublicContactPayload>("/public/contact").then(res => res.data),
    staleTime: 10 * 60 * 1000,
  })

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (!headerControls.current?.contains(event.target as Node)) {
        setHeaderMenu(null)
      } else if (!userMenuRef.current?.contains(event.target as Node)) {
        setHeaderMenu(current => current === "user" ? null : current)
      }
      if (assayMenuRef.current && !assayMenuRef.current.contains(event.target as Node)) {
        setActiveAssayCategory(null)
      }
    }
    document.addEventListener("mousedown", handleClickOutside)
    return () => document.removeEventListener("mousedown", handleClickOutside)
  }, [])

  useEffect(() => {
    const media = window.matchMedia("(width < 48rem)")
    const resize = () => {
      setCompact(media.matches)
      setMenuOpen(false)
    }
    media.addEventListener("change", resize)
    return () => media.removeEventListener("change", resize)
  }, [])

  useEffect(() => { setMenuOpen(false) }, [location.key])

  useEffect(() => {
    if (!menuOpen) return
    const close = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return
      setMenuOpen(false)
      sidebarTrigger.current?.focus()
    }
    document.addEventListener("keydown", close)
    return () => document.removeEventListener("keydown", close)
  }, [menuOpen])

  // The scrolling element survives route changes. Keep positions per history
  // entry, leaving in-place filter changes and fragment links alone.
  useLayoutEffect(() => {
    const main = mainScrollRef.current
    if (!main) return
    const positions = scrollPositions.current
    const saved = navigationType === "POP" ? positions.get(location.key) : undefined
    const changed = previousPath.current !== location.pathname
    previousPath.current = location.pathname
    let observer: ResizeObserver | undefined
    const stopRestoring = () => observer?.disconnect()
    if (saved !== undefined || (changed && !location.hash)) {
      const target = saved ?? 0
      main.scrollTop = target
      main.scrollLeft = 0
      // A lazy route may render a short loading indicator before its content.
      if (main.scrollTop < target && main.firstElementChild) {
        observer = new ResizeObserver(() => {
          main.scrollTop = target
          if (main.scrollTop >= target) stopRestoring()
        })
        observer.observe(main.firstElementChild)
      }
    }
    const remember = () => positions.set(location.key, main.scrollTop)
    remember()
    if (positions.size > 100) positions.delete(positions.keys().next().value!)
    main.addEventListener("scroll", remember)
    const interruptions = ["wheel", "touchstart", "pointerdown", "keydown"]
    for (const event of interruptions) main.addEventListener(event, stopRestoring)
    return () => {
      stopRestoring()
      main.removeEventListener("scroll", remember)
      for (const event of interruptions) main.removeEventListener(event, stopRestoring)
    }
  }, [location.key, location.pathname, location.hash, navigationType])

  useEffect(() => {
    const scrollContainer = mainScrollRef.current
    if (!scrollContainer) return

    const updateVisibility = () => {
      const pageExceedsThreshold =
        scrollContainer.scrollHeight > scrollContainer.clientHeight * 1.1
      setShowBackToTop(pageExceedsThreshold)
    }

    updateVisibility()
    window.addEventListener("resize", updateVisibility)
    const resizeObserver = new ResizeObserver(updateVisibility)
    resizeObserver.observe(scrollContainer)
    if (scrollContainer.firstElementChild) {
      resizeObserver.observe(scrollContainer.firstElementChild)
    }

    return () => {
      window.removeEventListener("resize", updateVisibility)
      resizeObserver.disconnect()
    }
  }, [location.pathname])

  const handleLogout = async () => {
    try {
      await api.delete('/auth/sessions/current')
      await clearSessionState(queryClient)
      navigate('/login')
    } catch (e) {
      console.error('Logout failed', e)
    }
  }

  const canAccessAdministration = hasAnyPermission(user, ADMIN_ENTRY_PERMISSIONS)
  const publicOnlyMode = isPublicRoute && !user
  const userDisplayName = user?.firstname?.trim() || user?.username || "Loading..."
  const userInitial = userDisplayName.charAt(0).toUpperCase() || "U"

  const navigationSections = useMemo(() => {
    if (publicOnlyMode) {
      const publicItems = [
        ...(moduleIsEnabled(modules, "assay_catalog") ? [
          { name: "Public Home", href: "/public", icon: icon.bookOpen },
          { name: "Catalog", href: "/public/catalog", icon: icon.fileText },
          { name: "Matrix", href: "/public/matrix", icon: icon.grid2X2 },
        ] : []),
        { name: "About", href: "/about", icon: icon.fileQuestion },
        { name: "Contact", href: "/contact", icon: icon.lifeBuoy },
      ]
      return [
        {
          label: "Public",
          items: publicItems,
        },
      ]
    }
    const sections = [
      {
        label: "Workspace",
        items: [
          { name: "Home", href: "/", icon: icon.layoutDashboard },
          ...(canViewSamples ? [{ name: "Samples", href: "/samples", icon: icon.dna }] : []),
          ...(canViewFindings && moduleIsEnabled(modules, "variant_search") ? [{ name: "Variant Search", href: "/variants/search", icon: icon.search }] : []),
          ...(canViewFindings && moduleIsEnabled(modules, "variant_search") ? [{ name: "Gene Cohorts", href: "/variants/gene-cohort", icon: icon.barChart3 }] : []),
          ...(canViewReports && moduleIsEnabled(modules, "reports") ? [{ name: "Reports", href: "/reports", icon: icon.fileText }] : []),
        ],
      },
      {
        label: "Reference",
        items: [
          ...(moduleIsEnabled(modules, "knowledgebases") ? [{ name: "Knowledgebases", href: "/knowledgebases", icon: icon.database }] : []),
          ...(moduleIsEnabled(modules, "assay_catalog") ? [
            { name: "Matrix", href: "/public/matrix", icon: icon.grid2X2 },
            { name: "Catalog", href: "/public/catalog", icon: icon.fileText },
          ] : []),
          { name: "About", href: "/about", icon: icon.bookOpen },
          { name: "Contact", href: "/contact", icon: icon.lifeBuoy },
        ],
      },
    ]
    if (canAccessAdministration) {
      sections.push({
        label: "Administration",
        items: [{ name: "Admin Settings", href: "/admin", icon: icon.settings }],
      })
    }
    return sections
  }, [canAccessAdministration, canViewSamples, canViewFindings, canViewReports, modules, publicOnlyMode])

  const activeCategory = searchParams.get("panel_type") || searchParams.get("category") || ""
  const activePanelTech = searchParams.get("panel_tech") || ""
  const activeAssayGroup = searchParams.get("assay_group") || searchParams.get("group") || ""

  const navGroups = useMemo(() => {
    return Object.keys(navigationCounts?.counts || {}).map((key) => {
      const [category, family, assay_group] = key.split(":")
      return { category, family, assay_group }
    }).filter((group) => group.category && group.family && group.assay_group)
  }, [navigationCounts])

  const issueMenuLinks = useMemo(() => {
    const codebase = contactData?.codebase || {}
    return [
      {
        label: "Report a Bug",
        url: codebase.bug_report_url,
        icon: icon.bug,
      },
      {
        label: "Request a Feature",
        url: codebase.feature_request_url,
        icon: icon.lightbulb,
      },
      {
        label: "Support",
        url: codebase.support_request_url,
        icon: icon.lifeBuoy,
      },
    ].filter((link) => Boolean(link.url))
  }, [contactData])

  const assayTree = useMemo(() => {
    const tree: Record<string, Record<string, any[]>> = {}
    for (const group of navGroups) {
      const category = String(group.category || "").toLowerCase()
      const family = String(group.family || "assay").toLowerCase()
      tree[category] ||= {}
      tree[category][family] ||= []
      tree[category][family].push(group)
    }
    for (const category of Object.keys(tree)) {
      for (const family of Object.keys(tree[category])) {
        tree[category][family].sort((a, b) => String(a.assay_group).localeCompare(String(b.assay_group)))
      }
    }
    return tree
  }, [navGroups])

  const assayCategories = useMemo(() => {
    const preferred = ["dna", "rna"]
    return [
      ...preferred.filter((category) => assayTree[category]),
      ...Object.keys(assayTree).filter((category) => !preferred.includes(category)).sort(),
    ].filter((category) => {
      if (category === "dna") return moduleIsEnabled(modules, "dna_analysis")
      if (category === "rna") return moduleIsEnabled(modules, "rna_analysis")
      return true
    })
  }, [assayTree, modules])

  const navigationCount = (group: any) => {
    const key = [group.category, group.family, group.assay_group]
      .map((value) => String(value || "").trim().toLowerCase())
      .join(":")
    return navigationCounts?.counts?.[key] ?? 0
  }

  const setSampleGroupFilter = (group: any) => {
    const newParams = new URLSearchParams(searchParams)
    const isActive =
      activeCategory === group.category &&
      activePanelTech === group.family &&
      activeAssayGroup === group.assay_group
    for (const key of ["category", "panel_type", "panel_tech", "group", "assay_group", "assay"]) {
      newParams.delete(key)
    }
    newParams.delete("live_page")
    newParams.delete("reported_page")
    if (!isActive) {
      newParams.set("panel_type", group.category)
      newParams.set("panel_tech", group.family)
      newParams.set("assay_group", group.assay_group)
    }
    setSearchParams(newParams)
    setActiveAssayCategory(null)
    if (location.pathname !== "/samples") navigate(`/samples?${newParams.toString()}`)
  }

  if (user?.must_change_password) return null

  return (
    <div className={cn(
      "relative isolate flex h-dvh flex-col overflow-hidden bg-transparent font-sans antialiased [--app-sidebar-width:0px]",
      isCollapsed ? "md:[--app-sidebar-width:52px]" : "md:[--app-sidebar-width:max(196px,13.5rem)]",
    )}>
      <EnvironmentBanner />
      <FrontendUpdate />
      {backgroundFetches > 0 && <GlobalLoadingIndicator />}
      <div aria-hidden="true" className="app-chrome-bg pointer-events-none absolute inset-0 z-0">
        <span className="app-canvas-frame" />
        <span className="app-canvas-frame" />
        <span className="app-canvas-frame" />
        <span className="app-canvas-frame" />
      </div>
      <header className={cn("app-chrome-surface shrink-0 rounded-none border-0 text-chrome-foreground", headerMenu ? "z-[81]" : "z-30")}>
        <div className="flex min-h-16 w-full flex-wrap items-center justify-between gap-x-2 gap-y-1 px-2 py-1 sm:gap-x-4">
          <Button
            variant="ghost"
            size="icon"
            ref={sidebarTrigger}
            aria-expanded={!isCollapsed}
            aria-controls="app-sidebar"
            onClick={() => compact ? setMenuOpen(open => !open) : setDesktopCollapsed(collapsed => !collapsed)}
            className="h-8 w-8 shrink-0 rounded-lg border border-[var(--chrome-border)] bg-[var(--chrome-control)] text-chrome-muted-foreground hover:bg-[var(--chrome-control-hover)] hover:text-chrome-foreground"
            title={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
            aria-label={isCollapsed ? "Expand sidebar" : "Collapse sidebar"}
          >
            {isCollapsed ? <icon.panelRightClose className="h-8 w-8" /> : <icon.panelLeftClose className="h-8 w-8" />}
          </Button>
          <Link to="/" aria-label="Coyote4 home" className="flex shrink-0 items-center gap-y-3 gap-x-1.5">
            <BrandLogo className="h-8 sm:h-10" />
          </Link>

          {!publicOnlyMode && canViewSamples && assayCategories.length > 0 && (
          <div className="relative order-last flex w-full min-w-0 items-center sm:order-none sm:w-auto" ref={assayMenuRef}>
            <div className="flex flex-wrap items-center gap-1.5 text-xs font-bold text-chrome-muted-foreground">
              {assayCategories.map(category => (
                <button
                  key={category}
                  onClick={() => {
                    const opening = activeAssayCategory !== category
                    setActiveAssayCategory(opening ? category : null)
                    if (opening && navigationQuery.isStale && !navigationAccessDenied(navigationQuery.error)) {
                      void navigationQuery.refetch({ cancelRefetch: false })
                    }
                  }}
                  className={cn(
                    "inline-flex min-h-9 items-center gap-1.5 rounded-lg px-4 py-1.5 uppercase tracking-wider transition-colors duration-100",
                    activeCategory === category || activeAssayCategory === category
                      ? "border border-[var(--chrome-active-border)] bg-[var(--chrome-active)] text-chrome-foreground shadow-sm"
                      : "border border-[var(--chrome-border)] bg-[var(--chrome-control)] text-chrome-muted-foreground hover:bg-[var(--chrome-control-hover)] hover:text-chrome-foreground"
                  )}
                >
                  {category}
                  <icon.chevronDown className={cn("h-3.5 w-3.5 transition-transform duration-100", activeAssayCategory === category && "rotate-180")} />
                </button>
              ))}
            </div>
            {activeAssayCategory && (
              <div className="paper-menu absolute left-0 top-full z-50 mt-2 max-h-[60dvh] w-full overflow-y-auto rounded-lg p-3 sm:w-[min(720px,calc(100vw-14rem))]">
                <div className="mb-3 flex items-center justify-between gap-3 border-b border-border pb-2">
                  <div>
                    <p className="type-meta font-semibold uppercase tracking-wider text-primary">{activeAssayCategory}</p>
                    <p className="text-xs text-muted-foreground">Filter samples by assay family and assay group.</p>
                  </div>
                  <Link
                    to="/samples"
                    onClick={() => setActiveAssayCategory(null)}
                    className="paper-raised-control rounded-lg px-2.5 py-1.5 text-xs font-bold"
                  >
                    All production
                  </Link>
                </div>
                <div className="grid gap-3 md:grid-cols-3">
                  {Object.entries(assayTree[activeAssayCategory] || {}).map(([family, groups]) => (
                    <div key={family} className="paper-inset rounded-lg p-2">
                      <h3 className="mb-2 rounded-md bg-muted/70 px-2 py-1 type-meta font-semibold uppercase tracking-wider text-foreground">
                        {family}
                      </h3>
                      <div className="space-y-1">
                        {groups.map(group => {
                          const isActive =
                            activeCategory === group.category &&
                            activePanelTech === group.family &&
                            activeAssayGroup === group.assay_group
                          return (
                            <button
                              key={`${group.category}-${group.family}-${group.assay_group}`}
                              type="button"
                              onClick={() => setSampleGroupFilter(group)}
                              className={cn(
                                "flex w-full items-center justify-between gap-2 rounded-md px-2 py-1.5 text-left text-xs font-bold transition-colors",
                                isActive ? "bg-primary text-primary-foreground" : "text-muted-foreground hover:bg-muted hover:text-foreground"
                              )}
                              title={`${group.category.toUpperCase()} / ${group.family} / ${group.assay_group}`}
                            >
                              <span className="truncate">{String(group.assay_group).replaceAll("_", " ")}</span>
                              <span className={cn("rounded-full px-1.5 py-0.5 type-label", isActive ? "bg-primary-foreground/20" : "bg-muted")}>
                                {navigationCount(group)}
                              </span>
                            </button>
                          )
                        })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
          )}

          <div ref={headerControls} className="relative ml-auto flex h-full items-center gap-2">
            <ThemeToggle className="border-[var(--chrome-border)] text-chrome-muted-foreground hover:bg-[var(--chrome-control-hover)] hover:text-chrome-foreground" value={user ? accountTheme : undefined}
              disabled={updateUiSettings.isPending}
              onChange={user ? (theme) => updateUiSettings.mutate({ theme }, {
                onError: (error) => notifyActionError("Unable to save theme", error, "User settings"),
              }) : undefined} />
            {!publicOnlyMode && (
              <NotificationBell open={headerMenu === "notifications"} onOpenChange={open =>
                setHeaderMenu(current => open ? "notifications" : current === "notifications" ? null : current)
              } />
            )}
            {publicOnlyMode ? (
              <Link
                to="/login"
                className="inline-flex h-10 items-center rounded-lg border border-[var(--chrome-border)] bg-[var(--chrome-control)] px-3 text-sm font-medium text-chrome-foreground hover:bg-[var(--chrome-control-hover)]"
              >
                Sign in
              </Link>
            ) : (
            <div className="relative" ref={userMenuRef}>
              <button
                onClick={() => setHeaderMenu(current => current === "user" ? null : "user")}
                aria-label={`User menu for ${userDisplayName}`}
                className="flex items-center gap-2 rounded-lg border border-[var(--chrome-border)] bg-[var(--chrome-control)] px-2 py-1.5 hover:bg-[var(--chrome-control-hover)]"
              >
                <div className="brand-gradient-fill flex h-8 w-8 shrink-0 items-center justify-center rounded-full font-bold text-primary-foreground shadow-md">
                  {userInitial}
                </div>
                <div className="hidden max-w-[16vw] flex-col items-start text-xs leading-tight md:flex">
                  <span className="max-w-full truncate font-bold">{userDisplayName}</span>
                  <span className="max-w-full truncate text-chrome-muted-foreground">{user?.role || "Guest"}</span>
                </div>
                <icon.chevronDown className="h-4 w-4 text-chrome-muted-foreground" />
              </button>

              {headerMenu === "user" && (
                <div className="paper-menu absolute right-0 top-full z-50 mt-2 max-h-[calc(100dvh-8rem)] w-60 overflow-y-auto rounded-lg py-1">
              <Link to="/profile" className="flex items-center px-4 py-2.5 text-sm font-normal transition-colors hover:bg-muted/80" onClick={() => setHeaderMenu(null)}>
                    <icon.user className="mr-3 h-4 w-4 text-primary" /> Profile
                  </Link>
                  <Link to="/profile/access-tokens" className="flex items-center px-4 py-2.5 text-sm font-normal transition-colors hover:bg-muted/80" onClick={() => setHeaderMenu(null)}>
                    <icon.keyRound className="mr-3 h-4 w-4 text-primary" /> Access tokens
                  </Link>
                  <Link to="/notifications" className="flex items-center justify-between px-4 py-2.5 text-sm font-normal transition-colors hover:bg-muted/80" onClick={() => setHeaderMenu(null)}>
                    <span className="flex items-center">
                      <icon.bell className="mr-3 h-4 w-4 text-primary" /> Notifications
                    </span>
                    {unreadCount > 0 && (
                      <span className="rounded-full bg-primary px-1.5 py-0.5 type-label font-semibold text-primary-foreground">
                        {unreadCount}
                      </span>
                    )}
                  </Link>
                  <div className="my-1 border-t border-border/50"></div>
                  <WebAppInstall />
                  <Link to="/about" className="flex items-center px-4 py-2.5 text-sm font-normal transition-colors hover:bg-muted/80" onClick={() => setHeaderMenu(null)}>
                    <icon.fileQuestion className="mr-3 h-4 w-4 text-primary" /> About Coyote4
                  </Link>
                  <Link to="/contact" className="flex items-center px-4 py-2.5 text-sm font-normal transition-colors hover:bg-muted/80" onClick={() => setHeaderMenu(null)}>
                    <icon.lifeBuoy className="mr-3 h-4 w-4 text-primary" /> Contact
                  </Link>
                  {issueMenuLinks.map((link) => (
                    <a
                      key={link.label}
                      href={publicHref(link.url)}
                      target={isExternalHref(link.url) ? "_blank" : undefined}
                      rel={isExternalHref(link.url) ? "noreferrer" : undefined}
                      className="flex items-center px-4 py-2.5 text-sm font-normal transition-colors hover:bg-muted/80"
                      onClick={() => setHeaderMenu(null)}
                    >
                      <link.icon className="mr-3 h-4 w-4 text-primary" /> {link.label}
                    </a>
                  ))}
                  <div className="my-1 border-t border-border/50"></div>
                  <button onClick={handleLogout} className="flex w-full items-center px-4 py-2.5 text-left text-sm font-normal text-destructive transition-colors hover:bg-destructive/10">
                    <icon.logOut className="mr-3 h-4 w-4" /> Logout
                  </button>
                </div>
              )}
            </div>
            )}
          </div>
        </div>
      </header>

      <div className="relative z-10 flex min-h-0 flex-1 overflow-hidden">
        {menuOpen && <button type="button" aria-label="Dismiss navigation" className="absolute inset-0 z-40 bg-foreground/20" onClick={() => setMenuOpen(false)} />}
        <aside
          id="app-sidebar"
          className={cn("app-chrome-surface app-chrome-sidebar flex shrink-0 flex-col rounded-none border-0 text-chrome-foreground transition-[width] duration-150 ease-out",
            compact ? "absolute inset-y-0 left-0 z-50 w-56 max-w-[85%]" : "w-[var(--app-sidebar-width)]",
            compact && !menuOpen && "hidden")}
        >
          <nav className="app-scroll-viewport min-h-0 flex-1 overflow-y-auto px-1.5 py-3 overflow-x-hidden scrollbar-none">
            <div className="space-y-3">
              {navigationSections.map((section, sectionIndex) => (
                <div key={section.label} className="space-y-1">
                  {!isCollapsed ? (
                    <div className="px-2 pt-1 type-label font-semibold uppercase tracking-wider text-chrome-muted-foreground">
                      {section.label}
                    </div>
                  ) : sectionIndex > 0 ? (
                    <div className="mx-auto h-px w-7 bg-[var(--chrome-border)]" aria-hidden="true" />
                  ) : (
                    <div className="h-px" aria-hidden="true" />
                  )}
                  {section.items.map((item) => {
                    const isActive = location.pathname === item.href ||
                                    (item.href !== '/' && location.pathname.startsWith(item.href))
                    return (
                      <Link
                        key={item.name}
                        to={item.href}
                        onClick={() => setMenuOpen(false)}
                        aria-label={item.name}
                        aria-current={isActive ? "page" : undefined}
                        title={isCollapsed ? `${section.label}: ${item.name}` : undefined}
                        className={cn(
                          "group flex items-center rounded-lg py-2.5 text-sm font-semibold transition-colors duration-100",
                          isCollapsed ? "justify-center px-0" : "px-3",
                          isActive
                            ? "border border-[var(--chrome-active-border)] bg-[var(--chrome-active)] text-chrome-foreground shadow-sm"
                            : "text-chrome-muted-foreground hover:bg-[var(--chrome-control-hover)] hover:text-chrome-foreground"
                        )}
                      >
                        <item.icon className={cn("h-5 w-5 flex-shrink-0", !isCollapsed && "mr-2")} aria-hidden="true" />
                        {!isCollapsed && <span className="min-w-0 wrap-anywhere">{item.name}</span>}
                      </Link>
                    )
                  })}
                </div>
              ))}
            </div>
          </nav>

          <div className="shrink-0 border-t border-[var(--chrome-border)] p-2">
            <div className={cn("flex items-center gap-2", isCollapsed ? "flex-col justify-center" : "flex-col items-stretch")}>
              {user && (
                <div
                  className={cn(
                    "flex items-center gap-2 rounded-lg border border-[var(--chrome-border)] bg-[var(--chrome-control)] text-chrome-foreground",
                    isCollapsed ? "h-9 w-9 justify-center" : "px-2.5 py-2",
                  )}
                  title={isCollapsed ? `${userDisplayName} (${user.role || "Guest"})` : undefined}
                >
                  <span className="brand-gradient-fill flex h-6 w-6 shrink-0 items-center justify-center rounded-full type-meta font-bold text-primary-foreground">
                    {userInitial}
                  </span>
                  {!isCollapsed && (
                    <span className="min-w-0 leading-tight">
                      <span className="block truncate text-xs font-medium">{userDisplayName}</span>
                      <span className="block truncate type-label font-medium text-chrome-muted-foreground">{user.role || "Guest"}</span>
                    </span>
                  )}
                </div>
              )}
              <div
                className={cn(
                  "type-label font-semibold uppercase tracking-wider text-chrome-muted-foreground",
                  isCollapsed ? "max-w-8 text-center [writing-mode:vertical-rl]" : "px-2 pb-1"
                )}
                title={appVersion}
              >
                {appVersion}
              </div>
            </div>
          </div>
        </aside>

        <div inert={menuOpen} className="flex min-h-0 min-w-0 flex-1 flex-col">
          <div className="relative flex min-h-0 min-w-0 flex-1 flex-col">
            <main ref={mainScrollRef} className="app-scroll-viewport min-h-0 min-w-0 flex-1 overflow-y-auto">
              <div className="mx-auto flex min-h-full w-full max-w-(--workspace-max-width) flex-col py-3">
                {clinicalUpdatesDegraded && /^\/(samples|findings|reports|variants)(\/|$)/.test(location.pathname) && (
                  <output className="px-4 py-1 text-sm text-muted-foreground">
                    Live updates are interrupted. Data may be out of date while reconnecting.
                  </output>
                )}
                <Outlet />
              </div>
            </main>
          </div>
          <AppFooter>
            {/* Reserve the button space so scrolling never changes the footer height. */}
            <Button
              type="button"
              size="icon"
              className={cn("rounded-full shadow-lg", !showBackToTop && "invisible")}
              aria-label="Back to top"
              title="Back to top"
              onClick={() => {
                mainScrollRef.current?.scrollTo({
                  top: 0,
                  behavior: "auto",
                })
              }}
            >
              <icon.arrowUp className="h-5 w-5" />
            </Button>
          </AppFooter>
        </div>
      </div>
    </div>
  )
}

function publicHref(url?: string) {
  if (!url) return "#"
  if (/^https?:\/\//i.test(url) || url.startsWith("mailto:") || url.startsWith("tel:")) return url
  return appPath(url)
}

function isExternalHref(url?: string) {
  return Boolean(url && /^https?:\/\//i.test(url))
}
