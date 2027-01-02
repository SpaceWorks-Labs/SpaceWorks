import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../../lib/api";
import { hookHarness } from "../../../../../test/machineHookHarness";
import { useProfileMutations } from "./consumablesApi";
import { useApplyTemplate, useDeleteTemplate, useSaveTemplate } from "./templatesApi";
import { setupKey, uploadTypeDocument, useApplyBookingDefaults, useSaveTypeSetup } from "./typeSetupApi";

// Presigned transfers follow only this deployment's storage origins (lib/storageUpload.ts, lib/urlSafety.ts).
beforeEach(() => { vi.stubEnv("VITE_EVENT_UPLOAD_ORIGINS", "https://s3.example"); });

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest }));
const last = () => staffRequest.mock.calls.at(-1) as [string, { method: string; body?: string }];
const refusal = new StructuredApiError(409, { detail: "In use.", code: "conflict" });

describe("type consumables profile mutations", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({ id: 3, outcome: "deactivated" }); });

  it("creates, patches and removes a profile consumable and refreshes the profile each time", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useProfileMutations(1, 8), { wrapper });
    await act(() => result.current.create.mutateAsync({ key: "pla" } as never));
    expect(last()[0]).toBe("/admin/makerspaces/1/machine-types/8/consumables");
    expect(last()[1].method).toBe("POST");
    await act(() => result.current.update.mutateAsync({ id: 3, body: { required: true } }));
    expect(last()).toEqual(["/admin/makerspaces/1/machine-types/8/consumables/3", { method: "PATCH", body: JSON.stringify({ required: true }) }]);
    await act(() => result.current.remove.mutateAsync(3));
    expect(last()[1].method).toBe("DELETE");
    expect(invalidated()).toEqual(Array(3).fill(JSON.stringify(["machine-type-consumables", 1, 8])));
  });

  it("returns the deactivated outcome for a consumable already used by a job, and surfaces a refusal", async () => {
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useProfileMutations(1, 8), { wrapper });
    await act(() => result.current.remove.mutateAsync(3));
    await waitFor(() => expect(result.current.remove.data).toEqual({ id: 3, outcome: "deactivated" }));
    staffRequest.mockRejectedValue(refusal);
    await act(async () => { await result.current.update.mutateAsync({ id: 3, body: {} }).catch(() => undefined); });
    await waitFor(() => expect(result.current.update.error).toBe(refusal));
  });
});

describe("machine type template mutations", () => {
  beforeEach(() => { staffRequest.mockReset(); staffRequest.mockResolvedValue({}); });

  it("saves a template and removes one by an encoded key, refreshing the template list", async () => {
    const { wrapper, invalidated } = hookHarness();
    const save = renderHook(() => useSaveTemplate(1), { wrapper });
    await act(() => save.result.current.mutateAsync({ key: "my tpl" } as never));
    expect(last()[0]).toBe("/admin/makerspaces/1/machine-type-templates");
    const remove = renderHook(() => useDeleteTemplate(1), { wrapper });
    await act(() => remove.result.current.mutateAsync("my tpl"));
    expect(last()).toEqual(["/admin/makerspaces/1/machine-type-templates/my%20tpl", { method: "DELETE" }]);
    expect(invalidated()).toEqual(Array(2).fill(JSON.stringify(["machine-type-templates", 1])));
  });

  it("applies a template to a new type or an existing one and refreshes the machine types and their consumables", async () => {
    const { wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useApplyTemplate(1), { wrapper });
    await act(() => result.current.mutateAsync({ key: "3d", body: { name: "Printer" } }));
    expect(last()[0]).toBe("/admin/makerspaces/1/machine-type-templates/3d/apply");
    await act(() => result.current.mutateAsync({ key: "3d", body: { machine_type_id: 8 } }));
    expect(JSON.parse(last()[1].body ?? "{}")).toEqual({ machine_type_id: 8 });
    expect(invalidated()).toContain(JSON.stringify(["machine-type-consumables", 1]));
  });

  it("surfaces a refused template delete", async () => {
    staffRequest.mockRejectedValue(refusal);
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useDeleteTemplate(1), { wrapper });
    await act(async () => { await result.current.mutateAsync("3d").catch(() => undefined); });
    await waitFor(() => expect(result.current.error).toBe(refusal));
  });
});

describe("type setup mutations and document upload", () => {
  beforeEach(() => { staffRequest.mockReset(); vi.unstubAllGlobals(); });

  it("saves a partial setup, caches the saved setup and asks the member guide to reload", async () => {
    staffRequest.mockResolvedValue({ training_notes: "Wear glasses" });
    const { client, wrapper, invalidated } = hookHarness();
    const { result } = renderHook(() => useSaveTypeSetup(1, 8), { wrapper });
    await act(() => result.current.mutateAsync({ training_notes: "Wear glasses" }));
    expect(last()).toEqual(["/admin/makerspaces/1/machine-types/8/setup", { method: "PATCH", body: JSON.stringify({ training_notes: "Wear glasses" }) }]);
    expect(client.getQueryData(setupKey(1, 8))).toEqual({ training_notes: "Wear glasses" });
    expect(invalidated()).toContain(JSON.stringify(["member", "machine-type-guide"]));
  });

  it("applies the booking defaults to the type's spaces", async () => {
    staffRequest.mockResolvedValue({ spaces: [1, 2] });
    const { wrapper } = hookHarness();
    const { result } = renderHook(() => useApplyBookingDefaults(1, 8), { wrapper });
    await act(() => result.current.mutateAsync());
    expect(last()).toEqual(["/admin/makerspaces/1/machine-types/8/setup/apply-booking-defaults", { method: "POST" }]);
  });

  it("uploads a document through a form POST, then records it, and stops with a clear error when storage refuses", async () => {
    staffRequest.mockResolvedValueOnce({ object_key: "k", upload: { url: "https://s3.example", fields: { a: "b" } } }).mockResolvedValueOnce({ id: 1 });
    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);
    const file = new File(["x"], "guide.pdf", { type: "application/pdf" });
    await uploadTypeDocument(1, 8, file, "Guide", true);
    expect(fetchMock.mock.calls[0][1].body).toBeInstanceOf(FormData);
    expect(JSON.parse(last()[1].body ?? "{}")).toEqual({ object_key: "k", title: "Guide", original_filename: "guide.pdf", member_visible: true });
    staffRequest.mockReset();
    staffRequest.mockResolvedValueOnce({ object_key: "k", upload: { url: "https://s3.example", method: "PUT" } });
    fetchMock.mockResolvedValue({ ok: false, status: 403 });
    await expect(uploadTypeDocument(1, 8, file, "Guide", false)).rejects.toThrow("Storage upload failed (403)");
    expect(staffRequest).toHaveBeenCalledTimes(1);
  });
});
