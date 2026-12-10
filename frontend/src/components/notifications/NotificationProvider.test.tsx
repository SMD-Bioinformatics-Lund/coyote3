// SPDX-FileCopyrightText: 2026 Ram Nanduri
// SPDX-License-Identifier: GPL-3.0-only

import { act, render, screen, waitFor } from "@testing-library/react"
import userEvent from "@testing-library/user-event"
import { afterEach, describe, expect, it, vi } from "vitest"
import { NotificationProvider } from "./NotificationProvider"
import { useNotifications } from "./use-notifications"

function Probe({ title = "Local warning" }: { title?: string }) {
  const inbox = useNotifications()
  return (
    <div>
      {inbox.inboxError && <p>{inbox.inboxError}</p>}
      <output aria-label="Unread count">{inbox.unreadCount}</output>
      <output aria-label="Server read state">{String(inbox.notifications.find(item => item.id === "server-1")?.read)}</output>
      {inbox.notifications.map((item) => <span key={item.id}>{item.title}</span>)}
      <button type="button" onClick={() => inbox.push({ tone: "warning", title, message: "Review it" })}>Push</button>
      <button type="button" onClick={() => inbox.markRead("server-1")}>Read one</button>
      <button type="button" onClick={() => inbox.markUnread("server-1")}>Unread one</button>
      <button type="button" onClick={inbox.markAllRead}>Read all</button>
      <button type="button" onClick={() => inbox.remove("server-1")}>Remove one</button>
      <button type="button" onClick={inbox.clear}>Clear</button>
      <button disabled={!inbox.historyWindow.hasNext} onClick={() => inbox.changeHistoryPage(1)}>Older page</button>
    </div>
  )
}

function response(data: unknown, ok = true) {
  return Promise.resolve(new Response(JSON.stringify(data), { status: ok ? 200 : 503 }))
}

describe("NotificationProvider", () => {
  afterEach(() => { vi.unstubAllGlobals(); window.sessionStorage.clear() })

  it("distinguishes an unavailable inbox from an empty successful refresh", async () => {
    let available = false
    vi.stubGlobal("fetch", vi.fn((url: string) => {
      if (url.includes("whoami")) return response({ username: "reader" })
      return available ? response({ notifications: [] }) : Promise.resolve(new Response("Inbox storage busy", { status: 507 }))
    }))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    expect(await screen.findByText(/Could not refresh notifications/)).toHaveTextContent("Inbox storage busy")
    available = true
    act(() => window.dispatchEvent(new Event("focus")))
    await waitFor(() => expect(screen.queryByText(/Could not refresh notifications/)).toBeNull())
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("0")
  })

  it("shows a live change before older pages finish and closes the stream on unmount", async () => {
    const events = new EventTarget()
    const close = vi.fn()
    vi.stubGlobal("EventSource", class {
      addEventListener = events.addEventListener.bind(events)
      close = close
    })
    const notice = { id: "new", title: "Just published", tone: "info", read: false, created_at: "2026-11-27T12:00:00Z" }
    let releaseHistory!: (r: Response) => void
    let inboxReads = 0
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const path = String(input)
      if (path.includes("whoami")) return response({ username: "reader" })
      if (path.includes("offset=")) return new Promise<Response>(resolve => { releaseHistory = resolve })
      inboxReads++
      const history = Array.from({ length: 200 }, (_, i) => ({
        ...notice, id: String(i), title: `Older ${i}`, read: true, created_at: new Date(1730000000000 - i * 1000).toISOString(),
      }))
      return response({ notifications: inboxReads === 1 ? history : [notice, ...history.slice(0, 199)] })
    }))
    // Signal only once the provider has subscribed after its initial snapshot.
    const listen = vi.spyOn(events, "addEventListener")
    const view = render(<NotificationProvider><Probe /></NotificationProvider>)
    await waitFor(() => expect(listen).toHaveBeenCalledWith("changed", expect.any(Function)))
    act(() => { events.dispatchEvent(new Event("changed")) })
    await waitFor(() => expect(screen.getByLabelText("Unread count")).toHaveTextContent("1"))
    expect(screen.getAllByText("Just published")).toHaveLength(2)
    await act(async () => releaseHistory(await response({ notifications: [{ ...notice, id: "old", title: "Oldest", created_at: "2020-01-01T00:00:00Z", read: true }] })))
    expect(await screen.findByText("Oldest")).toBeVisible()
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("1")
    view.unmount()
    expect(close).toHaveBeenCalledOnce()
  })

  it("keeps polling bounded and counts authorized unread rows outside the current page", async () => {
    let extraUnread = 7
    const historyReads: string[] = []
    let headReads = 0
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const path = String(input)
      if (path.includes("whoami")) return response({ username: "reader" })
      const notice = (i: number) => ({
        id: String(i), title: `Notification ${i}`, read: true, tone: "info",
        created_at: new Date(1730000000000 - i * 1000).toISOString(),
      })
      if (path.includes("offset=")) {
        historyReads.push(path)
        return response({ notifications: Array.from({ length: 200 }, (_, i) => notice(200 + i)) })
      }
      headReads++
      return response({ notifications: Array.from({ length: 201 }, (_, i) => notice(i)), unread_total: extraUnread })
    }))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await waitFor(() => expect(screen.getByLabelText("Unread count")).toHaveTextContent(/^7$/))
    extraUnread = 6
    act(() => window.dispatchEvent(new Event("focus")))
    await waitFor(() => expect(screen.getByLabelText("Unread count")).toHaveTextContent(/^6$/))
    expect(headReads).toBe(2)
    expect(historyReads).toEqual([])
    await userEvent.click(screen.getByRole("button", { name: "Older page" }))
    expect(await screen.findByText("Notification 200")).toBeVisible()
    expect(historyReads).toHaveLength(1)
    expect(historyReads[0]).toContain("offset=200")
    expect(screen.getByRole("button", { name: "Older page" })).toBeDisabled()
  })

  it("does not overwrite a newer inbox refresh with an older response", async () => {
    let finish!: (value: Response) => void
    let inboxCalls = 0
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      if (String(input).includes("whoami")) return response({ username: "reader" })
      if (++inboxCalls === 1) return new Promise<Response>(resolve => { finish = resolve })
      return response({ notifications: [{ id: "server-1", title: "Current notice", tone: "info",
        created_at: "2026-10-25T12:00:00Z", read: false }] })
    }))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await waitFor(() => expect(inboxCalls).toBe(1))
    window.dispatchEvent(new Event("focus"))
    await screen.findByText("Current notice")
    await act(async () => finish(await response({ notifications: [] })))
    expect(screen.getByText("Current notice")).toBeInTheDocument()
  })

  it.each(["Clear", "Read all"])("preserves %s when an older history request arrives late", async action => {
    let saved = false
    let finishHistory!: (value: Response) => void
    const makeNotice = (i: number) => ({
      id: String(i), title: `Notice ${i}`, tone: "info", read: saved,
      created_at: new Date(Date.UTC(2026, 0, 3) - i * 1000).toISOString(),
    })
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input)
      if (path.includes("whoami")) return response({ username: "reader" })
      if (init?.method === "PATCH" || init?.method === "DELETE") {
        saved = true
        return response({ status: "ok" })
      }
      if (path.includes("offset=") && !saved) return new Promise<Response>(resolve => { finishHistory = resolve })
      const rows = saved && action === "Clear" ? [] : path.includes("offset=")
        ? [makeNotice(200)] : Array.from({ length: 200 }, (_, i) => makeNotice(i))
      return response({ notifications: rows })
    }))
    const user = userEvent.setup()
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await screen.findByText("Notice 0")
    await user.click(screen.getByRole("button", { name: action }))
    await waitFor(() => expect(saved).toBe(true))
    await act(async () => finishHistory(await response({ notifications: [{ ...makeNotice(200), read: false }] })))
    expect(screen.getByLabelText("Unread count")).toHaveTextContent(/^0$/)
    if (action === "Clear") expect(screen.queryByText("Notice 200")).not.toBeInTheDocument()
    else expect(await screen.findByText("Notice 200")).toBeVisible()
  })

  it("ignores a delayed dismissal from the previous account", async () => {
    let username = "first"
    let finishDismissal!: (value: Response) => void
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const path = String(input)
      if (path.includes("whoami")) return response({ username })
      if (path.endsWith("/dismiss")) return new Promise<Response>(resolve => { finishDismissal = resolve })
      return response({ notifications: [{ id: "server-1", title: username, tone: "info",
        read: false, created_at: "2026-01-03T00:00:00Z" }] })
    }))
    const user = userEvent.setup()
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await screen.findByText("first")
    await user.click(screen.getByRole("button", { name: "Remove one" }))
    username = "second"
    act(() => window.dispatchEvent(new Event("focus")))
    await screen.findByText("second")
    await act(async () => finishDismissal(await response({ status: "ok" })))
    expect(screen.getByText("second")).toBeVisible()
  })

  it("ignores a malformed saved local inbox", async () => {
    window.sessionStorage.setItem("coyote4:notification-tray:reader", '{"local":{}}')
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => response(
      String(input).includes("whoami") ? { username: "reader" } : { notifications: [] },
    )))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("0")
  })

  it.each(["Read one", "Read all"])("does not mark notifications read when %s fails", async (action) => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).includes("whoami")) return response({ username: "reader" })
      if (init?.method === "PATCH") return response({}, false)
      return response({ notifications: [{ id: "server-1", title: "Unread notice", tone: "info",
        created_at: "2026-10-25T12:00:00Z", read: false }] })
    }))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await screen.findByText("Unread notice")
    await userEvent.click(screen.getByRole("button", { name: action }))
    expect(screen.getByLabelText("Server read state")).toHaveTextContent("false")
  })

  it("retains the inbox during a temporary identity service failure", async () => {
    let unavailable = false
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      if (String(input).includes("whoami")) return unavailable
        ? Promise.resolve(new Response("", { status: 503 })) : response({ username: "reader" })
      return response({ notifications: [{ id: "server-1", title: "Retained notice", tone: "info",
        created_at: "2026-10-25T12:00:00Z", read: false }] })
    }))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await screen.findByText("Retained notice")
    unavailable = true
    window.dispatchEvent(new Event("focus"))
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(3))
    expect(screen.getByText("Retained notice")).toBeInTheDocument()
  })

  it("merges the current user's server inbox with local notifications and persists server actions", async () => {
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input)
      if (path.includes("/auth/whoami")) return response({ username: "Clinician" })
      if (path.includes("/notifications?")) {
        return response({
          notifications: [{
            id: "server-1",
            tone: "info",
            category: "application",
            title: "Server notice",
            message: "A persisted message",
            source: "Operations",
            resource: { type: "sample", id: "S1", sample_name: "CASE-1", finding: "TP53" },
            created_at: "2026-08-02T12:00:00Z",
            read: false,
          }],
        })
      }
      return response({ method: init?.method })
    })
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup()

    render(<NotificationProvider><Probe /></NotificationProvider>)

    expect(await screen.findByText("Server notice")).toBeInTheDocument()
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("1")

    await user.click(screen.getByRole("button", { name: "Push" }))
    expect(await screen.findAllByText("Local warning")).toHaveLength(2)
    expect(screen.getByText("Review it")).toBeInTheDocument()
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("2")

    await user.click(screen.getByRole("button", { name: "Read one" }))
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("1")
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/notifications/server-1/read"),
      expect.objectContaining({ method: "PATCH" }),
    ))

    await user.click(screen.getByRole("button", { name: "Read all" }))
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("0")
    expect(screen.getByText("Server notice")).toBeInTheDocument()
    await user.click(screen.getByRole("button", { name: "Unread one" }))
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("1")
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/notifications/server-1/unread"),
      expect.objectContaining({ method: "PATCH" }),
    ))
    await user.click(screen.getByRole("button", { name: "Remove one" }))
    await waitFor(() => expect(screen.queryByText("Server notice")).not.toBeInTheDocument())
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining("/notifications/server-1/dismiss"),
      expect.objectContaining({ method: "PATCH" }),
    )
    await user.click(screen.getByRole("button", { name: "Clear" }))
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("0")
    window.dispatchEvent(new Event("focus"))
    await waitFor(() => expect(fetchMock.mock.calls.filter(([input]) => String(input).includes("whoami"))).toHaveLength(2))
    expect(screen.queryByText("Server notice")).not.toBeInTheDocument()
    expect(fetchMock.mock.calls.some(([, init]) => init?.method === "DELETE")).toBe(false)
  })

  it("clears inbox state when the session endpoint is unauthenticated", async () => {
    vi.stubGlobal("fetch", vi.fn(() => response({}, false)))
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await waitFor(() => expect(screen.getByLabelText("Unread count")).toHaveTextContent("0"))
    expect(screen.queryByText("Server notice")).not.toBeInTheDocument()
  })

  it("keeps a notification visible when its dismissal cannot be saved", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => {
      const path = String(input)
      if (path.includes("whoami")) return response({ username: "reader" })
      if (path.endsWith("/dismiss")) return response({ detail: "Unavailable" }, false)
      return response({ notifications: [{
        id: "server-1", title: "Unsaved notice", message: "Synthetic",
        created_at: "2026-10-25T12:00:00Z", read: false,
      }] })
    }))
    const user = userEvent.setup()
    render(<NotificationProvider><Probe /></NotificationProvider>)
    expect(await screen.findByText("Unsaved notice")).toBeVisible()
    await user.click(screen.getByRole("button", { name: "Remove one" }))
    await waitFor(() => expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining("/notifications/server-1/dismiss"),
      expect.objectContaining({ method: "PATCH" }),
    ))
    expect(screen.getByText("Unsaved notice")).toBeVisible()
  })

  it.each(["Remove one", "Clear"])("persists %s across a new browser session", async (action) => {
    let dismissed = false
    const fetchMock = vi.fn((input: RequestInfo | URL, init?: RequestInit) => {
      const path = String(input)
      if (path.includes("whoami")) return response({ username: "reader" })
      if (path.endsWith("/dismiss") || init?.method === "DELETE") {
        dismissed = true
        return response({ status: "ok", changed: 1 })
      }
      return response({ notifications: dismissed ? [] : [{
        id: "server-1", title: "Persisted notice", message: "Synthetic",
        created_at: "2026-10-25T12:00:00Z", read: true, is_broadcast: true,
      }] })
    })
    vi.stubGlobal("fetch", fetchMock)
    const user = userEvent.setup()
    const first = render(<NotificationProvider><Probe /></NotificationProvider>)
    expect(await screen.findByText("Persisted notice")).toBeVisible()
    await user.click(screen.getByRole("button", { name: action }))
    await waitFor(() => expect(screen.queryByText("Persisted notice")).not.toBeInTheDocument())
    expect(dismissed).toBe(true)
    first.unmount()
    window.sessionStorage.clear()
    render(<NotificationProvider><Probe /></NotificationProvider>)
    await waitFor(() => expect(fetchMock.mock.calls.filter(([url]) => String(url).includes("whoami"))).toHaveLength(2))
    expect(screen.queryByText("Persisted notice")).not.toBeInTheDocument()
  })

  it("retains a toast as a read inbox item when closed", async () => {
    vi.stubGlobal("fetch", vi.fn((input: RequestInfo | URL) => response(
      String(input).includes("whoami") ? { username: "reader" } : { notifications: [] }
    )))
    const user = userEvent.setup()
    render(<NotificationProvider><Probe title="Retained warning" /></NotificationProvider>)
    await waitFor(() => expect(fetch).toHaveBeenCalledTimes(2))
    await user.click(screen.getByRole("button", { name: "Push" }))
    await user.click(screen.getByRole("button", { name: "Dismiss notification" }))
    expect(screen.getAllByText("Retained warning")).toHaveLength(1)
    expect(screen.getByLabelText("Unread count")).toHaveTextContent("0")
    await user.click(screen.getByRole("button", { name: "Clear" }))
    expect(screen.queryByText("Retained warning")).not.toBeInTheDocument()
  })

  it("rejects notification context use outside its provider", () => {
    const error = vi.spyOn(console, "error").mockImplementation(() => undefined)
    expect(() => render(<Probe />)).toThrow("useNotifications must be used inside NotificationProvider")
    error.mockRestore()
  })
})
