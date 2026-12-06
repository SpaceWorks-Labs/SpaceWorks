import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { staffRequest } from "../../../lib/api";
import { apiError } from "../../../lib/api/errors";
import { organizationHoursKeys, useOrganizationHoursWrites } from "../organizationHoursApi";
import { staffCardKeys, useBulkIssueStaffCards, useIssueStaffCard, useReissueStaffCard, useRevokeStaffCard, useSaveStaffCardSettings } from "../panels/staffCards/api";
import { organizationKeys, useCreateOrganizationInvitation, useRevokeOrganizationInvitation, useUpdateOrganization } from "../organizationsApi";
import { effectiveKey, grantsKey, useSetLock, useUpdateGrants } from "../settingsAuthorityApi";

// Decisions 1121-1123: the write hooks behind three staff screens: what each sends, what it refreshes, and how a refusal surfaces.
vi.mock("../../../lib/api", async importOriginal => ({ ...(await importOriginal<typeof import("../../../lib/api")>()), staffRequest: vi.fn() }));

const request = vi.mocked(staffRequest);
function make() {
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const spy = vi.spyOn(queries, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={queries}>{children}</QueryClientProvider>;
  return { queries, spy, wrapper };
}
beforeEach(() => { request.mockReset(); request.mockResolvedValue({} as never); });

describe("an organization's hours bank (useOrganizationHoursWrites)", () => {
  it("saving the allowance and adding a grant send their bodies and refresh the bank and the ledger together", async () => {
    const { spy, wrapper } = make();
    const hook = renderHook(() => useOrganizationHoursWrites(9, 4), { wrapper });
    await act(async () => { await hook.result.current.saveAllowance.mutateAsync({ allowance_minutes: 600, period: "monthly" }); });
    expect(request.mock.calls[0][0]).toBe("/admin/makerspace/9/organizations/4/hours-bank/");
    expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ allowance_minutes: 600, period: "monthly" });
    expect(spy).toHaveBeenCalledWith({ queryKey: organizationHoursKeys.all });
    await act(async () => { await hook.result.current.adjust.mutateAsync({ entry: "grant", minutes: 60, reason: "Event help" }); });
    expect(String(request.mock.calls[1][0])).toBe("/admin/makerspace/9/organizations/4/hours-bank/ledger/");
    expect(spy).toHaveBeenCalledTimes(2);
  });
  it("a refused adjustment exposes the server's sentence and refreshes nothing", async () => {
    request.mockRejectedValue(apiError(409, { detail: "The adjustment would take the pool below zero." }));
    const { spy, wrapper } = make();
    const hook = renderHook(() => useOrganizationHoursWrites(9, 4), { wrapper });
    await act(async () => { await hook.result.current.adjust.mutateAsync({ entry: "adjust", minutes: -9999, reason: "x" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.adjust.error?.message).toBe("The adjustment would take the pool below zero."));
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("staff cards (staffCards api)", () => {
  it("issue, bulk issue, reissue and revoke each refresh the whole staff-card family and send the right body", async () => {
    const { spy, wrapper } = make();
    const issue = renderHook(() => useIssueStaffCard(9), { wrapper });
    await act(async () => { await issue.result.current.mutateAsync(5); });
    expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ membership_id: 5 });
    const bulk = renderHook(() => useBulkIssueStaffCards(9), { wrapper });
    await act(async () => { await bulk.result.current.mutateAsync([5, 6]); });
    expect(JSON.parse(String(request.mock.calls[1][1]?.body))).toEqual({ membership_ids: [5, 6] });
    const reissue = renderHook(() => useReissueStaffCard(9), { wrapper });
    await act(async () => { await reissue.result.current.mutateAsync(3); });
    expect(request.mock.calls[2][0]).toBe("/admin/staff-cards/3/reissue");
    const revoke = renderHook(() => useRevokeStaffCard(9), { wrapper });
    await act(async () => { await revoke.result.current.mutateAsync({ cardId: 3, reason: "lost" }); });
    expect(JSON.parse(String(request.mock.calls[3][1]?.body))).toEqual({ reason: "lost" });
    expect(spy).toHaveBeenCalledTimes(4);
    expect(spy).toHaveBeenCalledWith({ queryKey: staffCardKeys.all(9) });
  });
  it("a revoke with no reason sends an empty body, and a refused revoke refreshes nothing", async () => {
    const { spy, wrapper } = make();
    const revoke = renderHook(() => useRevokeStaffCard(9), { wrapper });
    await act(async () => { await revoke.result.current.mutateAsync({ cardId: 3, reason: "" }); });
    expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({});
    spy.mockClear();
    request.mockRejectedValue(apiError(409, { detail: "This card is already revoked." }));
    await act(async () => { await revoke.result.current.mutateAsync({ cardId: 3, reason: "lost" }).catch(() => undefined); });
    await waitFor(() => expect(revoke.result.current.error?.message).toBe("This card is already revoked."));
    expect(spy).not.toHaveBeenCalled();
  });
  it("saving the numbering settings replaces the cached settings with the saved ones, and a refusal keeps the old", async () => {
    const saved = { prefix: "ST", pattern: "{prefix}-{n}" };
    request.mockResolvedValueOnce(saved as never);
    const { queries, wrapper } = make();
    queries.setQueryData(staffCardKeys.settings(9), { prefix: "OLD", pattern: "x" });
    const hook = renderHook(() => useSaveStaffCardSettings(9), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ prefix: "ST", pattern: "{prefix}-{n}" }); });
    expect(queries.getQueryData(staffCardKeys.settings(9))).toEqual(saved);
    request.mockRejectedValue(apiError(400, { detail: "The prefix may use letters and digits only." }));
    await act(async () => { await hook.result.current.mutateAsync({ prefix: "!!", pattern: "x" }).catch(() => undefined); });
    expect(queries.getQueryData(staffCardKeys.settings(9))).toEqual(saved);
  });
});

describe("who may change which settings (settingsAuthorityApi)", () => {
  it("changing a grant stores the answer and refreshes authority, domain settings and public stats", async () => {
    const answer = { grants: [], candidates: { events: [], bookings: [], machines: [], inventory: [] } };
    request.mockResolvedValue(answer as never);
    const { queries, spy, wrapper } = make();
    const hook = renderHook(() => useUpdateGrants(9), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ module: "events", grantee_ids: [4] }); });
    expect(queries.getQueryData(grantsKey(9))).toEqual(answer);
    expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ module: "events", grantee_ids: [4] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["settings-authority", 9] });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["domain-settings", 9] });
    expect(effectiveKey(9)[0]).toBe("settings-authority");
  });
  it("a lock change refreshes what is editable; a refused one exposes the sentence", async () => {
    const { spy, wrapper } = make();
    const hook = renderHook(() => useSetLock(9), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ setting_key: "shop_policy_text", locked: true, note: "Policy review" }); });
    expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ setting_key: "shop_policy_text", locked: true, note: "Policy review" });
    expect(spy).toHaveBeenCalledWith({ queryKey: ["public-stats-settings", 9] });
    spy.mockClear();
    request.mockRejectedValue(apiError(403, { detail: "Only the Space Manager can lock settings." }));
    await act(async () => { await hook.result.current.mutateAsync({ setting_key: "x", locked: true }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("Only the Space Manager can lock settings."));
    expect(spy).not.toHaveBeenCalled();
  });
});

describe("organization edits (organizationsApi)", () => {
  it("renaming an organization refreshes the lists, its detail and its public page under the old and the new address", async () => {
    request.mockResolvedValue({ id: 4, slug: "new-slug" } as never);
    const { spy, wrapper } = make();
    const hook = renderHook(() => useUpdateOrganization(4, "old-slug"), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ slug: "new-slug" }); });
    expect(JSON.parse(String(request.mock.calls[0][1]?.body))).toEqual({ slug: "new-slug" });
    expect(spy).toHaveBeenCalledWith({ queryKey: organizationKeys.detail(4) });
    expect(spy).toHaveBeenCalledTimes(4);
  });
  it("a refused rename exposes the sentence and refreshes nothing", async () => {
    request.mockRejectedValue(apiError(409, { detail: "That address is taken." }));
    const { spy, wrapper } = make();
    const hook = renderHook(() => useUpdateOrganization(4, "old-slug"), { wrapper });
    await act(async () => { await hook.result.current.mutateAsync({ slug: "taken" }).catch(() => undefined); });
    await waitFor(() => expect(hook.result.current.error?.message).toBe("That address is taken."));
    expect(spy).not.toHaveBeenCalled();
  });
  it("creating and revoking an invitation each refresh only that organization's invitations", async () => {
    const { spy, wrapper } = make();
    const create = renderHook(() => useCreateOrganizationInvitation(4), { wrapper });
    await act(async () => { await create.result.current.mutateAsync({ governance_actions: [], granted_actions: ["manage_events"], expires_in_days: 7 }); });
    const revoke = renderHook(() => useRevokeOrganizationInvitation(4), { wrapper });
    await act(async () => { await revoke.result.current.mutateAsync(11); });
    expect(request.mock.calls[1][0]).toBe("/admin/organization-invitations/11/");
    expect(spy).toHaveBeenNthCalledWith(1, { queryKey: ["organizations", 4, "invitations"] });
    expect(spy).toHaveBeenNthCalledWith(2, { queryKey: ["organizations", 4, "invitations"] });
  });
});
