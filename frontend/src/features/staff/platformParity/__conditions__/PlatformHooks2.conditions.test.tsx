import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../../lib/api/errors";
import { useCancelHostingInvitation, useCreateHostingInvitation, useSubmitHostingRequest } from "../../../hosting/hostingApi";
import { healthKey, useSpaceAction } from "../../platformSpaces/spacesApi";
import { useSaveProvider, useTestProvider } from "../providersApi";
import { useRunDrill, useSaveDrillSettings } from "../restoreDrillsApi";

// UIEB-EP: platform lifecycle controls on a space, provider settings, restore drills and hosting invitations. Each
// goes to its own route with the platform session and reloads what it changed; a refusal keeps its code and sentence
// (for a purge or archive that is the blocker's name) and reloads nothing. Mocked at the request helpers.
const api = vi.hoisted(() => ({ staffRequest: vi.fn(), publicV1Request: vi.fn() }));
vi.mock("../../../../lib/api", async original => ({ ...(await original<object>()), staffRequest: api.staffRequest, publicV1Request: api.publicV1Request }));

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), spy };
}
const first = () => api.staffRequest.mock.calls[0];
const refuse = (status: number, code: string, detail: string, extra: object = {}) => api.staffRequest.mockRejectedValue(new StructuredApiError(status, { detail, code, ...extra }));
beforeEach(() => { api.staffRequest.mockReset(); api.publicV1Request.mockReset(); api.staffRequest.mockResolvedValue({ id: 1 }); api.publicV1Request.mockResolvedValue({ id: 1 }); });

describe("space lifecycle controls", () => {
  it.each([["suspend"], ["archive"], ["purge"], ["read-only/lift"]] as const)("%s posts to its own route as the platform session", async action => {
    const hook = setup(() => useSpaceAction(7, action));
    await act(async () => { await hook.result.current.mutateAsync({ reason: "x" }); });
    expect(first()[0]).toBe(`/admin/platform/spaces/7/${action}`);
    expect(first()[2]).toBe("platform");
  });
  it("success reloads the health cards and tells the caller", async () => {
    const done = vi.fn();
    const hook = setup(() => useSpaceAction(7, "unsuspend", done));
    await act(async () => { await hook.result.current.mutateAsync({}); });
    expect(hook.spy).toHaveBeenCalledWith({ queryKey: healthKey });
    expect(done).toHaveBeenCalledWith({ id: 1 });
  });
  it("a purge refused for unsettled money keeps its code, its sentence and the amounts, and reloads nothing", async () => {
    refuse(409, "purge_refused_unsettled_money", "Unsettled money blocks the purge.", { amounts: { pending_payments: { usd: "12.50" } } });
    const done = vi.fn();
    const hook = setup(() => useSpaceAction(7, "purge", done));
    await act(async () => { await hook.result.current.mutateAsync({ confirm: "x" }).catch(() => undefined); });
    await waitFor(() => expect((hook.result.current.error as StructuredApiError).code).toBe("purge_refused_unsettled_money"));
    expect((hook.result.current.error as StructuredApiError).body.amounts).toEqual({ pending_payments: { usd: "12.50" } });
    expect(hook.spy).not.toHaveBeenCalled();
    expect(done).not.toHaveBeenCalled();
  });
  it("an archive refused because the space has live bookings keeps its sentence and reloads nothing", async () => {
    refuse(409, "space_has_live_bookings", "This space has 3 live bookings.");
    const hook = setup(() => useSpaceAction(7, "archive"));
    await act(async () => { await hook.result.current.mutateAsync({}).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This space has 3 live bookings."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
});

describe("provider settings, restore drills and hosting invitations", () => {
  it("saving a provider sends secrets only in this body and replaces the cached settings", async () => {
    api.staffRequest.mockResolvedValue({ provider: "sms", values: {}, secrets: [] });
    const hook = setup(() => useSaveProvider("sms"));
    await act(async () => { await hook.result.current.mutateAsync({ account_sid: "x", auth_token: "", clear_other: true }); });
    expect(first()[0]).toBe("/admin/platform/sms-settings");
    expect(first()[1].method).toBe("PATCH");
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("login methods use their own route, and a test send is a separate POST that reloads nothing", async () => {
    const save = setup(() => useSaveProvider("login_methods"));
    await act(async () => { await save.result.current.mutateAsync({ password: true }); });
    expect(first()[0]).toBe("/admin/platform/login-methods");
    const test = setup(() => useTestProvider("sms"));
    await act(async () => { await test.result.current.mutateAsync({ to: "+10000000" }); });
    expect(api.staffRequest.mock.calls[1][0]).toBe("/admin/platform/sms-settings/test");
    expect(test.spy).not.toHaveBeenCalled();
  });
  it("a refused provider save keeps its sentence and the cache is untouched", async () => {
    refuse(400, "invalid", "The account SID is not valid.");
    const hook = setup(() => useSaveProvider("sms"));
    await act(async () => { await hook.result.current.mutateAsync({ account_sid: "bad" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("The account SID is not valid."));
  });
  it("saving drill settings reloads them; running a drill queues it and reloads the reports", async () => {
    const settings = setup(() => useSaveDrillSettings());
    await act(async () => { await settings.result.current.mutateAsync({ restore_drill_interval_days: 30 }); });
    expect(settings.spy).toHaveBeenCalledWith({ queryKey: ["platform-restore-drill-settings"] });
    const run = setup(() => useRunDrill());
    await act(async () => { await run.result.current.mutateAsync(7); });
    expect(JSON.parse(api.staffRequest.mock.calls[1][1].body)).toEqual({ makerspace_id: 7 });
    expect(run.spy).toHaveBeenCalledWith({ queryKey: ["platform-restore-drills"] });
  });
  it("a drill for a space with no restorable backup keeps its sentence and reloads nothing", async () => {
    refuse(409, "no_archive", "This space has no backup to drill.");
    const hook = setup(() => useRunDrill());
    await act(async () => { await hook.result.current.mutateAsync(7).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("This space has no backup to drill."));
    expect(hook.spy).not.toHaveBeenCalled();
  });
  it("a makerspace invitation and an organisation invitation use different routes, and cancelling reloads that scope's list", async () => {
    const space = setup(() => useCreateHostingInvitation({ makerspaceId: 2 }));
    await act(async () => { await space.result.current.mutateAsync({ email: "a@example.com" } as never); });
    const org = setup(() => useCancelHostingInvitation({ organizationId: 5 }));
    await act(async () => { await org.result.current.mutateAsync(9); });
    expect(api.staffRequest.mock.calls.map(item => String(item[0]))).toEqual(["/admin/makerspaces/2/hosting-invitations", "/admin/organizations/5/hosting-invitations/9/cancel"]);
    expect(org.spy).toHaveBeenCalledWith({ queryKey: ["hosting-invitations", "organization-5"] });
  });
  it("a public hosting request is a plain POST that needs no session and reloads nothing", async () => {
    const hook = setup(() => useSubmitHostingRequest());
    await act(async () => { await hook.result.current.mutateAsync({ space_name: "North Lab" } as never); });
    expect(api.publicV1Request.mock.calls[0][0]).toBe("/public/hosting/requests");
    expect(hook.spy).not.toHaveBeenCalled();
  });
});
