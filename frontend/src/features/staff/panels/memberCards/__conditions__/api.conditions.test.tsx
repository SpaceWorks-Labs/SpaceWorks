import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { staffRequest, staffRequestBlob } from "../../../../../lib/api";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { memberCardKeys, useIssueCard, usePrintCard, usePrintSheet, useReissueCard, useResolveCard, useRevokeCard } from "../api";
import type { MemberCard } from "../types";

vi.mock("../../../../../lib/api", () => ({ staffRequest: vi.fn(), staffRequestBlob: vi.fn() }));
const request = vi.mocked(staffRequest);
beforeEach(() => { request.mockReset(); vi.mocked(staffRequestBlob).mockReset(); });
afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks(); });

function setup<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { ...renderHook(hook, { wrapper }), client, invalidate };
}

const card = { id: 9, number_display: "LAB-9", card_number: 9 } as MemberCard;

it("issues, reissues and revokes with the exact body and refreshes both status tabs", async () => {
  const { result, invalidate } = setup(() => ({
    issue: useIssueCard(3), reissue: useReissueCard(3), revoke: useRevokeCard(3),
  }));
  request.mockResolvedValue(card);
  await act(async () => {
    await result.current.issue.mutateAsync({ membershipId: 4, printedName: "Asha Rao" });
    await result.current.reissue.mutateAsync({ cardId: 9, reason: "lost" });
    await result.current.revoke.mutateAsync({ cardId: 9, reason: "other", note: "Asked to revoke" });
  });
  expect(request.mock.calls).toEqual([
    ["/admin/makerspaces/3/member-cards/4/issue", { method: "POST", body: JSON.stringify({ printed_name: "Asha Rao" }) }],
    ["/admin/member-cards/9/reissue", { method: "POST", body: JSON.stringify({ reason: "lost" }) }],
    ["/admin/member-cards/9/revoke", { method: "POST", body: JSON.stringify({ reason: "other", note: "Asked to revoke" }) }],
  ]);
  for (const status of ["active", "revoked"] as const) {
    expect(invalidate.mock.calls.filter(([query]) => JSON.stringify(query?.queryKey) === JSON.stringify(memberCardKeys.list(3, status)))).toHaveLength(3);
  }
});

it("downloads the single card and selected or all sheets without invalidating card lists", async () => {
  const { result, invalidate } = setup(() => ({ one: usePrintCard(), sheet: usePrintSheet(3) }));
  const blob = new Blob(["PDF"], { type: "application/pdf" });
  const create = vi.fn().mockReturnValue("blob:test");
  const revoke = vi.fn();
  vi.stubGlobal("URL", class extends URL { static createObjectURL = create; static revokeObjectURL = revoke; });
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
  vi.mocked(staffRequestBlob).mockResolvedValue(blob);
  await act(async () => {
    await result.current.one.mutateAsync(card);
    await result.current.sheet.mutateAsync([9]);
    await result.current.sheet.mutateAsync([]);
  });
  expect(vi.mocked(staffRequestBlob).mock.calls).toEqual([
    ["/admin/member-cards/9/print.pdf", { method: "POST" }],
    ["/admin/makerspaces/3/member-cards.pdf", { method: "POST", body: JSON.stringify({ preset: "sheet", card_ids: [9] }) }],
    ["/admin/makerspaces/3/member-cards.pdf", { method: "POST", body: JSON.stringify({ preset: "sheet" }) }],
  ]);
  expect(names).toEqual(["member-card-LAB-9.pdf", "member-cards-3.pdf", "member-cards-3.pdf"]);
  expect(revoke).toHaveBeenCalledTimes(3);
  expect(invalidate).not.toHaveBeenCalled();
});

it.each(["ok", "revoked", "inactive"] as const)("keeps a %s scan result out of the query cache", async outcome => {
  const { result, client } = setup(() => useResolveCard(3));
  request.mockResolvedValue({ outcome });
  await act(async () => { await expect(result.current.mutateAsync("  desk-token  ")).resolves.toEqual({ outcome }); });
  expect(request).toHaveBeenCalledExactlyOnceWith("/admin/makerspaces/3/member-cards/resolve", {
    method: "POST", body: JSON.stringify({ payload: "desk-token" }),
  });
  expect(client.getQueryCache().getAll()).toEqual([]);
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  [503, "service_unavailable", "Card service unavailable.", "Card service unavailable."],
] as const)("preserves %s %s without invalidating lists after a refused reissue", async (status, code, detail, message) => {
  const { result, invalidate } = setup(() => useReissueCard(3));
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  await act(async () => {
    await expect(result.current.mutateAsync({ cardId: 9, reason: "lost" })).rejects.toMatchObject({ status, code, message });
  });
  expect(invalidate).not.toHaveBeenCalled();
});
