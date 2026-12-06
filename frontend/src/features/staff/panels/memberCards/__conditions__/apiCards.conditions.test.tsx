import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { staffRequest, staffRequestBlob } from "../../../../../lib/api";
import { StructuredApiError } from "../../../../../lib/api/errors";
import { useCreateCardOverride, useDownloadCard, useEmailCard, useRemoveCardOverride, useRequestPhoto, useSaveMemberCardSettings } from "../apiCards";
import type { CardDesign } from "../../../../../components/card-designer/cardTypes";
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

const card = { id: 9, card_number: 9, number_display: "LAB-9" } as MemberCard;
const design = { id: 12 } as CardDesign;
const path = "/admin/makerspaces/3";
const cardPath = "/admin/member-cards/9";

it("saves settings, queues one email and requests a replacement photo through their own routes", async () => {
  const { result, client, invalidate } = setup(() => ({
    settings: useSaveMemberCardSettings(3), email: useEmailCard(), photo: useRequestPhoto(3),
  }));
  const settings = { public_verify: true };
  request.mockResolvedValueOnce(settings).mockResolvedValueOnce({ queued: true }).mockResolvedValueOnce({});
  await act(async () => {
    await result.current.settings.mutateAsync(settings);
    await expect(result.current.email.mutateAsync(card)).resolves.toEqual({ queued: true });
    await result.current.photo.mutateAsync({ card, reason: "Photo out of date" });
  });
  expect(request.mock.calls).toEqual([
    [`${path}/member-card-settings`, { method: "PUT", body: JSON.stringify(settings) }],
    [`${cardPath}/email`, { method: "POST" }],
    [`${cardPath}/photo-request`, { method: "POST", body: JSON.stringify({ reason: "Photo out of date" }) }],
  ]);
  expect(client.getQueryData(["member-card-settings", 3])).toEqual(settings);
  expect(invalidate.mock.calls).toEqual([[{ queryKey: ["member-cards", 3] }]]);
});

it("downloads either the PDF or PNG front face without changing caches", async () => {
  const { result, invalidate } = setup(useDownloadCard);
  vi.mocked(staffRequestBlob).mockResolvedValue(new Blob(["download"]));
  vi.stubGlobal("URL", class extends URL { static createObjectURL = vi.fn().mockReturnValue("blob:test"); static revokeObjectURL = vi.fn(); });
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) { names.push(this.download); });
  await act(async () => {
    await result.current.mutateAsync({ card, format: "pdf" });
    await result.current.mutateAsync({ card, format: "png" });
  });
  expect(vi.mocked(staffRequestBlob).mock.calls).toEqual([
    [`${cardPath}/download?format=pdf&side=front`], [`${cardPath}/download?format=png&side=front`],
  ]);
  expect(names).toEqual(["member-card-LAB-9.pdf", "member-card-LAB-9.png"]);
  expect(invalidate).not.toHaveBeenCalled();
});

it("creates both override targets and archives, restores or deletes a design", async () => {
  const { result, invalidate } = setup(() => ({ create: useCreateCardOverride(3), remove: useRemoveCardOverride(3) }));
  request.mockResolvedValue(design);
  await act(async () => {
    await result.current.create.mutateAsync({ title_id: 7 });
    await result.current.create.mutateAsync({ plan_id: 8 });
    await result.current.remove.mutateAsync({ design, action: "archive" });
    await result.current.remove.mutateAsync({ design, action: "unarchive" });
    await result.current.remove.mutateAsync({ design, action: "delete" });
  });
  expect(request.mock.calls).toEqual([
    [`${path}/card-designs`, { method: "POST", body: JSON.stringify({ domain: "member_cards", title_id: 7 }) }],
    [`${path}/card-designs`, { method: "POST", body: JSON.stringify({ domain: "member_cards", plan_id: 8 }) }],
    ["/admin/card-designs/12/archive", { method: "POST" }],
    ["/admin/card-designs/12/unarchive", { method: "POST" }],
    ["/admin/card-designs/12", { method: "DELETE" }],
  ]);
  expect(invalidate.mock.calls).toEqual(Array.from({ length: 5 }, () => [
    [{ queryKey: ["member-card-designs", 3] }], [{ queryKey: ["title-cards", 3] }],
  ]).flat());
});

it.each([
  [400, "invalid", "This card was emailed in the last 10 minutes, the daily limit was reached, or the holder has no email address.", "This card was emailed in the last 10 minutes, the daily limit was reached, or the holder has no email address."],
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "Email is turned off for this space.", "Email is turned off for this space."],
  [503, "service_unavailable", "Card email is unavailable.", "Card email is unavailable."],
] as const)("preserves a %s %s email response without changing card state", async (status, code, detail, message) => {
  const { result, invalidate } = setup(useEmailCard);
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  await act(async () => {
    await expect(result.current.mutateAsync(card)).rejects.toMatchObject({ status, code, message });
  });
  expect(request).toHaveBeenCalledExactlyOnceWith(`${cardPath}/email`, { method: "POST" });
  expect(invalidate).not.toHaveBeenCalled();
});
