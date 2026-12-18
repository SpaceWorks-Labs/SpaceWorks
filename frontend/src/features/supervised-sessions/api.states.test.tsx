import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../lib/api";
import { hookHarness } from "../../test/machineHookHarness";
import { supervisedKeys, useOpenSupervisedSession, useSupervisedSteps } from "./api";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest }));
const last = () => memberRequest.mock.calls.at(-1) as [string, { method: string; body?: string }];

describe("supervised session mutations", () => {
  beforeEach(() => { memberRequest.mockReset(); memberRequest.mockResolvedValue({ id: 5, is_open: true }); });

  it("opens a session on the machine's route, caches it and refreshes every supervised list", async () => {
    const { client, wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useOpenSupervisedSession(), { wrapper });
    await act(() => result.current.mutateAsync({ machineId: 3, note: "Intro", event_id: 7 }));
    expect(last()).toEqual(["/member/machines/3/supervised-sessions", { method: "POST", body: JSON.stringify({ note: "Intro", event_id: 7 }) }]);
    expect(client.getQueryData(supervisedKeys.detail(5))).toEqual({ id: 5, is_open: true });
    expect(invalidated()).toContain(JSON.stringify(supervisedKeys.all));
  });

  it("adds and removes a supervisee, caching the session each time", async () => {
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useSupervisedSteps(5), { wrapper });
    await act(() => result.current.add.mutateAsync(12));
    expect(last()).toEqual(["/member/supervised-sessions/5/supervisees", { method: "POST", body: JSON.stringify({ user_id: 12 }) }]);
    await act(() => result.current.remove.mutateAsync(12));
    expect(last()).toEqual(["/member/supervised-sessions/5/supervisees/12", { method: "DELETE" }]);
    expect(client.getQueryData(supervisedKeys.detail(5))).toEqual({ id: 5, is_open: true });
  });

  it("starts and ends a person's use without overwriting the session cache with a use, then closes the session", async () => {
    memberRequest.mockResolvedValue({ id: 99 });
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useSupervisedSteps(5), { wrapper });
    await act(() => result.current.start.mutateAsync(12));
    expect(last()[0]).toBe("/member/supervised-sessions/5/uses");
    await act(() => result.current.end.mutateAsync(99));
    expect(last()[0]).toBe("/member/supervised-uses/99/end");
    expect(client.getQueryData(supervisedKeys.detail(5))).toBeUndefined();
    await act(() => result.current.close.mutateAsync());
    expect(last()[0]).toBe("/member/supervised-sessions/5/close");
    expect(client.getQueryData(supervisedKeys.detail(5))).toEqual({ id: 99 });
  });

  it("surfaces a refusal such as a machine already in use and caches nothing", async () => {
    const refusal = new StructuredApiError(409, { code: "machine_in_use", detail: "busy" });
    memberRequest.mockRejectedValue(refusal);
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useOpenSupervisedSession(), { wrapper });
    await act(async () => { await result.current.mutateAsync({ machineId: 3 }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
    expect(client.getQueryCache().getAll()).toHaveLength(0);
  });
});
