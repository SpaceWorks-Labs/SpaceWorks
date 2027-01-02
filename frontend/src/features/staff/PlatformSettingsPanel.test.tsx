import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { Route, Routes, useLocation } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { guardedRouter } from "../../test/guardedRouter";
import { PlatformSettingsPanel } from "./PlatformSettingsPanel";

vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../lib/api")>()), staffRequest: vi.fn(() => new Promise(() => {})), publicV1Request: vi.fn(async () => ({})) }));

function Where() {
  const location = useLocation();
  return <p data-testid="where">{location.pathname + location.search + location.hash}</p>;
}

function renderPanel(url: string, platformHosting = false, unavailableApps: string[] = []) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<QueryClientProvider client={client}>{guardedRouter(
    <Routes><Route path="/admin/platform" element={<PlatformSettingsPanel platformHosting={platformHosting} unavailableApps={unavailableApps} />} />
      <Route path="*" element={<Where />} /></Routes>, [url]).ui}</QueryClientProvider>);
}

describe("PlatformSettingsPanel", () => {
  it("keeps the deployment-wide configuration tabs", () => {
    renderPanel("/admin/platform");
    for (const name of ["Email", "Sign-in providers", "Single sign-on", "Messaging providers", "Mobile apps", "Chat templates", "Version & deployment"]) {
      expect(screen.getAllByText(name).length).toBeGreaterThan(0);
    }
    expect(screen.queryByText("Stripe Connect")).not.toBeInTheDocument();
    // Accounts, IP access, audit, drills and moves moved to their own platform pages.
    for (const name of ["Accounts", "IP access", "Restore drills", "Self-host moves"]) expect(screen.queryByText(name)).not.toBeInTheDocument();
  });

  it("shows Stripe Connect only on a hosted platform", () => {
    renderPanel("/admin/platform", true);
    expect(screen.getAllByText("Stripe Connect").length).toBeGreaterThan(0);
  });

  it.each(["payments_rail", "payments"])("hides Stripe when %s is unavailable on a hosted platform", (app) => {
    renderPanel("/admin/platform?section=stripe", true, [app]);
    expect(screen.queryByRole("link", { name: "Stripe Connect" })).not.toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "Stripe Connect" })).not.toBeInTheDocument();
  });

  // Decision 255: the same groups as a space's settings, with a search over each page's help.
  it("groups the platform pages like a space's settings and keeps each ?section= link", () => {
    renderPanel("/admin/platform?section=email");
    const nav = within(screen.getByRole("navigation", { name: "Settings pages" }));
    expect(nav.getAllByRole("list").map(list => list.getAttribute("aria-label"))).toEqual(["Overview", "Spaces", "People & roles", "Messaging & notifications", "Integrations & analytics", "Limits & hosting", "Data & recovery", "Security & audit"]);
    expect(nav.getByRole("link", { name: "Email" })).toHaveAttribute("aria-current", "page");
    expect(screen.getByRole("heading", { name: "Email" })).toBeInTheDocument();
    expect(nav.getByRole("link", { name: /Data & recovery.*opens its own page/ })).toHaveAttribute("href", expect.stringContaining("/admin/platform-data"));
    // Decision 285: Money (Stripe Connect) only exists on a hosted platform, and groups with no platform-wide setting are omitted.
    expect(nav.queryByRole("list", { name: "Money" })).not.toBeInTheDocument();
    expect(nav.queryByRole("list", { name: "Inventory" })).not.toBeInTheDocument();
  });

  it("adds the Money group on a hosted platform", () => {
    renderPanel("/admin/platform", true);
    const nav = within(screen.getByRole("navigation", { name: "Settings pages" }));
    expect(nav.getByRole("list", { name: "Money" })).toBeInTheDocument();
  });

  it("omits hosting plans and invoices from the menu and search on a self-hosted platform", () => {
    renderPanel("/admin/platform");
    const nav = within(screen.getByRole("navigation", { name: "Settings pages" }));
    expect(nav.queryByRole("link", { name: /hosting plans/i })).toBeNull();
    expect(nav.queryByRole("link", { name: /hosting invoices/i })).toBeNull();
    fireEvent.change(nav.getByRole("searchbox", { name: "Search settings" }), { target: { value: "hosting invoices" } });
    expect(nav.queryByRole("link", { name: /hosting invoices/i })).toBeNull();
  });

  it("filters the menu by title and help text", () => {
    renderPanel("/admin/platform");
    const nav = within(screen.getByRole("navigation", { name: "Settings pages" }));
    fireEvent.change(nav.getByRole("searchbox", { name: "Search settings" }), { target: { value: "whatsapp" } });
    expect(nav.getAllByRole("link").map(link => link.textContent)).toEqual(["Messaging providers"]);
    fireEvent.change(nav.getByRole("searchbox", { name: "Search settings" }), { target: { value: "zzzz" } });
    expect(nav.getByText("No settings match. Try another word.")).toBeInTheDocument();
  });

  it.each([
    ["accounts", "/admin/platform-access?section=accounts"],
    ["ip-access", "/admin/platform-security?section=ip-access"],
    ["audit", "/admin/platform-security?section=audit"],
    ["restore-drills", "/admin/platform-data?section=restore-drills"],
    ["selfhost-moves", "/admin/platform-data?section=selfhost-moves"],
    ["requests", "/admin/platform-spaces"],
  ])("sends an old ?section=%s link to its new page", (section, target) => {
    renderPanel(`/admin/platform?section=${section}`);
    expect(screen.getByTestId("where").textContent).toContain(target);
  });
});

it("asks before any link leaves unsaved platform settings (screens-01b F7)", async () => {
  const { staffRequest } = await import("../../lib/api");
  vi.mocked(staffRequest).mockResolvedValue({ stripe_publishable_key_set: false, stripe_secret_key_set: false, stripe_webhook_secret_set: false,
    stripe_connect_client_id: "", application_fee_bps: 0 } as never);
  renderPanel("/admin/platform?section=stripe", true);
  const fee = await screen.findByRole("spinbutton", { name: "Application fee (basis points, 100 = 1%)" });
  fireEvent.change(fee, { target: { value: "50" } });
  const nav = within(screen.getByRole("navigation", { name: "Settings pages" }));
  fireEvent.click(nav.getByRole("link", { name: "Email" }));
  fireEvent.click(within(await screen.findByRole("dialog", { name: "Leave without saving?" })).getByRole("button", { name: "Keep editing" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(screen.getByRole("spinbutton", { name: "Application fee (basis points, 100 = 1%)" })).toHaveValue(50);
  fireEvent.click(nav.getByRole("link", { name: /Data & recovery.*opens its own page/ }));
  fireEvent.click(within(await screen.findByRole("dialog", { name: "Leave without saving?" })).getByRole("button", { name: "Leave page" }));
  expect(await screen.findByTestId("where")).toHaveTextContent("/admin/platform-data");
});
