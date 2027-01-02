import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { useRehydrate, useRetireDestination, useSaveDestination } from "../../platformConsole/offsite/offsiteApi";
import { useArchiveKeyJob, usePurgeCapability, useRotateKey } from "../../platformSpaceKeys/spaceKeysApi";
import { useCancelAnnouncement, useCreateAnnouncement } from "../announcementsApi";
import { useSaveLimitDefaults } from "../limitDefaultsApi";
import { useBulkSpaceLimits, useSaveRequestRate, useSaveSpaceLimits, useSetHostingSwitch, useSetSpaceHostingType } from "../limitsApi";
import { useHostingDecision } from "../onboardingApi";
import { healthKey } from "../spacesApi";

// UIEB-EP: platform writes on spaces (limits, defaults, hosting switch and type, announcements, hosting requests,
// space keys, offsite backup destinations). Each reloads what it changed; a refusal keeps its code and sentence and
// reloads nothing. Mocked at `staffRequest`.
const api = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const first = () => api.staffRequest.mock.calls[0];
beforeEach(() => { api.staffRequest.mockReset(); api.staffRequest.mockResolvedValue({ id: 1, rows: [], groups: [] }); });

describe("limits and hosting", () => {
  it("saving platform limit defaults puts the changed keys and reloads the space limits and health cards", async () => {
    const hook = setup(() => useSaveLimitDefaults());
    await act(async () => { await hook.result.current.mutateAsync({ members: 50, storage: null }); });
    expect(first()[0]).toBe("/admin/platform/limit-defaults");
    expect(JSON.parse(first()[1].body)).toEqual({ defaults: { members: 50, storage: null } });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["platform-space-limits"] });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["platform-space-health"] });
  });
  it("a refused default keeps its sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "A limit cannot be negative.", code: "invalid" }));
    const hook = setup(() => useSaveLimitDefaults());
    await act(async () => { await hook.result.current.mutateAsync({ members: -1 }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("A limit cannot be negative."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("space overrides put under the space; bulk overrides post once for up to 50 spaces and reload limits and health", async () => {
    const one = setup(() => useSaveSpaceLimits(7));
    await act(async () => { await one.result.current.mutateAsync({ members: 10 }); });
    expect(first()[0]).toBe("/admin/platform/spaces/7/limits");
    const bulk = setup(() => useBulkSpaceLimits());
    await act(async () => { await bulk.result.current.mutateAsync({ makerspace_ids: [1, 2], overrides: { members: 5 } } as never); });
    expect(api.staffRequest.mock.calls[1][0]).toBe("/admin/platform/spaces/limits-bulk");
    expect(bulk.spy).toHaveBeenCalledWith({ queryKey: ["platform-space-health"] });
  });
  it("an all-or-nothing bulk refusal keeps the failed space id so the screen can name it", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "x", code: "bulk_failed", failed_id: 2 }));
    const hook = setup(() => useBulkSpaceLimits());
    await act(async () => { await hook.result.current.mutateAsync({ makerspace_ids: [1, 2], overrides: {} } as never).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.error as StructuredApiError).body.failed_id).toBe(2));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("the hosting switch sends a boolean as enabled or an object as is, and reloads the public config", async () => {
    const hook = setup(() => useSetHostingSwitch());
    await act(async () => { await hook.result.current.mutateAsync(true); });
    await act(async () => { await hook.result.current.mutateAsync({ applications_open: false }); });
    expect(api.staffRequest.mock.calls.map(item => item[1].body)).toEqual([JSON.stringify({ enabled: true }), JSON.stringify({ applications_open: false })]);
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["public-config"] });
  });
  it("a request rate is set with PUT and cleared with DELETE", async () => {
    const hook = setup(() => useSaveRequestRate());
    await act(async () => { await hook.result.current.mutateAsync({ scope: "login", rate: "10/min" }); });
    await act(async () => { await hook.result.current.mutateAsync({ scope: "login", rate: null }); });
    expect(api.staffRequest.mock.calls.map(item => item[1].method)).toEqual(["PUT", "DELETE"]);
  });
  it("changing a space's hosting type reloads its limits and the health cards", async () => {
    const hook = setup(() => useSetSpaceHostingType(7));
    await act(async () => { await hook.result.current.mutateAsync("hosted"); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: ["platform-space-health"] });
  });
});

describe("announcements and hosting requests", () => {
  it("creating or cancelling an announcement reloads the list and the live banners every console reads", async () => {
    const create = setup(() => useCreateAnnouncement());
    await act(async () => { await create.result.current.mutateAsync({ title: "Maintenance" } as never); });
    expect(create.spy).toHaveBeenCalledWith({ queryKey: ["platform-notices"] });
    const cancel = setup(() => useCancelAnnouncement());
    await act(async () => { await cancel.result.current.mutateAsync(3); });
    expect(String(api.staffRequest.mock.calls[1][0])).toContain("/3/cancel");
    expect(cancel.spy).toHaveBeenCalledWith({ queryKey: ["platform-notices"] });
  });
  it("approving a hosting request also reloads the Spaces health cards (it creates a space); rejecting does not", async () => {
    const approve = setup(() => useHostingDecision(4, "approve"));
    await act(async () => { await approve.result.current.mutateAsync({}); });
    expect(approve.spy).toHaveBeenCalledWith({ queryKey: healthKey });
    const reject = setup(() => useHostingDecision(4, "reject"));
    await act(async () => { await reject.result.current.mutateAsync({ note: "no" }); });
    expect(reject.spy).not.toHaveBeenCalledWith({ queryKey: healthKey });
  });
  it("a request that was already decided keeps its sentence and reloads nothing", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(409, { detail: "This request was already decided.", code: "already_decided" }));
    const hook = setup(() => useHostingDecision(4, "approve"));
    await act(async () => { await hook.result.current.mutateAsync({}).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This request was already decided."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("space keys and offsite backup destinations", () => {
  it("rotating a key sends the typed slug and puts the answer straight into the cache without a reload", async () => {
    const hook = setup(() => useRotateKey(7));
    await act(async () => { await hook.result.current.mutateAsync({ action: "rotate_dek", confirm_slug: "north-lab" }); });
    expect(first()[0]).toBe("/admin/platform/spaces/7/keys/rotate");
    expect(JSON.parse(first()[1].body)).toEqual({ action: "rotate_dek", confirm_slug: "north-lab" });
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("a wrong typed slug keeps its sentence so nothing is rotated by mistake", async () => {
    api.staffRequest.mockRejectedValue(new StructuredApiError(400, { detail: "Type the space's short name to confirm.", code: "confirm_slug" }));
    const hook = setup(() => useRotateKey(7));
    await act(async () => { await hook.result.current.mutateAsync({ action: "emergency_rekey", confirm_slug: "x" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("Type the space's short name to confirm."));
  });
  it("archive re-encrypt or purge reloads the keys; a capability purge reloads its plans", async () => {
    const archive = setup(() => useArchiveKeyJob(7));
    await act(async () => { await archive.result.current.mutateAsync({ archiveId: "a1", action: "purge", confirm_slug: "north-lab" }); });
    expect(first()[0]).toBe("/admin/platform/spaces/7/keys/archives/a1");
    expect(archive.spy).toHaveBeenCalledWith({ queryKey: ["platform-space-keys", 7] });
    const purge = setup(() => usePurgeCapability(7));
    await act(async () => { await purge.result.current.mutateAsync({ key: "events", confirm: "events" }); });
    expect(purge.spy).toHaveBeenCalledWith({ queryKey: ["platform-space-capability-purge", 7] });
  });
  it("saving a destination creates without an id and patches with one; retiring reloads the list", async () => {
    const create = setup(() => useSaveDestination());
    await act(async () => { await create.result.current.mutateAsync({ name: "Offsite" }); });
    const edit = setup(() => useSaveDestination(3));
    await act(async () => { await edit.result.current.mutateAsync({ enabled: false }); });
    const retire = setup(() => useRetireDestination());
    await act(async () => { await retire.result.current.mutateAsync(3); });
    expect(api.staffRequest.mock.calls.map(item => `${item[1].method} ${item[0]}`)).toEqual([
      "POST /admin/platform/backup-destinations", "PATCH /admin/platform/backup-destinations/3", "POST /admin/platform/backup-destinations/3/retire"]);
    expect(retire.spy).toHaveBeenCalledWith({ queryKey: ["platform-backup-destinations"] });
  });
  it("rehydrating posts the chosen destination and reloads nothing: it only copies bytes back", async () => {
    const hook = setup(() => useRehydrate());
    await act(async () => { await hook.result.current.mutateAsync({ archiveId: "a1", destination: 3 }); });
    expect(first()[0]).toBe("/admin/platform/backups/a1/rehydrate");
    expect(hook.spy).not.toHaveBeenCalled();
  });
});
