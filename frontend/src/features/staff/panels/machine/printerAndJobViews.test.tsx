import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { machineKeys } from "../../machinesApi";
import { useJobAction } from "./machineJobsApi";
import { useRecordJobConsumables } from "./jobConsumablesApi";
import { useJobMutation, usePrinterBindings, usePrinterJobs } from "./integrations/printerApi";
import { useMoveWorkOrder } from "./workOrders/workOrdersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...await original<typeof import("../../../../lib/api")>(), staffRequest }));

function harness() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, invalidate, wrapper };
}

beforeEach(() => { staffRequest.mockReset(); });

it("marks a hidden board stale and refreshes all jobs, linked details, machines and dashboard after a job mutation", async () => {
  const { client, invalidate, wrapper } = harness();
  const boardKey = ["machine-job-board", 7, 3];
  const { result } = renderHook(() => useJobAction(7, 3), { wrapper });
  client.setQueryData(boardKey, { review: [{ id: 12 }], queue: [] });
  staffRequest.mockResolvedValue({ id: 12, status: "accepted", assigned_machine: { id: 9 } });
  await act(() => result.current.mutateAsync({ id: 12, action: "accept" }));
  expect(client.getQueryState(boardKey)?.isInvalidated).toBe(true);
  for (const queryKey of [boardKey, ["machine-service-requests", 7], ["machine-service-job", 12], machineKeys.detail(9),
    ["machine-related-jobs", 7], ["dashboard-print-queue", 7], ["dashboard", 7], ["machine-service-pools", 7]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
});

it("reads the second page of bindings and jobs before the type view applies its filter", async () => {
  const { wrapper } = harness();
  staffRequest.mockImplementation(async (path: string) => path.includes("page=2")
    ? { count: 30, previous: "absolute", next: null, results: Array.from({ length: 6 }, (_, i) => ({ id: i + 24, machine: 99 })) }
    : { count: 30, previous: null, next: "absolute", results: Array.from({ length: 24 }, (_, i) => ({ id: i, machine: 1 })) });
  const { result } = renderHook(() => ({ bindings: usePrinterBindings(7), jobs: usePrinterJobs(7) }), { wrapper });
  await waitFor(() => expect(result.current.bindings.data?.filter(row => row.machine === 99)).toHaveLength(6));
  await waitFor(() => expect(result.current.jobs.data?.filter(row => row.machine === 99)).toHaveLength(6));
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/device-printer-bindings?page=2");
  expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/printer-jobs?page=2");
});

it("refreshes stock after actuals and refreshes the job board and machine when applying a printer result", async () => {
  const { invalidate, wrapper } = harness();
  staffRequest.mockResolvedValue({ id: "print", machine: 9, service_request: 12 });
  const { result } = renderHook(() => ({ record: useRecordJobConsumables(7, 12), printer: useJobMutation(7) }), { wrapper });
  await act(() => result.current.record.mutateAsync({ phase: "actual", entries: [] }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["inventory", 7] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-service-pools", 7] });
  invalidate.mockClear();
  await act(() => result.current.printer.mutateAsync({ apply: "print" }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["machine-job-board", 7] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: machineKeys.detail(9) });
});

it("refreshes maintenance and lockouts when a work order is completed", async () => {
  const { invalidate, wrapper } = harness();
  staffRequest.mockResolvedValue({ id: 12, status: "done" });
  const { result } = renderHook(() => useMoveWorkOrder(), { wrapper });
  await act(() => result.current.mutateAsync({ id: 12, status: "done" }));
  for (const queryKey of [["maintenance"], ["machine-lockout"], ["dashboard"], ["machine-job-board"]]) {
    expect(invalidate).toHaveBeenCalledWith({ queryKey });
  }
});
