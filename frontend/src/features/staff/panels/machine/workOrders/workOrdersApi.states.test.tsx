import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api";
import { hookHarness } from "../../../../../test/machineHookHarness";
import { useAssignWorkOrder, useCreateWorkOrder, useMoveWorkOrder } from "./workOrdersApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
const last = () => staffRequest.mock.calls.at(-1) as [string, { method: string; body: string }];
const refreshed = ["work-orders", "machines", "machine", "machine-downtime"].map(key => JSON.stringify([key]));

describe("work order mutations", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: 6 }); });

  it("creates an order that takes the machine down and refreshes work orders, machines and downtime", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useCreateWorkOrder(1), { wrapper });
    await act(() => result.current.mutateAsync({ subject_type: "machine", subject_id: 4, title: "Tube", priority: "urgent", takes_machine_down: true }));
    expect(last()[0]).toBe("/admin/makerspaces/1/work-orders");
    expect(JSON.parse(last()[1].body)).toMatchObject({ takes_machine_down: true, priority: "urgent" });
    await waitFor(() => expect(invalidated()).toEqual(expect.arrayContaining(refreshed)));
  });

  it("moves an order to done with its resolution, cost and parts note", async () => {
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useMoveWorkOrder(), { wrapper });
    await act(() => result.current.mutateAsync({ id: 6, status: "done", resolution: "Swapped", cost: "40.00", cost_method: "cash", parts_note: "tube" }));
    expect(last()[0]).toBe("/admin/work-orders/6/status");
    expect(JSON.parse(last()[1].body)).toEqual({ status: "done", resolution: "Swapped", cost: "40.00", cost_method: "cash", parts_note: "tube" });
  });

  it("assigns and unassigns through the same route with a null assignee", async () => {
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useAssignWorkOrder(), { wrapper });
    await act(() => result.current.mutateAsync({ id: 6, assignee_id: 9 }));
    expect(JSON.parse(last()[1].body)).toEqual({ assignee_id: 9 });
    await act(() => result.current.mutateAsync({ id: 6, assignee_id: null }));
    expect(last()[0]).toBe("/admin/work-orders/6/assign");
    expect(JSON.parse(last()[1].body)).toEqual({ assignee_id: null });
  });

  it("surfaces a refused move and refreshes nothing", async () => {
    const refusal = new StructuredApiError(409, { detail: "Resolution required.", code: "resolution_required" });
    staffRequest.mockRejectedValue(refusal);
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useMoveWorkOrder(), { wrapper });
    await act(async () => { await result.current.mutateAsync({ id: 6, status: "done" }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
    expect(invalidated()).toEqual([]);
  });
});
