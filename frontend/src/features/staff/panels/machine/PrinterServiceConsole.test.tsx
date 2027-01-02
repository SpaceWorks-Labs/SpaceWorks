import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { PrinterServiceConsole } from "./PrinterServiceConsole";
import { blankServiceDraft } from "./serviceDrafts";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("machine-service-report")) {
      return {
        printer_metrics: [{
          machine_id: 12,
          machine_name: "Demo Printer",
          model: "MK4",
          completed_hours: 2,
          failed_partial_hours: 0.25,
          manual_hours: 1,
          consumed_grams: "125.00",
          payment_due: "0.00",
          payment_paid: "0.00",
        }],
      };
    }
    return [];
  });
});

describe("PrinterServiceConsole", () => {
  it("says why staff limited to a unit see no printer report (unit-scope-4 F5)", async () => {
    staffRequest.mockImplementation(async (url: string) => {
      if (url.includes("machine-service-report")) throw new StructuredApiError(403, { code: "unit_scope_forbids", detail: "server words" });
      return [];
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <PrinterServiceConsole makerspaceId={1} canManage printingEnabled reportsEnabled
        machineType={{ id: 1, slug: "3d_printer", name: "3D Printer", icon: "", is_builtin: true, managing_action: "manage_printing", makerspace: null }}
        machines={[]} pools={[]} draft={blankServiceDraft()} setDraft={vi.fn()} />
    </QueryClientProvider>);
    fireEvent.click(screen.getByRole("tab", { name: "Printer reports" }));
    expect(await screen.findByText(/This report covers the whole space, and your access is limited to part of it/)).toBeVisible();
    expect(screen.queryByText("server words")).not.toBeInTheDocument();
  });

  it("lets printer type managers enable the public queue and reflects the saved state", async () => {
    const path = "/admin/makerspaces/1/machine-service/public-printer-queue";
    let enabled = false;
    staffRequest.mockImplementation(async (url: string, init?: RequestInit) => {
      if (url !== path) return [];
      if (init?.method === "POST") enabled = JSON.parse(String(init.body)).enabled;
      return { id: enabled ? 4 : null, enabled };
    });
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const printer = { id: 1, slug: "3d_printer", name: "3D Printer", icon: "", is_builtin: true,
      managing_action: "manage_printing", makerspace: null, can_create_machine: true };
    const consoleFor = (canCreate: boolean) => <QueryClientProvider client={client}>
      <PrinterServiceConsole makerspaceId={1} canManage printingEnabled reportsEnabled={false}
        machineType={{ ...printer, can_create_machine: canCreate }} machines={[]} pools={[]}
        draft={blankServiceDraft()} setDraft={vi.fn()} />
    </QueryClientProvider>;
    const { rerender } = render(consoleFor(false));
    expect(screen.queryByRole("switch", { name: "Accept public print requests" })).not.toBeInTheDocument();
    expect(staffRequest).not.toHaveBeenCalledWith(path);
    rerender(consoleFor(true));
    const toggle = await screen.findByRole("switch", { name: "Accept public print requests" });
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(toggle).toBeChecked());
    expect(staffRequest).toHaveBeenCalledWith(path, { method: "POST", body: JSON.stringify({ enabled: true }) });
  });

  it("renders the printer-specific report response without crashing the staff console", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const machineType = { id: 1, slug: "3d_printer", name: "3D Printer", icon: "", is_builtin: true, managing_action: "", makerspace: null, capability_config: { metering_unit: "weight" as const, requires_booking: false } };
    render(
      <QueryClientProvider client={client}>
        <PrinterServiceConsole makerspaceId={1} canManage printingEnabled machineType={machineType} machines={[]} pools={[]} draft={blankServiceDraft()} setDraft={vi.fn()} />
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Printer reports" }));
    expect(await screen.findByText("Demo Printer")).toBeVisible();
    expect(screen.getByText(/2h complete.*125.00g used/)).toBeVisible();
    expect(screen.queryByText("Printers")).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText("Printer name")).not.toBeInTheDocument();
  });

  // The report endpoint discriminates on the machine_type SLUG to decide whether to emit
  // `printer_metrics`. Sending the type ID instead returns the generic report, and the render
  // dereferences `printer_metrics` -- taking the whole Machines panel down with it. The mock
  // above answers regardless of query string, so only this assertion catches the regression.
  it("requests the printer report with the slug discriminator, not the type id", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const machineType = { id: 1, slug: "3d_printer", name: "3D Printer", icon: "", is_builtin: true, managing_action: "", makerspace: null, capability_config: { metering_unit: "weight" as const, requires_booking: false } };
    render(
      <QueryClientProvider client={client}>
        <PrinterServiceConsole makerspaceId={1} canManage printingEnabled machineType={machineType} machines={[]} pools={[]} draft={blankServiceDraft()} setDraft={vi.fn()} />
      </QueryClientProvider>,
    );

    fireEvent.click(screen.getByRole("tab", { name: "Printer reports" }));
    await screen.findByText("Demo Printer");
    const reportCall = staffRequest.mock.calls
      .map(([path]) => String(path))
      .find((path) => path.includes("machine-service-report"));
    expect(reportCall).toContain("machine_type=3d_printer");
  });
});
