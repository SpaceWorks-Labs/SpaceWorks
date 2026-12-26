import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api";
import { hookHarness } from "../../../../../test/machineHookHarness";
import { printerKeys, useBindingMutation, useIntegrationMutation, useJobMutation } from "./printerApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
const last = () => staffRequest.mock.calls.at(-1) as [string, { method: string; body?: string }];

describe("printer binding mutation", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: "b1" }); });

  it("creates, patches and removes a binding on their own routes and refreshes the bindings list", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useBindingMutation(2), { wrapper });
    await act(() => result.current.mutateAsync({ create: { device_id: "d", machine_id: 5, enabled: true, auto_apply_terminal: false } }));
    expect(last()[0]).toBe("/admin/makerspace/2/device-printer-bindings");
    expect(last()[1].method).toBe("POST");
    await act(() => result.current.mutateAsync({ id: "b1", patch: { enabled: false } }));
    expect(last()).toEqual(["/admin/device-printer-bindings/b1", { method: "PATCH", body: JSON.stringify({ enabled: false }) }]);
    await act(() => result.current.mutateAsync({ id: "b1", remove: true }));
    expect(last()).toEqual(["/admin/device-printer-bindings/b1", { method: "DELETE" }]);
    expect(invalidated()).toContain(JSON.stringify(printerKeys.bindings(2)));
  });

  it("surfaces a duplicate-binding refusal", async () => {
    const refusal = new StructuredApiError(409, { detail: "Already bound.", code: "binding_exists" });
    staffRequest.mockRejectedValue(refusal);
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useBindingMutation(2), { wrapper });
    await act(async () => { await result.current.mutateAsync({ id: "b1", remove: true }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
  });
});

describe("printer job mutation", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: "j1", state: "applied" }); });

  it("sends a job, then applies a reported result, caching the job and refreshing the list", async () => {
    const { client, wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useJobMutation(2), { wrapper });
    await act(() => result.current.mutateAsync({ create: { binding_id: "b1", service_request_id: 3, external_job_id: "x" }, machineId: 5 }));
    expect(last()[0]).toBe("/admin/makerspace/2/printer-jobs");
    await act(() => result.current.mutateAsync({ apply: "j1" }));
    expect(last()).toEqual(["/admin/printer-jobs/j1/apply", { method: "POST", body: "{}" }]);
    expect(client.getQueryData(printerKeys.job("j1"))).toEqual({ id: "j1", state: "applied" });
    expect(invalidated()).toContain(JSON.stringify(printerKeys.jobs(2)));
  });

  it("surfaces a refused apply without caching a job", async () => {
    const refusal = new StructuredApiError(400, { detail: "Nothing reported yet." });
    staffRequest.mockRejectedValue(refusal);
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useJobMutation(2), { wrapper });
    await act(async () => { await result.current.mutateAsync({ apply: "j1" }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
    expect(client.getQueryData(printerKeys.job("j1"))).toBeUndefined();
  });
});

describe("type integration mutation", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: "i1" }); });

  it("adds the printer agent, switches it off and removes it, refreshing the connections and live status", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useIntegrationMutation(2, 8), { wrapper });
    await act(() => result.current.mutateAsync({ create: true }));
    expect(last()).toEqual(["/admin/makerspace/2/machine-types/8/integrations", { method: "POST", body: JSON.stringify({ kind: "printer_agent" }) }]);
    await act(() => result.current.mutateAsync({ id: "i1", enabled: false }));
    expect(last()).toEqual(["/admin/machine-type-integrations/i1", { method: "PATCH", body: JSON.stringify({ enabled: false }) }]);
    await act(() => result.current.mutateAsync({ id: "i1", remove: true }));
    expect(last()[1].method).toBe("DELETE");
    expect(invalidated()).toEqual(expect.arrayContaining([JSON.stringify(printerKeys.integrations(2, 8)), JSON.stringify(printerKeys.status(2, 8))]));
  });
});
