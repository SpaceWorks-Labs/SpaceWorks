import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { expect, it, vi } from "vitest";

import type { Machine, MachineType } from "../../machinesApi";
import { MachineServiceConsole } from "./MachineServiceConsole";
import { PrinterServiceConsole } from "./PrinterServiceConsole";
import { blankServiceDraft } from "./serviceDrafts";

// space-clock-r7 L1: a start year such as 20266 answered "Invalid time value" when hours were logged from a service console.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));
const type = { id: 7, slug: "laser", name: "Laser", icon: "", is_builtin: false, managing_action: "manage_machines", makerspace: 1,
  capability_config: { metering_unit: "length", requires_booking: false } } as MachineType;
const machine = { id: 12, name: "Laser A", machine_type: type } as Machine;

it.each([["machine", MachineServiceConsole, "Manual usage machine"], ["printer", PrinterServiceConsole, "Manual usage printer"]] as const)(
  "the %s console waits for a valid start date", async (_name, Part, label) => {
    staffRequest.mockReset().mockImplementation(async (path: string) => path.includes("?") ? { count: 0, next: null, previous: null, results: [] } : {});
    function Console() {
      const [draft, setDraft] = useState(blankServiceDraft);
      return <Part makerspaceId={1} canManage printingEnabled machineType={type} machines={[machine]} pools={[]} draft={draft} setDraft={setDraft} />;
    }
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Console /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("tab", { name: "Manual usage" }));
    fireEvent.click(screen.getByRole("button", { name: "Log usage" }));
    const dialog = within(screen.getByRole("dialog", { name: "Log usage" }));
    fireEvent.change(dialog.getByLabelText(label), { target: { value: "12" } });
    fireEvent.change(dialog.getByLabelText("Manual usage minutes"), { target: { value: "30" } });
    const log = dialog.getByRole("button", { name: "Log usage" });
    const start = dialog.getByLabelText(/^Started at/);
    fireEvent.change(start, { target: { value: "2026-12-20T10:00" } });
    expect(log).toBeEnabled();
    fireEvent.change(start, { target: { value: "20266-12-20T10:00" } });
    expect(dialog.getByText("Enter a valid date")).toBeVisible();
    expect(log).toBeDisabled();
  });
