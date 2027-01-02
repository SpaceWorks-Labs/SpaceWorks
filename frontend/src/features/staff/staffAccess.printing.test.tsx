/** Decision 1119(a): a role holding only `manage_printing` (the retired Print Manager's grant, still the built-in
 *  printer type's managing action) gets the Machines screen on its printers. The server lists those printers to a
 *  type manager (machines/access `can_see_machines`, tier 2) and the dashboard's print tiles link to that tab. The
 *  service queue inside keeps its manage_machines gate, because its endpoints check collect/manage authority. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Machine, MachineType } from "./machinesApi";
import { MachinesPanel } from "./panels/MachinesPanel";
import { getStaffAccess } from "./staffAccess";
import { filterTabsByEnabledModules } from "./staffTabs";
import { dashboardDestination } from "./panels/dashboardLinks";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
vi.mock("./panels/MachineTypesPanel", () => ({ MachineTypesPanel: () => null }));
vi.mock("./panels/machine/MachineDrawer", () => ({ MachineDrawer: () => null }));

const printerType: MachineType = {
  id: 2, slug: "3d_printer", name: "3D printers", icon: "", is_builtin: true,
  managing_action: "manage_printing", makerspace: null, can_create_machine: false,
  capability_config: { metering_unit: "weight", requires_booking: false },
};
const printer: Machine = {
  id: 7, makerspace: 1, machine_type: printerType, name: "Prusa One", location: "Lab", notes: "", status: "idle",
  firmware_version: "", camera_feed_url: "", image_url: null, warranty_status: "unknown", is_public: true, is_active: true,
  usage_hours: "0", can_operate: true, can_edit: true, can_delegate: false, can_retire: false, can_unretire: false,
  can_manage: true, created_at: "", updated_at: "",
};
const PRINTING = ["manage_printing"];
const ALL_MODULES = { enabled_modules: ["machines", "machine_service", "inventory", "procurement", "warranty", "reports"] };

beforeEach(() => { staffRequest.mockReset(); });

describe("a printing-only role (decision 1119(a))", () => {
  it("opens Machines, and the dashboard's print tiles land on a tab it holds", () => {
    const tabs = getStaffAccess(PRINTING, false, false).allowedTabs;
    expect(tabs).toContain("machines");
    for (const key of ["pending_prints", "active_prints", "prints_awaiting_collection"]) {
      expect(tabs).toContain(dashboardDestination(key)?.tab);
    }
  });

  it("keeps Machines while the machines module is on and loses it when the module is off", () => {
    const tabs = getStaffAccess(PRINTING, false, false).allowedTabs;
    expect(filterTabsByEnabledModules(tabs, ALL_MODULES, PRINTING)).toContain("machines");
    expect(filterTabsByEnabledModules(tabs, { enabled_modules: ["inventory"] }, PRINTING)).not.toContain("machines");
  });

  it("gains nothing of the machine manager's or another area's: no handover desk, inventory or settings", () => {
    const access = getStaffAccess(PRINTING, false, false);
    expect(access.canManageMachines).toBe(false);
    expect(access.canCollectServiceRequests).toBe(false);
    for (const tab of ["handover", "inventory", "requests", "settings", "users", "events", "bookings"]) {
      expect(access.allowedTabs).not.toContain(tab);
    }
  });

  it("sees its printers without a service queue its endpoints would refuse", async () => {
    staffRequest.mockImplementation(async (path: string) => {
      if (path.endsWith("/machine-types")) return [printerType];
      if (path.endsWith("/machines")) return { count: 1, next: null, results: [printer] };
      return [];
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(<MemoryRouter initialEntries={["/admin/machines"]}><QueryClientProvider client={client}>
      <MachinesPanel makerspaceId={1} canManage={false} canConfigureMachineTypes={false} maintenanceEnabled={false}
        machineServiceEnabled printingEnabled delegatedRecipientRulesEnabled={false} />
    </QueryClientProvider></MemoryRouter>);
    expect(await screen.findByText("Prusa One")).toBeVisible();
    expect(screen.queryByRole("link", { name: /^Service queue/ })).not.toBeInTheDocument();
    expect(staffRequest.mock.calls.map(([path]) => String(path)).filter(path => path.includes("machine-service/requests"))).toEqual([]);
  });
});
