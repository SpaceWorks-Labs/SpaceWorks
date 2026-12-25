import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError, memberRequest } from "../../../../lib/api";
import { act, renderHook } from "@testing-library/react";
import { answerLeaveThen, registerUnsavedWork } from "../../../../lib/unsavedWork";
import { myCardsKey, useAcceptInvite, useEmailMyCard, useRotateCheckLink, useSaveCardSettings, useWalletPass,
  type CardSettings, type MyCard } from "../api";

vi.mock("../../../../lib/api", async (importOriginal) => ({
  ...await importOriginal<typeof import("../../../../lib/api")>(), memberRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
beforeEach(() => { request.mockReset(); });

const card = { id: 4, kind: "event_card" } as MyCard;
const path = "/member/cards/event_card/4";
const stored: CardSettings = { verify_show_name: true, verify_show_photo: false, extras_opted_in: false, blood_group: "",
  emergency_contact_name: "", emergency_contact_phone: "", public_check_on: true, email_format: "png" };

function mount<T>(hook: () => T) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return { client, ...renderHook(hook, { wrapper: ({ children }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> }) };
}

it("patches card privacy settings and caches the server response for that card", async () => {
  request.mockResolvedValue(stored);
  const { client, result } = mount(() => useSaveCardSettings(card));
  await act(async () => { await result.current.mutateAsync({ verify_show_name: true }); });
  expect(request.mock.calls).toEqual([[path + "/settings", { method: "PATCH", body: '{"verify_show_name":true}' }]]);
  expect(client.getQueryData(["member", "card-settings", "event_card", 4])).toEqual(stored);
});

it("rotates the check link and invalidates the card list", async () => {
  request.mockResolvedValue({ check_url: "https://files.example.test/check" });
  const { client, result } = mount(() => useRotateCheckLink(card));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  await act(async () => { await result.current.mutateAsync(); });
  expect(request.mock.calls).toEqual([[path + "/rotate-link", { method: "POST" }]]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: myCardsKey });
});

it("emails the default or requested card format with the exact body", async () => {
  request.mockResolvedValue({});
  const { result } = mount(useEmailMyCard);
  await act(async () => { await result.current.mutateAsync({ card }); });
  await act(async () => { await result.current.mutateAsync({ card, format: "png" }); });
  expect(request.mock.calls).toEqual([
    [path + "/email", { method: "POST" }],
    [path + "/email", { method: "POST", body: '{"format":"png"}' }],
  ]);
});

it("requests the wallet pass, reads the result, and opens it", async () => {
  request.mockImplementation(async (url) => url.endsWith("/result")
    ? { url: "#wallet-pass-ready" } : { id: 77, state: "succeeded", save_url: "", download_ready: true });
  const { result } = mount(() => useWalletPass(card));
  const hash = window.location.hash;
  try {
    await act(async () => { await result.current.mutateAsync("apple"); });
    expect(request.mock.calls).toEqual([
      [path + "/wallet/apple", { method: "POST" }],
      ["/member/card-jobs/77/result"],
    ]);
    expect(window.location.hash).toBe("#wallet-pass-ready");
  } finally {
    window.history.replaceState(null, "", window.location.pathname + window.location.search + hash);
  }
});

it("accepts the invite using the card ID and the supplied token", async () => {
  const receipt = { card_id: 4, status: "approved" };
  request.mockResolvedValue(receipt);
  const { result } = mount(useAcceptInvite);
  await act(async () => { await expect(result.current.mutateAsync({ card: 4, invite: "invite-proof" })).resolves.toEqual(receipt); });
  expect(request.mock.calls).toEqual([["/member/id-programme-invites/accept", {
    method: "POST", body: '{"card":4,"invite":"invite-proof"}',
  }]]);
});

it("keeps exact typed wallet API refusals for callers", async () => {
  const off = new StructuredApiError(404, { code: "module_disabled", detail: "Email is turned off for this space." });
  const absent = new StructuredApiError(404, { code: "not_found", detail: "Not found." });
  request.mockRejectedValueOnce(off).mockRejectedValueOnce(absent);
  const { result: email } = mount(useEmailMyCard);
  const { result: invite } = mount(useAcceptInvite);
  await act(async () => { await expect(email.current.mutateAsync({ card })).rejects.toMatchObject({
    status: 404, code: "module_disabled", message: "Email is turned off for this space.",
  }); });
  await act(async () => { await expect(invite.current.mutateAsync({ card: 4, invite: "invalid" })).rejects.toMatchObject({
    status: 404, code: "not_found", message: "This item doesn't exist or you can't access it.",
  }); });
  await waitFor(() => expect(invite.current.isError).toBe(true));
});

it("invalidates both printed views for the card whose link was rotated", async () => {
  request.mockResolvedValue({ check_url: "https://files.example.test/check" });
  const { client, result } = mount(() => useRotateCheckLink(card));
  const invalidate = vi.spyOn(client, "invalidateQueries");
  await act(async () => { await result.current.mutateAsync(); });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "card-image", "event_card", 4] });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "card-face", "event_card", 4] });
});

it("asks about unsaved text before Google's page replaces this one, never for Apple's file (leave-guard-r3 F5)", async () => {
  const asked = vi.fn();
  await new Promise(resolve => setTimeout(resolve, 520)); // The downloads of the tests before this one agreed to leave for 500 ms.
  const stop = [answerLeaveThen(asked), registerUnsavedWork(null)];
  const hash = window.location.hash;
  try {
    request.mockResolvedValue({ id: 78, state: "succeeded", save_url: "#google-pass", download_ready: false });
    const { result } = mount(() => useWalletPass(card));
    await act(async () => { await result.current.mutateAsync("google"); });
    expect(asked).toHaveBeenCalledOnce();
    expect(window.location.hash).toBe(hash);
    asked.mock.calls[0][0].go();
    expect(window.location.hash).toBe("#google-pass");
  } finally {
    stop.forEach(end => end());
    window.history.replaceState(null, "", window.location.pathname + window.location.search + hash);
  }
});
