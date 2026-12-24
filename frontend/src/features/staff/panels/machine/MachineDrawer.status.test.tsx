import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../../../lib/api/errors";
import { MachineDrawer } from "./MachineDrawer";

// UI-EDIT-A 1.0.0 (decision 1121; UX-B test gap): the drawer's quick status edit in every machine status.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../../../lib/api")>("../../../../lib/api"), staffRequest: request }));
vi.mock("./MachineGlance", () => ({ MachineGlance: () => null }));
vi.mock("./OverviewTab", () => ({ OverviewTab: () => null }));
vi.mock("./DowntimePanel", () => ({ LockoutBadge: () => null }));

const machine = (status: string, can_operate = true) => ({ id: 5, name: "Laser", status, is_active: true, can_operate, can_edit: can_operate,
  machine_type: { id: 1, name: "Laser cutter" }, usage_hours: "3", image_url: "" });
let client: QueryClient;
function mount(status: string, canOperate = true, active = true) {
  request.mockImplementation((path: string, init?: { method?: string }) => {
    if (init?.method === "POST") return Promise.resolve(machine("running"));
    if (path === "/admin/machines/5") return Promise.resolve({ ...machine(status, canOperate), is_active: active, can_delegate: true });
    return Promise.resolve([]);
  });
  return render(<QueryClientProvider client={client}><MemoryRouter>
    <MachineDrawer machineId={5} makerspaceId={7} canManageMachines={canOperate} maintenanceEnabled={false} onClose={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
}
beforeEach(() => { request.mockReset(); client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); });

describe("machine quick status edit by state", () => {
  it("an idle machine offers Mark running and refreshes the fleet after the change", async () => {
    const invalidate = vi.spyOn(client, "invalidateQueries");
    mount("idle");
    fireEvent.click(await screen.findByRole("button", { name: "Mark running" }));
    await waitFor(() => expect(request).toHaveBeenCalledWith("/admin/machines/5/set-status", expect.objectContaining({ method: "POST", body: JSON.stringify({ status: "running" }) })));
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });

  it("a running machine offers Mark idle", async () => {
    mount("running");
    expect(await screen.findByRole("button", { name: "Mark idle" })).toBeInTheDocument();
  });

  it.each(["maintenance", "offline"])("a machine in %s offers no quick toggle (it leaves that state through its own flow)", async (status) => {
    mount(status);
    expect((await screen.findAllByText("Laser")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: /^Mark (running|idle)$/ })).not.toBeInTheDocument();
  });

  it("a viewer who cannot operate the machine gets no status control", async () => {
    mount("idle", false);
    expect((await screen.findAllByText("Laser")).length).toBeGreaterThan(0);
    expect(screen.queryByRole("button", { name: "Mark running" })).not.toBeInTheDocument();
  });

  it("keeps mutation controls hidden on each retired-machine tab even with write capabilities", async () => {
    mount("offline", true, false);
    for (const name of ["Operators", "Consumables", "Usage", "Documents", "Errors"]) {
      fireEvent.click(await screen.findByRole("tab", { name }));
      const notice = screen.getByText("Reactivate this machine on the Overview tab to make changes.");
      expect(notice).toBeVisible();
      expect(notice.parentElement?.querySelector('button[type="submit"]')).toBeNull();
    }
  });

  it("shows a refused change as an alert", async () => {
    mount("idle");
    request.mockImplementation((_path: string, init?: { method?: string }) => init?.method === "POST"
      ? Promise.reject(new StructuredApiError(409, { code: "maintenance_status_conflict", detail: "Only a machine in maintenance can be set to idle." }))
      : Promise.resolve(machine("idle")));
    fireEvent.click(await screen.findByRole("button", { name: "Mark running" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Only a machine in maintenance can be set to idle.");
  });
});
