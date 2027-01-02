import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Makerspace } from "./panels/shared";
import { CommandPalette } from "./CommandPalette";
import { SettingsHub } from "./SettingsHub";
import { StaffListContext } from "./StaffListContext";
import { useSettingDeepLink } from "./settingsDeepLink";
import { getStaffAccess } from "./staffAccess";
import { expandActions } from "../../test/rbacActionFamilies";

const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest: request, memberRequest: vi.fn(), getAccessToken: () => null }));

// Decision 1093: settings are found from the staff-wide Ctrl/Cmd-K search, per role, from the one catalog.
const SPACE = { enabled_modules: ["notifications", "membership", "events", "bookings", "machines"],
  enabled_features: ["loans.enabled", "charges.pricing"] };
const SPACE_MANAGER = expandActions(["manage_makerspace", "view_inventory", "edit_inventory", "manage_machines", "manage_events",
  "manage_bookings", "manage_members", "view_audit"]);
const INVENTORY_MANAGER = ["accept_request", "assign_box", "edit_inventory", "issue_direct_loan", "issue_request", "manage_qr",
  "reject_request", "return_request", "upload_evidence", "view_audit", "view_inventory"];
const HANDOVER = ["assign_box", "collect_service_request", "issue_direct_loan", "issue_request", "return_request", "upload_evidence", "view_inventory"];

function Where() { const location = useLocation(); return <output data-testid="path">{location.pathname}{location.search}{location.hash}</output>; }

function palette(actions: readonly string[], isSuperadmin = false) {
  const allowedTabs = getStaffAccess(actions, isSuperadmin, false).allowedTabs;
  render(<MemoryRouter initialEntries={["/m/lab/admin/dashboard"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <CommandPalette makerspaceId={7} makerspaceSlug="lab" allowedTabs={allowedTabs} actions={actions} isSuperadmin={isSuperadmin}
      ownerName="m" guestOnly={false} singleTenantLocked={false} space={SPACE} open onOpenChange={() => {}} /><Where />
  </QueryClientProvider></MemoryRouter>);
  return screen.getByRole("combobox");
}
const settingOptions = () => screen.queryAllByRole("option").map(option => option.textContent ?? "").filter(text => text.startsWith("Settings: "));

beforeEach(() => { request.mockReset(); request.mockResolvedValue({ results: [] }); });

describe("settings in the staff-wide search (decision 1093)", () => {
  it("finds a Space Manager's setting by a synonym and lands on its Settings page", async () => {
    const input = palette(SPACE_MANAGER);
    fireEvent.change(input, { target: { value: "whatsapp" } });
    const option = screen.getByRole("option", { name: /Settings: Chat alerts/ });
    expect(within(option).getByText(/Email, Telegram, Slack/)).toBeInTheDocument();
    fireEvent.click(option);
    expect(screen.getByTestId("path")).toHaveTextContent("/m/lab/admin/settings/channels");
  });

  it("lands on the exact field with the keyboard: arrows, then Enter", () => {
    const input = palette(SPACE_MANAGER);
    fireEvent.change(input, { target: { value: "time zone" } });
    const options = screen.getAllByRole("option");
    const index = options.findIndex(option => option.textContent?.startsWith("Settings: Time zone"));
    expect(index).toBeGreaterThanOrEqual(0);
    for (let step = 0; step < index; step += 1) fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(options[index]).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByTestId("path")).toHaveTextContent("/m/lab/admin/settings/general#profile-timezone");
  });

  it("opens an area's settings dialog for the Inventory Manager, and never printing, staff or space settings", () => {
    const input = palette(INVENTORY_MANAGER);
    fireEvent.change(input, { target: { value: "loan" } });
    expect(settingOptions()).toEqual([expect.stringMatching(/^Settings: Inventory settings/)]);
    for (const term of ["staff", "printing", "logo", "currency", "whatsapp"]) {
      fireEvent.change(input, { target: { value: term } });
      expect(settingOptions(), term).toEqual([]);
    }
    fireEvent.change(input, { target: { value: "loan days" } });
    fireEvent.keyDown(input, { key: "End" });
    fireEvent.keyDown(input, { key: "Enter" });
    expect(screen.getByTestId("path")).toHaveTextContent("/m/lab/admin/inventory?settings=open");
  });

  it("offers a handover-only role no settings at all", () => {
    const input = palette(HANDOVER);
    for (const term of ["settings", "loan", "staff", "email", "inventory"]) {
      fireEvent.change(input, { target: { value: term } });
      expect(settingOptions(), term).toEqual([]);
    }
  });

  it("offers a custom events role exactly its area", () => {
    const input = palette(["manage_events"]);
    fireEvent.change(input, { target: { value: "event" } });
    expect(settingOptions().map(text => text.startsWith("Settings: Event settings"))).toEqual([true]);
    fireEvent.change(input, { target: { value: "email templates" } });
    expect(settingOptions().map(text => text.startsWith("Settings: Email templates"))).toEqual([true]);
    for (const term of ["booking", "inventory", "staff", "pricing", "logo"]) {
      fireEvent.change(input, { target: { value: term } });
      expect(settingOptions(), term).toEqual([]);
    }
  });

  it("gives the superadmin platform settings, such as login methods and Clerk", () => {
    const input = palette(expandActions(SPACE_MANAGER), true);
    fireEvent.change(input, { target: { value: "clerk" } });
    fireEvent.click(screen.getByRole("option", { name: /Settings: Sign-in providers and methods/ }));
    expect(screen.getByTestId("path")).toHaveTextContent("/admin/platform?section=sign-in");
  });

  it("says when nothing matches, and wraps long text at phone width", () => {
    const input = palette(SPACE_MANAGER);
    fireEvent.change(input, { target: { value: "zzzzqq" } });
    expect(screen.getByText("No matching commands or results.")).toBeInTheDocument();
    fireEvent.change(input, { target: { value: "evidence" } });
    expect(screen.getByRole("option", { name: /Settings: Privacy & evidence/ })).toHaveClass("min-w-0", "break-words");
  });
});

describe("the Settings page search follows the actor's actions too", () => {
  const space = { id: 4, name: "Lab", slug: "lab", enabled_modules: [], enabled_features: [] } as unknown as Makerspace;
  function hub(actions: readonly string[]) {
    render(<StaffListContext.Provider value={{ ownerName: "m", canShare: true, actions, isSuperadmin: false }}>
      <QueryClientProvider client={new QueryClient()}><MemoryRouter>
        <SettingsHub makerspace={space} sectionIds={["general"]} allowedTabs={["users", "inventory", "stocktake"]} tabHref={tab => `/m/lab/admin/${tab}`}
          sectionHref={section => `/m/lab/admin/settings/${section}`} />
      </MemoryRouter></QueryClientProvider></StaffListContext.Provider>);
  }

  it("hides an area's settings the actor cannot change even though the tab is open", () => {
    // manage_makerspace + view_inventory: the Inventory tab opens, but its settings dialog needs edit_inventory.
    hub(["manage_makerspace", "view_inventory"]);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search settings" }), { target: { value: "inventory" } });
    expect(screen.queryByRole("link", { name: /Inventory settings/ })).toBeNull();
    expect(screen.queryByRole("link", { name: /Stocktake/ })).toBeNull();
  });

  it("links a field result to its section with the field's anchor", () => {
    hub(["manage_makerspace", "edit_inventory", "view_inventory"]);
    fireEvent.change(screen.getByRole("searchbox", { name: "Search settings" }), { target: { value: "currency" } });
    expect(screen.getByRole("link", { name: /Default currency/ })).toHaveAttribute("href", "/m/lab/admin/settings/general#profile-currency");
    fireEvent.change(screen.getByRole("searchbox", { name: "Search settings" }), { target: { value: "loan" } });
    expect(screen.getByRole("link", { name: /Inventory settings/ })).toHaveAttribute("href", "/m/lab/admin/inventory?settings=open");
  });
});

describe("arriving on a deep-linked setting", () => {
  function Page({ heading = false }: { heading?: boolean }) {
    useSettingDeepLink();
    return heading ? <h3 id="space-colours">Colours</h3> : <label>Time zone<select id="profile-timezone"><option>UTC</option></select></label>;
  }

  it("focuses the field once it renders", async () => {
    render(<MemoryRouter initialEntries={["/m/lab/admin/settings/general#profile-timezone"]}><Routes><Route path="*" element={<Page />} /></Routes></MemoryRouter>);
    await waitFor(() => expect(screen.getByRole("combobox", { name: "Time zone" })).toHaveFocus());
  });

  it("highlights and focuses something that cannot normally take focus", async () => {
    render(<MemoryRouter initialEntries={["/m/lab/admin/settings/branding#space-colours"]}><Routes><Route path="*" element={<Page heading />} /></Routes></MemoryRouter>);
    const heading = screen.getByRole("heading", { name: "Colours" });
    await waitFor(() => expect(heading).toHaveFocus());
    expect(heading).toHaveAttribute("tabindex", "-1");
    expect(heading).toHaveClass("outline-focus");
  });
});

describe("the superadmin's search before choosing a space (decision 1100)", () => {
  it("finds platform settings and pages, and runs no record search without a space", () => {
    const allowedTabs = getStaffAccess([], true, false).allowedTabs;
    render(<MemoryRouter initialEntries={["/admin/platform-dashboard"]}><QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <CommandPalette makerspaceId={0} makerspaceSlug="" allowedTabs={allowedTabs} actions={[]} isSuperadmin recordSearch={false}
        ownerName="root" guestOnly={false} singleTenantLocked={false} open onOpenChange={() => {}} /><Where />
    </QueryClientProvider></MemoryRouter>);
    const input = screen.getByRole("combobox");
    fireEvent.change(input, { target: { value: "clerk" } });
    fireEvent.click(screen.getByRole("option", { name: /Settings: Sign-in providers and methods/ }));
    expect(screen.getByTestId("path")).toHaveTextContent("/admin/platform?section=sign-in");
    expect(request).not.toHaveBeenCalled();
  });

  it("offers no space settings there (they need a chosen space)", () => {
    const allowedTabs = getStaffAccess([], true, false).allowedTabs;
    render(<MemoryRouter><QueryClientProvider client={new QueryClient()}>
      <CommandPalette makerspaceId={0} makerspaceSlug="" allowedTabs={allowedTabs} actions={[]} isSuperadmin recordSearch={false}
        ownerName="root" guestOnly={false} singleTenantLocked={false} open onOpenChange={() => {}} />
    </QueryClientProvider></MemoryRouter>);
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "time zone" } });
    expect(settingOptions()).toEqual([]);
  });
});
