import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Machine, MachineType } from "../../machinesApi";
import { MachineServiceConsole } from "./MachineServiceConsole";
import { blankServiceDraft } from "./serviceDrafts";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../../../lib/api", () => ({ staffRequest }));

describe("MachineServiceConsole", () => {
  it("submits a staff-entered price for manual usage", async () => {
    staffRequest.mockReset().mockImplementation(async (path: string) => path.includes("usage-candidates")
      ? { count: 0, results: [] } : []);
    const machineType: MachineType = { id: 7, slug: "laser", name: "Laser", icon: "", is_builtin: false,
      managing_action: "manage_machines", makerspace: 1, capability_config: { metering_unit: "length", requires_booking: false } };
    const machine = { id: 12, name: "Laser A", machine_type: machineType } as Machine;
    function Console() {
      const [draft, setDraft] = useState(blankServiceDraft);
      return <MachineServiceConsole makerspaceId={1} canManage machineType={machineType} machines={[machine]}
        pools={[]} draft={draft} setDraft={setDraft} />;
    }
    render(<QueryClientProvider client={new QueryClient()}><Console /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("tab", { name: "Manual usage" }));
    fireEvent.click(screen.getByRole("button", { name: "Log usage" }));
    const dialog = within(screen.getByRole("dialog", { name: "Log usage" }));
    fireEvent.change(dialog.getByLabelText("Manual usage machine"), { target: { value: "12" } });
    fireEvent.change(dialog.getByLabelText("Manual usage minutes"), { target: { value: "30" } });
    fireEvent.change(dialog.getByLabelText("Price (optional)"), { target: { value: "120.00" } });
    fireEvent.click(dialog.getByRole("button", { name: "Log usage" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspaces/1/machine-service/typed-manual-usage",
      { method: "POST", body: JSON.stringify({ machine_id: 12, consumable_pool_id: null, duration_minutes: 30,
        price: "120.00", metering_unit: "length", outcome: "success", percent_complete: 100 }) },
    ));
  });

  it("uses its fixed machine type without rendering a type selector", async () => {
    const machineType: MachineType = {
      id: 7,
      slug: "laser",
      name: "Laser cutters",
      icon: "",
      is_builtin: false,
      managing_action: "manage_machines",
      makerspace: 1,
      capability_config: { metering_unit: "length", requires_booking: false },
    };
    staffRequest.mockImplementation(async (path?: string) => {
      if (path?.includes("machine-service/requests")) return [{ id: 4, title: "Laser job", status: "pending", planned_quantity: "20", actual_consumed_quantity: "0" }];
      return [];
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });

    render(
      <QueryClientProvider client={client}>
        <MachineServiceConsole makerspaceId={1} canManage machineType={machineType} machines={[]} pools={[]} draft={blankServiceDraft()} setDraft={vi.fn()} />
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Laser job")).toBeVisible();
    expect(screen.queryByLabelText("Machine type")).not.toBeInTheDocument();
    await waitFor(() => expect(staffRequest.mock.calls.some(([path]) => String(path).includes("machine_type_id=7"))).toBe(true));
    expect(staffRequest.mock.calls.some(([path]) => String(path).includes("machine-types"))).toBe(false);
  });
});
