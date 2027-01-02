import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ComponentProps } from "react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { MachineType } from "../machinesApi";
import { StaffTabContent } from "../StaffTabContent";
import { MachinesPanel } from "./MachinesPanel";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...await original<typeof import("../../../lib/api")>(), staffRequest }));
vi.mock("../allowances/AreaAllowances", () => ({ AreaAllowances: () => null }));
vi.mock("../memberActivity/ConsoleMemberActivity", () => ({ ConsoleMemberActivity: () => null }));
vi.mock("./MachineTypesPanel", () => ({ MachineTypesPanel: ({ visible }: { visible: boolean }) => visible ? <p>Type configuration</p> : null }));
vi.mock("./machine/MachineDrawer", () => ({ MachineDrawer: () => null }));

const laser: MachineType = {
  id: 1, slug: "laser", name: "Laser cutters", icon: "", is_builtin: false,
  managing_action: "manage_machines", makerspace: 1, can_create_machine: true,
  capability_config: { metering_unit: "length", requires_booking: false },
};
const lathe: MachineType = { ...laser, id: 2, slug: "lathe", name: "Lathes" };

function Probe() { const location = useLocation(); return <output data-testid="location">{location.pathname}{location.search}</output>; }

function mount(route: string, types: MachineType[] = [laser, lathe], staff?: ComponentProps<typeof StaffTabContent>) {
  staffRequest.mockImplementation(async (path: string) => {
    if (path.endsWith("/machine-types")) return types;
    if (path.endsWith("/machines")) return { count: 0, next: null, results: [] };
    return [];
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(<MemoryRouter initialEntries={[route]}><QueryClientProvider client={client}>
    {staff ? <StaffTabContent {...staff} /> : <MachinesPanel makerspaceId={1} canManage canConfigureMachineTypes
      maintenanceEnabled={false} machineServiceEnabled={false} printingEnabled={false} delegatedRecipientRulesEnabled={false} />}
    <Probe />
  </QueryClientProvider></MemoryRouter>);
}

beforeEach(() => { staffRequest.mockReset(); });

function staffWithDevices(devicesOn: boolean): ComponentProps<typeof StaffTabContent> {
  const actions = ["manage_machines", "manage_devices"];
  return {
    activeTab: "machines",
    activeMakerspace: { id: 1, name: "Lab", slug: "lab", public_code: "LAB", telegram_group_chat_id: "", frontend_domain: null,
      hidden_from_central_directory: false, enabled_modules: ["machines", "machine_service", ...(devicesOn ? ["devices"] : [])],
      enabled_features: ["machines.integrations"] },
    guestOnly: false, printingOnly: false, isMachineOnly: false,
    canManageMachines: true, canConfigureMachineTypes: true, canManageMakerspace: false,
    canChooseToBuyKind: false, canEditInventory: false, canIssueDirectLoan: false, canCollectServiceRequests: false,
    canUseToBuy: false, canManageQr: false, canUseMemberCards: false, canManageEvents: false,
    canManageBookings: false, canSeeHardware: false, canSeePrinting: false, canViewAudit: false,
    makerspaces: [], isSuperadmin: false, onAuthRefresh: vi.fn(),
    currentUser: {
      username: "ada", email_verified: true, role: "member", is_superuser: false, must_change_password: false,
      makerspaces: [{ id: 1, slug: "lab", role: "machine_manager", role_id: 1, role_ids: [1],
        role_slugs: ["machine_manager"], role_names: ["Machine Manager"], role_name: "Machine Manager", role_slug: "machine_manager",
        source: "membership", actions, can_configure_machine_types: true, is_machine_only: false,
        can_refer: false, can_verify: false, verified_at: null, referrals_enabled: false }],
    },
  };
}

it("shows the machine Device adapters console only while devices is on", { timeout: 20_000 }, async () => {
  const off = mount("/admin/machines?view=adapters", undefined, staffWithDevices(false));
  await screen.findByText("Laser cutters");
  expect(screen.queryByRole("heading", { name: "Device adapters" })).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Views" }));
  expect(screen.queryByRole("menuitem", { name: "Device adapters" })).toBeNull();
  off.unmount();

  mount("/admin/machines", undefined, staffWithDevices(true));
  await screen.findByText("Laser cutters");
  fireEvent.click(screen.getByRole("button", { name: "Views" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: "Device adapters" }));
  // The view is loaded on demand, which may take longer than a second on a busy machine.
  expect(await screen.findByRole("heading", { name: "Device adapters" }, { timeout: 10_000 })).toBeVisible();
});

it.each(["Printer connections", "Printer agent"])("shows %s in machine type Settings only while devices is on", async label => {
  const route = "/admin/machines/1-laser/settings";
  const off = mount(route, undefined, staffWithDevices(false));
  const settings = await screen.findByRole("link", { name: "Settings" });
  expect(settings).toHaveAttribute("aria-current", "page");
  expect(screen.queryByRole("region", { name: label })).toBeNull();
  off.unmount();

  mount(route, undefined, staffWithDevices(true));
  expect(await screen.findByRole("region", { name: label })).toBeVisible();
});

describe("machine-type views are routed subpaths (1.0.0 row 14)", () => {
  it("links each type tab to its own path and opens Settings by URL", async () => {
    mount("/admin/machines/1-laser");
    const settings = await screen.findByRole("link", { name: "Settings" });
    expect(settings).toHaveAttribute("href", "/admin/machines/1-laser/settings");
    expect(screen.getByRole("link", { name: /^Machines/ })).toHaveAttribute("href", "/admin/machines/1-laser");
    fireEvent.click(settings);
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/admin/machines/1-laser/settings"));
    expect(screen.getByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  });

  it("deep-links straight into a type's Settings view", async () => {
    mount("/admin/machines/1-laser/settings");
    expect(await screen.findByRole("link", { name: "Settings" })).toHaveAttribute("aria-current", "page");
  });

  it("redirects an old ?view=settings link to the routed path, keeping other parameters", async () => {
    mount("/admin/machines/1-laser?view=settings&machine=4");
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent("/admin/machines/1-laser/settings?machine=4"));
  });

  it("routes a sole type shown inline at the index without a type segment", async () => {
    mount("/admin/machines?view=settings", [laser]);
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(/^\/admin\/machines\/settings$/));
    expect(await screen.findByText("Type configuration")).toBeInTheDocument();
  });

  it("falls back to the machines view for an unknown view segment", async () => {
    mount("/admin/machines/1-laser/whatever");
    expect(await screen.findByRole("link", { name: /^Machines/ })).toHaveAttribute("aria-current", "page");
  });
});
