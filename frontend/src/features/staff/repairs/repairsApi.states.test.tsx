import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { hookHarness } from "../../../test/machineHookHarness";
import { repairKeys, uploadIssuePhoto, useIssueStep, useOpenIssue, useServiceState } from "./repairsApi";

const { staffRequest, uploadToStorage } = vi.hoisted(() => ({ staffRequest: vi.fn(), uploadToStorage: vi.fn() }));
vi.mock("../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
vi.mock("../../printing/publicApi", async original => ({ ...(await original<object>()), uploadToStorage }));
const last = () => staffRequest.mock.calls.at(-1) as [string, { method: string; body?: string }];

describe("repair issue steps", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: 4, state: "triaged" }); });

  it("posts a step to its own route, caches the returned issue and refreshes repairs, work orders and procurement", async () => {
    const { client, wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useIssueStep(4), { wrapper });
    await act(() => result.current.mutateAsync({ step: "triage", body: { priority: "high" } }));
    expect(last()).toEqual(["/admin/issues/4/triage", { method: "POST", body: JSON.stringify({ priority: "high" }) }]);
    expect(client.getQueryData(repairKeys.detail(4))).toEqual({ id: 4, state: "triaged" });
    expect(invalidated()).toEqual(expect.arrayContaining([JSON.stringify(["repairs"]), JSON.stringify(["work-orders"]), JSON.stringify(["procurement"])]));
  });

  it("sends an empty body when a step needs none, such as closing a fixed issue", async () => {
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useIssueStep(4), { wrapper });
    await act(() => result.current.mutateAsync({ step: "close" }));
    expect(last()).toEqual(["/admin/issues/4/close", { method: "POST", body: "{}" }]);
  });

  it("refreshes stock views when a used part comes out of inventory", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useIssueStep(4, 7), { wrapper });
    await act(() => result.current.mutateAsync({ step: "parts", body: { kind: "used", product_id: 5, quantity: 1 } }));
    for (const key of [["inventory", 7], ["needs-fix-shelf", 7], ["consumables", 7], ["inventory-assets"]]) {
      expect(invalidated()).toContain(JSON.stringify(key));
    }
  });

  it("surfaces a refused transition and keeps the cached issue", async () => {
    const refusal = new StructuredApiError(409, { detail: "Issue is already closed.", code: "invalid_state" });
    staffRequest.mockRejectedValue(refusal);
    const { client, wrapper } = hookHarness();
    client.setQueryData(repairKeys.detail(4), { id: 4, state: "closed" });
    const { result } = renderHook(() => useIssueStep(4), { wrapper });
    await act(async () => { await result.current.mutateAsync({ step: "start" }).catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
    expect(client.getQueryData(repairKeys.detail(4))).toEqual({ id: 4, state: "closed" });
  });
});

describe("opening an issue and taking an item out of service", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: 8 }); });

  it("opens an issue on the space's route and refreshes the repair lists", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useOpenIssue(1), { wrapper });
    await act(() => result.current.mutateAsync({ subject_type: "machine", subject_id: 4, title: "Belt" }));
    expect(last()[0]).toBe("/admin/makerspaces/1/issues");
    expect(invalidated()).toContain(JSON.stringify(["repairs"]));
  });

  it("flags a machine or room out of service and refreshes machines and room outages; a back-in-service call carries no reason", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useServiceState(1), { wrapper });
    await act(() => result.current.mutateAsync({ subject_type: "bookable_space", subject_id: 2, in_service: false, reason: "Leak", mode: "block" }));
    expect(last()[0]).toBe("/admin/makerspaces/1/service-state");
    await act(() => result.current.mutateAsync({ subject_type: "bookable_space", subject_id: 2, in_service: true }));
    expect(JSON.parse(last()[1].body ?? "{}")).toEqual({ subject_type: "bookable_space", subject_id: 2, in_service: true });
    expect(invalidated()).toEqual(expect.arrayContaining([JSON.stringify(["machines"]), JSON.stringify(["room-outages"])]));
  });

  it.each(["inventory_product", "inventory_asset"] as const)("refreshes stock when %s changes service state", async subject_type => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useServiceState(7), { wrapper });
    await act(() => result.current.mutateAsync({ subject_type, subject_id: 2, in_service: false, reason: "Broken" }));
    expect(invalidated()).toContain(JSON.stringify(["inventory", 7]));
    expect(invalidated()).toContain(JSON.stringify(["needs-fix-shelf", 7]));
  });
});

describe("issue photo upload", () => {
  beforeEach(() => { staffRequest.mockReset(); uploadToStorage.mockReset(); });

  it("infers a missing photo MIME type, uploads the bytes and returns the token to attach", async () => {
    staffRequest.mockResolvedValue({ photo_token: "tok", upload: { url: "https://s3.example" }, max_bytes: 5_242_880 });
    const token = await uploadIssuePhoto(1, new File(["x"], "p.png"));
    expect(last()).toEqual(["/admin/makerspaces/1/issues/photos", { method: "POST", body: '{"content_type":"image/png","size":1}' }]);
    expect(token).toBe("tok");
    expect(uploadToStorage).toHaveBeenCalledWith({ url: "https://s3.example", fields: {} }, expect.any(File));
  });

  it("refuses a photo over the server's limit before uploading any bytes", async () => {
    staffRequest.mockResolvedValue({ photo_token: "tok", upload: { url: "u" }, max_bytes: 1 });
    await expect(uploadIssuePhoto(1, new File(["xx"], "big.png", { type: "image/png" }))).rejects.toThrow("big.png is larger than 0 MB.");
    expect(uploadToStorage).not.toHaveBeenCalled();
  });
});
