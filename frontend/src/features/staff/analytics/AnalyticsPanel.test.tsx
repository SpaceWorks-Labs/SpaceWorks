import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getStaffAccess } from "../staffAccess";
import { filterTabsByEnabledModules } from "../staffTabs";
import { AnalyticsPanel } from "./AnalyticsPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, staffRequest };
});

const summary = (overrides = {}) => ({
  available: true, reason: "", views_version: 1, configured: true, can_manage: false,
  dashboards: [{ id: 4, title: "Loans" }, { id: 5, title: "Machines" }], ...overrides,
});
const connection = {
  ...summary(), metabase_url: "https://mb.example.org", embed_secret_set: true, show_member_details: false,
  login: { role: "", exists: false, created_at: null, rotated_at: null },
  database: { host: "db", port: 5432, database: "makerspace_manager", schema: "spaceworks_analytics" },
};

function renderPanel(scope: Parameters<typeof AnalyticsPanel>[0]["scope"] = { kind: "space", makerspaceId: 7 }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}><AnalyticsPanel scope={scope} /></QueryClientProvider>);
}

describe("AnalyticsPanel", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("embeds the signed URL of the first listed dashboard and switches dashboards", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path === "/admin/makerspaces/7/metabase") return summary();
      if (path.endsWith("/dashboards/4/embed")) return { url: "https://mb.example.org/embed/dashboard/a.b.c#x", expires_at: "2026-11-05T00:10:00Z" };
      if (path.endsWith("/dashboards/5/embed")) return { url: "https://mb.example.org/embed/dashboard/d.e.f#x", expires_at: "2026-11-05T00:10:00Z" };
      throw new Error(path);
    });
    renderPanel();
    const frame = await screen.findByTitle("Loans");
    expect(frame.getAttribute("src")).toContain("/embed/dashboard/a.b.c");
    // aud-a11y F4: dashboard choice is a pressed toggle, not a tab with no tab keys or panel.
    expect(screen.queryAllByRole("tab")).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Machines", pressed: false }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Machines" })).toHaveAttribute("aria-pressed", "true"));
    await waitFor(() => expect(screen.getByTitle("Machines").getAttribute("src")).toContain("d.e.f"));
    expect(screen.queryByRole("button", { name: "Connection settings" })).toBeNull();
  });

  it("tells a viewer to ask the Space Manager when nothing is connected", async () => {
    staffRequest.mockResolvedValue(summary({ configured: false, dashboards: [] }));
    renderPanel();
    expect(await screen.findByText(/Ask your Space Manager to connect Metabase/)).toBeTruthy();
  });
  it("names analytics views that the connection reports as failed", async () => {
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/connection")
      ? { ...connection, views_failed: ["refund_cases"] }
      : summary({ can_manage: true, configured: false, dashboards: [] }));
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Connection settings" }));
    const warning = await screen.findByText("Some analytics views could not be rebuilt.");
    const alert = warning.closest('[role="alert"]');
    expect(alert).toBeVisible();
    expect(alert).toHaveTextContent("refund_cases");
  });

  it("shows the password once after creating the login, and never the embed secret", async () => {
    staffRequest.mockImplementation(async (path: string, options?: RequestInit) => {
      if (path === "/admin/makerspaces/7/metabase") return summary({ can_manage: true, configured: false, dashboards: [] });
      if (path.endsWith("/connection")) return connection;
      if (path.endsWith("/login") && options?.method === "POST") {
        return { role: "sw_an_abcd1234_s7_a1b2c3", password: "once-only-password", host: "db", port: 5432, database: "m", schema: "spaceworks_analytics" };
      }
      throw new Error(path);
    });
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Connection settings" }));
    fireEvent.click(await screen.findByRole("button", { name: "Create login" }));
    expect(await screen.findByText(/once-only-password/)).toBeTruthy();
    expect(screen.queryByDisplayValue(/s{20,}/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    expect(screen.queryByText(/once-only-password/)).toBeNull();
  });

  it("explains a hosting that cannot create logins", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path === "/admin/makerspaces/7/metabase") return summary({ can_manage: true });
      if (path.endsWith("/connection")) return { ...connection, available: false, reason: "not_available_on_hosting" };
      if (path.includes("/embed")) return { url: "https://mb.example.org/embed/dashboard/a.b.c", expires_at: "2026-11-05T00:10:00Z" };
      throw new Error(path);
    });
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: "Connection settings" }));
    expect(await screen.findByText(/Not available on this hosting/)).toBeTruthy();
  });

  it("uses the platform routes for the platform scope", async () => {
    staffRequest.mockResolvedValue(summary({ configured: false, dashboards: [] }));
    renderPanel({ kind: "platform" });
    await screen.findByText("Platform analytics");
    expect(staffRequest).toHaveBeenCalledWith("/admin/platform/metabase");
  });
});

describe("analytics tab gating", () => {
  const space = { enabled_modules: ["analytics"], enabled_features: [], unavailable_apps: [] };

  it("needs view_analytics (or manage_makerspace) and the analytics module", () => {
    expect(getStaffAccess(["view_analytics"], false, false).allowedTabs).toContain("analytics");
    expect(getStaffAccess(["view_inventory"], false, false).allowedTabs).not.toContain("analytics");
    const allowed = getStaffAccess(["manage_makerspace"], false, false).allowedTabs;
    expect(filterTabsByEnabledModules(allowed, space as never)).toContain("analytics");
    expect(filterTabsByEnabledModules(allowed, { ...space, enabled_modules: [] } as never)).not.toContain("analytics");
  });

  it("keeps the platform analytics tab for the superadmin on the central console", () => {
    expect(getStaffAccess([], true, false).allowedTabs).toContain("platform-analytics");
    expect(getStaffAccess([], true, true).allowedTabs).not.toContain("platform-analytics");
    expect(getStaffAccess(["manage_makerspace"], false, false).allowedTabs).not.toContain("platform-analytics");
  });

  it("keeps a typed Metabase address when the connection is refetched, and names a dashboard row without its number (screens-04 F9, F27)", async () => {
    let title = "Loans";
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/connection")
      ? { ...connection, dashboards: [{ id: 4, title }] } : summary({ can_manage: true, configured: false, dashboards: [] }));
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<QueryClientProvider client={client}><AnalyticsPanel scope={{ kind: "space", makerspaceId: 7 }} /></QueryClientProvider>);
    fireEvent.click(await screen.findByRole("button", { name: "Connection settings" }));
    fireEvent.change(await screen.findByLabelText("Metabase site URL"), { target: { value: "https://new.example.org" } });
    title = "Loans 2";
    await act(async () => { await client.invalidateQueries(); });
    await waitFor(() => expect(screen.getByLabelText("Dashboard 1 title")).toHaveValue("Loans 2"));
    expect(screen.getByLabelText("Metabase site URL")).toHaveValue("https://new.example.org");
    fireEvent.click(screen.getByRole("button", { name: "Add dashboard" }));
    fireEvent.change(screen.getByLabelText("Dashboard 2 title"), { target: { value: "Machines" } });
    fireEvent.click(screen.getByRole("button", { name: "Save connection" }));
    expect(screen.getByText(/Give every dashboard its number/)).toHaveAttribute("role", "alert");
    expect(screen.getByLabelText("Dashboard 2 number")).toHaveAccessibleDescription(/Give every dashboard its number/);
    expect(staffRequest.mock.calls.filter(([, init]) => init?.method)).toEqual([]);
  });

  it("never reloads an open dashboard by itself; it offers a reload once the address has expired (screens-04 F27)", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      let count = 0;
      staffRequest.mockImplementation(async (path: string) => path.endsWith("/embed")
        ? { url: `https://mb.example.org/embed/dashboard/${++count}`, expires_at: new Date(Date.now() + 600_000).toISOString() } : summary());
      renderPanel();
      const frame = await screen.findByTitle("Loans");
      await act(async () => { await vi.advanceTimersByTimeAsync(9 * 60_000); });
      expect(frame).toHaveAttribute("src", "https://mb.example.org/embed/dashboard/1");
      expect(screen.queryByRole("button", { name: "Reload dashboard" })).toBeNull();
      await act(async () => { await vi.advanceTimersByTimeAsync(2 * 60_000); });
      expect(count).toBe(1);
      fireEvent.click(screen.getByRole("button", { name: "Reload dashboard" }));
      await waitFor(() => expect(screen.getByTitle("Loans")).toHaveAttribute("src", "https://mb.example.org/embed/dashboard/2"));
    } finally { vi.useRealTimers(); }
  });
});

describe("AnalyticsPanel for staff limited to a unit", () => {
  it("says why no dashboard opens and asks for none", async () => {
    staffRequest.mockReset();
    staffRequest.mockImplementation(async (path: string) => {
      if (path === "/admin/makerspaces/7/metabase") return summary({ can_open: false });
      throw new Error(path);
    });
    renderPanel();
    expect(await screen.findByText(/staff limited to a unit cannot open them/)).toBeInTheDocument();
    expect(staffRequest.mock.calls.filter(([path]) => String(path).includes("/embed"))).toEqual([]);
  });
});
