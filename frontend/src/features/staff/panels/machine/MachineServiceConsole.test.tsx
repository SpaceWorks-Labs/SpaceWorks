import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";

import type { Machine, MachineType } from "../../machinesApi";
import { MachineServiceConsole } from "./MachineServiceConsole";
import { blankServiceDraft } from "./serviceDrafts";
import { answers } from "../../../../test/lostAnswers";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

/** The standard staff page envelope the two service lists return (decision 2096). */
const page = (results: object[], count = results.length, next: string | null = null) => ({ count, next, previous: null, results });
/** The `counts=true` block the service queue asks for (paged-lists-r1 F1). */
const counted = (results: object[], count: number, next: string | null, statuses: Record<string, number>) => ({
  ...page(results, count, next), counts: { statuses, total: Object.values(statuses).reduce((a, b) => a + b, 0), unpaid: 0 } });
const ACTIVE = "pending,changes_requested,quoted,accepted,in_progress,completed,failed";
const laserType: MachineType = { id: 7, slug: "laser", name: "Laser", icon: "", is_builtin: false,
  managing_action: "manage_machines", makerspace: 1, capability_config: { metering_unit: "length", requires_booking: false } };

describe("MachineServiceConsole", () => {
  it("pages the service queue and the manual-usage log, each page with its own query (decision 2096)", async () => {
    staffRequest.mockReset().mockImplementation(async (path: string) => {
      if (path.includes("machine-service/requests")) return path.endsWith("page=2")
        ? counted([{ id: 40, title: "Late job", status: "pending" }], 30, null, { pending: 30, collected: 12 })
        : counted([{ id: 4, title: "Laser job", status: "pending" }], 30, "p2", { pending: 30, collected: 12 });
      if (path.includes("typed-manual-usage")) return path.endsWith("page=2")
        ? page([{ id: 61, duration_minutes: 61, consumed_quantity: "1", outcome: "success" }], 25)
        : page([{ id: 60, duration_minutes: 60, consumed_quantity: "1", outcome: "success" }], 25, "p2");
      return page([]);
    });
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MachineServiceConsole makerspaceId={1} canManage machineType={laserType} machines={[]} pools={[]} draft={blankServiceDraft()} setDraft={vi.fn()} />
    </QueryClientProvider>);
    expect(await screen.findByText("Laser job")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/1/machine-service/requests?machine_type_id=7&status=${ACTIVE}&counts=true&page=1`);
    fireEvent.click(within(screen.getByRole("navigation", { name: "Pagination" })).getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Late job")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith(`/admin/makerspaces/1/machine-service/requests?machine_type_id=7&status=${ACTIVE}&counts=true&page=2`);
    // Tab counts are the server's, over every page; a new tab sends its status and starts again at page 1.
    expect(screen.getByRole("tab", { name: "Active 30" })).toBeVisible();
    fireEvent.click(screen.getByRole("tab", { name: "Collected 12" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/machine-service/requests?machine_type_id=7&status=collected&counts=true&page=1"));
    fireEvent.click(await screen.findByRole("tab", { name: "All jobs 42" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/machine-service/requests?machine_type_id=7&counts=true&page=1"));

    fireEvent.click(screen.getByRole("tab", { name: "Manual usage" }));
    expect(await screen.findByText(/^60 min/)).toBeVisible();
    fireEvent.click(within(screen.getByRole("navigation", { name: "Pagination" })).getByRole("button", { name: "Next" }));
    expect(await screen.findByText("61 min")).toBeVisible();
    expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/1/machine-service/typed-manual-usage?machine_type_id=7&page=2");
  });


  it("submits a staff-entered price for manual usage", async () => {
    staffRequest.mockReset().mockImplementation(async (path: string) => path.includes("usage-candidates")
      ? { count: 0, results: [] } : path.includes("?") ? page([]) : {});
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
        price: "120.00", metering_unit: "length", outcome: "success", percent_complete: 100 }),
        headers: { "Idempotency-Key": expect.any(String) }, repeatIsError: true },
    ));
  });

  it("money-once: the same usage after a lost answer keeps its key; a repeat books nothing and the next press is new", async () => {
    staffRequest.mockReset();
    const sent = answers(staffRequest, "/admin/makerspaces/1/machine-service/typed-manual-usage", ["lost", "repeat", {}], () => page([]));
    const machine = { id: 12, name: "Laser A", machine_type: laserType } as Machine;
    function Console() {
      const [draft, setDraft] = useState(blankServiceDraft);
      return <MachineServiceConsole makerspaceId={1} canManage machineType={laserType} machines={[machine]} pools={[]} draft={draft} setDraft={setDraft} />;
    }
    render(<QueryClientProvider client={new QueryClient()}><Console /></QueryClientProvider>);
    fireEvent.click(screen.getByRole("tab", { name: "Manual usage" }));
    fireEvent.click(screen.getByRole("button", { name: "Log usage" }));
    const dialog = within(screen.getByRole("dialog", { name: "Log usage" }));
    fireEvent.change(dialog.getByLabelText("Manual usage machine"), { target: { value: "12" } });
    fireEvent.change(dialog.getByLabelText("Manual usage minutes"), { target: { value: "30" } });
    const log = () => fireEvent.click(dialog.getByRole("button", { name: "Log usage" }));
    log();
    expect(await dialog.findByText(/Your change may already be saved/)).toBeInTheDocument();
    log();
    expect(await dialog.findByText(/Nothing was booked now/)).toBeInTheDocument();
    log();
    await waitFor(() => expect(sent.keys()).toHaveLength(3));
    expect(sent.keys()[1]).toBe(sent.keys()[0]);
    expect(sent.keys()[2]).not.toBe(sent.keys()[0]);
  });

  it("fails a job with what went wrong and whose fault, so a space fault re-queues it (decision 2138)", async () => {
    staffRequest.mockReset().mockImplementation(async (path: string, options?: { method?: string }) => {
      if (options?.method === "POST") return { id: 4, status: "failed" };
      if (path.includes("machine-service/requests")) return page([{ id: 4, title: "Laser job", status: "in_progress" }]);
      return page([]);
    });
    function Console() {
      const [draft, setDraft] = useState(blankServiceDraft);
      return <MachineServiceConsole makerspaceId={1} canManage machineType={laserType} machines={[]} pools={[]} draft={draft} setDraft={setDraft} />;
    }
    render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Console /></QueryClientProvider>);
    await screen.findByText("Laser job");
    fireEvent.click(screen.getByRole("button", { name: "More actions" }));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Fail" }));
    const dialog = within(await screen.findByRole("dialog"));
    fireEvent.change(dialog.getByLabelText("What went wrong"), { target: { value: "machine_fault" } });
    fireEvent.click(dialog.getByLabelText("The space or machine"));
    fireEvent.change(dialog.getByLabelText("What happened"), { target: { value: "Tube died" } });
    // Nothing was estimated, so the minutes start blank and must be typed (screens-02b F6).
    expect(dialog.getByRole("button", { name: "Mark failed" })).toBeDisabled();
    fireEvent.change(dialog.getByLabelText("Minutes run"), { target: { value: "12" } });
    fireEvent.click(dialog.getByRole("button", { name: "Mark failed" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/machine-service/requests/4/fail", { method: "POST",
      body: JSON.stringify({ actual_minutes: 12, percent_complete: 0, reason: "Tube died", code: "machine_fault", fault: "space" }) }));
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
      if (path?.includes("machine-service/requests")) return page([{ id: 4, title: "Laser job", status: "pending", planned_quantity: "20", actual_consumed_quantity: "0" }]);
      return page([]);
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
