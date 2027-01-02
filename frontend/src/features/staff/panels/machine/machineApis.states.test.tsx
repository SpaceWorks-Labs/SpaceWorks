import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api";
import { hookHarness } from "../../../../test/machineHookHarness";
import { useRecordJobConsumables, jobConsumablesKey } from "./jobConsumablesApi";
import { downtimeKeys, useUpdateDowntime } from "./machineDowntimeApi";
import { useCreateMaintenanceSchedule, useDeactivateMaintenanceSchedule, useFinalizeMaintenanceDocument, useLogMaintenance,
  useMaintenanceDocumentUrl, usePresignMaintenanceDocument, useUpdateMaintenanceSchedule } from "./maintenanceApi";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://files.example"); });

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));

const refusal = new StructuredApiError(409, { detail: "Already recorded.", code: "conflict" });
const last = () => staffRequest.mock.calls.at(-1) as [string, { method: string; body: string }];

describe("job consumables mutation", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("posts the estimate phase to the job's consumables route and caches the answer", async () => {
    const answer = { profile: [], estimates: [], actuals: [], missing_required: [] };
    staffRequest.mockResolvedValue(answer);
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useRecordJobConsumables(1, 9), { wrapper });
    await act(() => result.current.mutateAsync({ phase: "estimate", entries: [] }));
    expect(last()[0]).toBe("/admin/makerspaces/1/machine-jobs/9/consumables");
    expect(JSON.parse(last()[1].body)).toEqual({ phase: "estimate", entries: [] });
    expect(client.getQueryData(jobConsumablesKey(1, 9))).toEqual(answer);
  });

  it("keeps the still-missing required list from an actual-phase answer", async () => {
    staffRequest.mockResolvedValue({ profile: [], estimates: [], actuals: [], missing_required: ["filament"] });
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useRecordJobConsumables(1, 9), { wrapper });
    await act(() => result.current.mutateAsync({ phase: "actual", entries: [] }));
    expect(client.getQueryData<{ missing_required: string[] }>(jobConsumablesKey(1, 9))?.missing_required).toEqual(["filament"]);
  });

  it("surfaces a refusal and leaves the cached record untouched", async () => {
    staffRequest.mockRejectedValue(refusal);
    const { client, wrapper } = hookHarness();
    client.setQueryData(jobConsumablesKey(1, 9), { marker: true });
    const { result } = renderHook(() => useRecordJobConsumables(1, 9), { wrapper });
    await act(async () => { await result.current.mutateAsync({ phase: "actual", entries: [] }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
    expect(client.getQueryData(jobConsumablesKey(1, 9))).toEqual({ marker: true });
  });
});

describe("machine downtime mutation", () => {
  beforeEach(() => { staffRequest.mockReset(); });

  it("patches the open period and replaces the cached downtime with the answer", async () => {
    const answer = { summary: { days: 30, uptime_percent: 90, periods: 1, mean_hours_to_repair: null }, periods: [] };
    staffRequest.mockResolvedValue(answer);
    const { client, wrapper } = hookHarness();
    const { result } = renderHook(() => useUpdateDowntime(4), { wrapper });
    await act(() => result.current.mutateAsync({ reason: "Tube", expected_back_at: null }));
    expect(last()[0]).toBe("/admin/machines/4/downtime");
    expect(last()[1].method).toBe("PATCH");
    expect(client.getQueryData(downtimeKeys.downtime(4))).toEqual(answer);
  });

  it("passes a refusal through when the machine has no open period", async () => {
    staffRequest.mockRejectedValue(refusal);
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useUpdateDowntime(4), { wrapper });
    await act(async () => { await result.current.mutateAsync({ reason: "x" }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
  });
});

describe("maintenance mutations", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: 5 }); });
  const schedule = { description: "Oil", interval_days: 30, next_due: "2026-12-01" };

  it("creates a schedule on the machine's route and refreshes schedules, the dashboard and the lockout", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useCreateMaintenanceSchedule(1, 4), { wrapper });
    await act(() => result.current.mutateAsync(schedule));
    expect(last()[0]).toBe("/admin/makerspaces/1/machines/4/maintenance/schedules/");
    expect(last()[1].method).toBe("POST");
    expect(invalidated()).toEqual(expect.arrayContaining([JSON.stringify(["maintenance", "schedules", 4]), JSON.stringify(["dashboard", 1]), JSON.stringify(["machine-lockout", 4])]));
  });

  it("patches only the changed schedule fields and deactivates through its own route", async () => {
    const { wrapper } = hookHarness();
    const update = renderHook(() => useUpdateMaintenanceSchedule(1, 4), { wrapper });
    await act(() => update.result.current.mutateAsync({ id: 5, input: { blocks_use: true } }));
    expect(last()[0]).toBe("/admin/maintenance/schedules/5/");
    expect(last()[1]).toMatchObject({ method: "PATCH", body: JSON.stringify({ blocks_use: true }) });
    const off = renderHook(() => useDeactivateMaintenanceSchedule(1, 4), { wrapper });
    await act(() => off.result.current.mutateAsync(5));
    expect(last()[0]).toBe("/admin/maintenance/schedules/5/deactivate/");
  });

  it("logs a service and refreshes the logs, schedules, machine, lockout and downtime", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useLogMaintenance(1, 4), { wrapper });
    await act(() => result.current.mutateAsync({ summary: "Oiled", set_idle: true }));
    expect(last()[0]).toBe("/admin/makerspaces/1/machines/4/maintenance/logs/");
    expect(invalidated()).toEqual(expect.arrayContaining([JSON.stringify(["maintenance", "logs", 4]), JSON.stringify(["machine-lockout", 4]), JSON.stringify(["machine-downtime", 4])]));
  });

  it("presigns a document with a generic type when the file has none and finalizes with its original name", async () => {
    const { wrapper, invalidated } = hookHarness();
    const presign = renderHook(() => usePresignMaintenanceDocument(7), { wrapper });
    await act(() => presign.result.current.mutateAsync(new File(["x"], "manual.bin")));
    expect(JSON.parse(last()[1].body)).toEqual({ filename: "manual.bin", size: 1, content_type: "application/octet-stream" });
    const finalize = renderHook(() => useFinalizeMaintenanceDocument(4, 7), { wrapper });
    await act(() => finalize.result.current.mutateAsync({ object_key: "key-1", original_filename: "manual.bin" }));
    expect(JSON.parse(last()[1].body)).toEqual({ object_key: "key-1", original_filename: "manual.bin" });
    expect(invalidated()).toContain(JSON.stringify(["maintenance", "documents", 7]));
  });

  it("opens a document's signed link in a new tab without leaking the opener", async () => {
    const replace = vi.fn();
    const tab = { opener: window, closed: false, close: vi.fn(), location: { replace },
      document: document.implementation.createHTMLDocument() } as unknown as Window;
    staffRequest.mockImplementation(async () => {
      expect(tab.opener).toBeNull();
      expect(tab.document.head.querySelector('meta[name="referrer"]')?.getAttribute("content")).toBe("no-referrer");
      return { url: "https://files.example/doc" };
    });
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useMaintenanceDocumentUrl(), { wrapper });
    await act(() => result.current.mutateAsync({ id: 3, tab }));
    expect(tab.opener).toBeNull();
    expect(tab.document.head.querySelector('meta[name="referrer"]')?.getAttribute("content")).toBe("no-referrer");
    expect(replace).toHaveBeenCalledExactlyOnceWith("https://files.example/doc");
  });

  it("surfaces a refused log and does not refresh anything", async () => {
    staffRequest.mockRejectedValue(refusal);
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useLogMaintenance(1, 4), { wrapper });
    await act(async () => { await result.current.mutateAsync({ summary: "x" }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
    expect(invalidated()).toEqual([]);
  });
});
