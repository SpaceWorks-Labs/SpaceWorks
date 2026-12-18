import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { expect, it, vi } from "vitest";

import type { PrinterPool } from "../../../../generated/api";
import type { MachineType } from "../../machinesApi";
import { MachineTypePage } from "./MachineTypePage";
import { blankServiceDraft } from "./serviceDrafts";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest }));

vi.mock("../../eligibility/ItemEligibility", () => ({ ItemEligibility: () => null }));
vi.mock("./JobBoard", () => ({ JobBoard: () => null }));
vi.mock("./MachineServiceConsole", () => ({ MachineServiceConsole: () => null }));
vi.mock("./PrinterServiceConsole", () => ({ PrinterServiceConsole: () => null }));
vi.mock("../../pricing/PriceOverrideCard", () => ({ PriceOverrideCard: () => null }));

const kind: MachineType = {
  id: 1, name: "Laser", slug: "laser", icon: "", is_builtin: false, managing_action: "", makerspace: 1,
};
const shared: PrinterPool = {
  id: 1, machine_id: null, machine_type_id: kind.id, material: "Type stock", is_public: true,
  remaining_grams: "25", initial_grams: "50", is_active: true, created_at: "", updated_at: "",
};
const own: PrinterPool = { ...shared, id: 2, machine_id: 7, machine_type_id: null, material: "Machine stock" };
const pools = [shared, own];

function openConsumables(canCreateMachine: boolean) {
  return render(<QueryClientProvider client={new QueryClient()}>
    <MemoryRouter initialEntries={["/admin/machines/1-laser?view=consumables"]}>
      <MachineTypePage
        makerspaceId={1} canManage machineServiceEnabled printingEnabled={false}
        machineType={{ ...kind, can_create_machine: canCreateMachine }}
        allMachines={[]} visibleMachines={[]} typePools={pools} formPools={pools} existingPools={pools}
        machinesLoading={false} machinesFailed={false} onSelectMachine={vi.fn()}
        statusFilter="all" onStatusFilter={vi.fn()} draft={blankServiceDraft()} setDraft={vi.fn()}
      />
    </MemoryRouter>
  </QueryClientProvider>);
}

it("disables the Add machine dialog footer while the create is pending", async () => {
  staffRequest.mockReset().mockImplementation(() => new Promise(() => {}));
  openConsumables(true);
  fireEvent.click(screen.getByRole("button", { name: "Add machine" }));
  const dialog = within(await screen.findByRole("dialog", { name: "Add machine" }));
  fireEvent.change(dialog.getByLabelText("Name"), { target: { value: "Laser A" } });
  const add = dialog.getByRole("button", { name: "Add machine" });
  fireEvent.click(add);
  fireEvent.click(add);
  expect(add).toBeDisabled();
  await waitFor(() => expect(staffRequest.mock.calls.filter(([path, init]) =>
    path === "/admin/makerspace/1/machines" && init?.method === "POST")).toHaveLength(1));
});

it("keeps type stock visible to single-machine staff and leaves only their own pool editable", () => {
  const page = openConsumables(false);

  const typeStock = within(screen.getByText("Type stock").closest("article")!);
  const machineStock = within(screen.getByText("Machine stock").closest("article")!);
  expect(typeStock.getByRole("progressbar")).toBeVisible();
  expect(typeStock.queryByRole("button", { name: "Adjust stock" })).toBeNull();
  expect(typeStock.queryByRole("button", { name: /^Public:/ })).toBeNull();
  expect(machineStock.getByRole("button", { name: "Adjust stock" })).toBeVisible();
  expect(machineStock.getByRole("button", { name: /^Public:/ })).toBeVisible();
  expect(screen.queryByRole("heading", { name: "Create consumable pool" })).toBeNull();
  page.unmount();
  openConsumables(true);

  expect(screen.getAllByRole("button", { name: "Adjust stock" })).toHaveLength(2);
  expect(screen.getByRole("heading", { name: "Create consumable pool" })).toBeVisible();
});
