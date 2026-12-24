import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import type { Machine } from "../../machinesApi";
import { MachineGlance } from "./MachineGlance";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const machine = { id: 3, name: "Laser A", status: "idle", is_active: true, machine_type: { id: 1, name: "Laser", slug: "laser" },
  service_queue_summary: { length: 2, eta_minutes: 45, estimated_clear_at: null, calculated_at: "", confidence: "high", reasons: [] } } as unknown as Machine;

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("maintenance/schedules")) return { count: 1, next: null, previous: null, results: [
      { id: 1, machine_id: 3, is_active: true, overdue: true, next_due: "2026-11-01" }] };
    if (path.endsWith("/consumables")) return [{ id: 9, remaining: "1", low_threshold: "2", available: null }];
    if (path.includes("status=live")) return { count: 1, next: null, previous: null, results: [] };
    if (path.includes("status=review")) return { count: 2, next: null, previous: null, results: [] };
    return [];
  });
});

function show(onJump = vi.fn()) {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <MachineGlance machine={machine} makerspaceId={5} tabs={["Overview", "Consumables", "Maintenance", "Sessions", "Related"]}
      onJump={onJump} maintenanceAllowed sessionsShown /></QueryClientProvider>);
  return onJump;
}

it("puts jobs, maintenance, sessions and consumables together with the most urgent next action", async () => {
  const onJump = show();
  expect(await screen.findByText("Maintenance is overdue. Log it before the next job.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Service queue: 2\./ })).toBeInTheDocument();
  expect(await screen.findByRole("button", { name: /^Sessions: 1\. In use now · 2 to check/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /^Consumables: 1\. 1 running low/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Go there" }));
  expect(onJump).toHaveBeenCalledWith("Maintenance");
  fireEvent.click(screen.getByRole("button", { name: /^Consumables:/ }));
  expect(onJump).toHaveBeenCalledWith("Consumables");
});

it("reads sessions from the same machine-filtered page the Sessions tab uses", async () => {
  show();
  await screen.findByRole("button", { name: /^Sessions: 1\./ });
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/5/machine-sessions?status=live&page=1&machine=3");
});

// screens-02b L2: the first page holds 100 schedules; an overdue one after it was not counted.
it("counts an overdue schedule that is not among the first 100", async () => {
  staffRequest.mockImplementation(async (path: string) => {
    if (path.includes("maintenance/schedules")) return path.includes("page=2")
      ? { count: 101, next: null, previous: "x", results: [{ id: 101, machine_id: 3, is_active: true, overdue: true, next_due: "2026-11-01" }] }
      : { count: 101, next: "x", previous: null, results: [{ id: 1, machine_id: 3, is_active: true, overdue: false, next_due: "2027-01-01" }] };
    if (path.endsWith("/consumables")) return [];
    return { count: 0, next: null, previous: null, results: [] };
  });
  show();
  expect(await screen.findByRole("button", { name: /^Maintenance: 1\. 1 task overdue/ })).toBeInTheDocument();
  expect(screen.queryByText("Nothing needs attention on this machine.")).not.toBeInTheDocument();
});
