import { channelKeys, useRevokeEndpoint, useSaveChannel, useSavePlatformPreferences, useSavePreferences, useStartChallenge, useTestChannel, useVerifyChallenge } from "../channelsApi";
import { reminderKey, useSaveReminderSettings } from "../reminderMessagingApi";
import { smsConsentKey, useSaveSmsConsent } from "../smsConsentApi";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { PropsWithChildren } from "react";
import { apiError } from "../../../lib/api/errors";

const { staffRequest, memberRequest, publicV1Request } = vi.hoisted(() => ({
  staffRequest: vi.fn(), memberRequest: vi.fn(), publicV1Request: vi.fn(),
}));
vi.mock("../../../lib/api", async original => ({ ...await original<object>(), staffRequest, memberRequest, publicV1Request }));
beforeEach(() => { staffRequest.mockReset(); memberRequest.mockReset(); publicV1Request.mockReset(); });

function setup() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const wrapper = ({ children }: PropsWithChildren) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  return { client, invalidate, wrapper };
}


const space = 5;
const channelRoute = "/integrations/makerspace/5";
const personal = channelRoute + "/personal";
const channelPatch = { personal_enabled: true };
const challenge = { channel: "slack" as const, consent: true as const, consent_version: "2026-10-16" };
const prefs = { preferences: [{ category: "loans", channels: ["email"], email_fallback: true }] };

it("sends only the channel patch and refreshes the space contract", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useSaveChannel(space, "email"), { wrapper });
  staffRequest.mockResolvedValue({});
  await result.current.mutateAsync(channelPatch);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(channelRoute + "/channels/email", {
    method: "PATCH", body: JSON.stringify(channelPatch),
  });
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["notify-contract", space] });
});

it.each(["mattermost", "discord"] as const)("updates %s installation with write-only credentials and returns its new generation", async channel => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useSaveChannel(space, channel), { wrapper });
  const credentials = { bot_token: "replacement" };
  staffRequest.mockImplementation(async path => path.endsWith("/installation") ? { generation: 4 } : { generation: 3, credentials_set: true });
  await expect(result.current.mutateAsync({ credentials })).resolves.toEqual({ generation: 4, credentials_set: true });
  expect(staffRequest.mock.calls).toEqual([
    [channelRoute + "/channels/" + channel, { method: "PATCH", body: JSON.stringify({ credentials }) }],
    [channelRoute + "/" + channel + "/installation", { method: "POST", body: JSON.stringify(credentials) }],
  ]);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: ["notify-contract", space] });
});

it("tracks a failed diagnostic outcome and invalidates the personal deliveries", async () => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useTestChannel(space), { wrapper });
  const outcome = { accepted: false, provider_id: "", retryable: false, error_code: "not_configured", sanitized_error: "not_configured" };
  staffRequest.mockResolvedValue(outcome);
  await expect(result.current.mutateAsync({ channel: "telegram", room_id: 8 })).resolves.toEqual(outcome);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(channelRoute + "/channels-test", {
    method: "POST", body: '{"channel":"telegram","room_id":8}',
  });
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: channelKeys.personal(space) });
});

it.each([false, true])("routes challenge start, code/state proof and revocation through the selected session member=%s", async member => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => ({
    start: useStartChallenge(space, member), verify: useVerifyChallenge(space, member), revoke: useRevokeEndpoint(space, member),
  }), { wrapper });
  const transport = member ? memberRequest : staffRequest;
  transport.mockResolvedValue({});
  await result.current.start.mutateAsync(challenge);
  expect(invalidate).not.toHaveBeenCalled();
  await result.current.verify.mutateAsync({ challengeId: 3, code: "012345" });
  await result.current.verify.mutateAsync({ challengeId: 4, state: "callback-state" });
  await result.current.revoke.mutateAsync(6);
  expect(transport.mock.calls).toEqual([
    [personal + "/endpoints/start", { method: "POST", body: JSON.stringify(challenge) }],
    [personal + "/challenges/3/verify", { method: "POST", body: '{"code":"012345"}' }],
    [personal + "/challenges/4/verify", { method: "POST", body: '{"state":"callback-state"}' }],
    [personal + "/endpoints/6", { method: "DELETE" }],
  ]);
  expect(member ? staffRequest : memberRequest).not.toHaveBeenCalled();
  expect(invalidate.mock.calls).toEqual(Array.from({ length: 3 }, () => [{ queryKey: channelKeys.personal(space) }]));
});

it.each([
  ["start", 400, undefined, { channel: ["Personal delivery is disabled."] }, "Personal delivery is disabled."],
  ["start", 400, undefined, { channel: ["This notification module is disabled."] }, "This notification module is disabled."],
  ["start", 400, undefined, { phone_number: ["Use an E.164 phone number."] }, "Use an E.164 phone number."],
  ["verify", 400, undefined, { proof: ["This connection is no longer valid."] }, "This connection is no longer valid."],
  ["verify", 400, undefined, { proof: ["Invalid or expired proof."] }, "Invalid or expired proof."],
  ["verify", 404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
  ["preferences", 400, undefined, { channels: ["Choose channels enabled by this makerspace for the category."] }, "Choose channels enabled by this makerspace for the category."],
  ["revoke", 404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
] as const)("preserves personal %s refusal %s %s without refreshing the recipient cache", async (action, status, code, body, message) => {
  const { wrapper, invalidate } = setup();
  const { result } = renderHook(() => ({
    start: useStartChallenge(space, true), verify: useVerifyChallenge(space, true),
    revoke: useRevokeEndpoint(space, true), save: useSavePreferences(space, true),
  }), { wrapper });
  memberRequest.mockRejectedValue(apiError(status, { ...body, code }));
  const calls = {
    start: () => result.current.start.mutateAsync(challenge),
    verify: () => result.current.verify.mutateAsync({ challengeId: 3, code: "012345" }),
    preferences: () => result.current.save.mutateAsync([{ category: "loans", channels: ["slack"], email_fallback: true }]),
    revoke: () => result.current.revoke.mutateAsync(8),
  };
  await expect(calls[action]()).rejects.toMatchObject({ status, code, message });
  expect(memberRequest).toHaveBeenCalledTimes(1);
  expect(invalidate).not.toHaveBeenCalled();
});

it("writes personal and platform choices without read-only projection fields and updates the cache", async () => {
  const { client, invalidate, wrapper } = setup();
  const { result } = renderHook(() => ({
    save: useSavePreferences(space, true), platform: useSavePlatformPreferences(space, true),
  }), { wrapper });
  memberRequest.mockResolvedValue(prefs);
  await result.current.save.mutateAsync([{ category: "loans", channels: ["email"], email_fallback: true, available_channels: ["email"] }]);
  expect(client.getQueryData(channelKeys.preferences(space))).toEqual(prefs);
  await result.current.platform.mutateAsync({ optional_notice: false });
  expect(memberRequest.mock.calls).toEqual([
    [personal + "/preferences", { method: "PUT", body: JSON.stringify(prefs) }],
    [personal + "/preferences", { method: "PUT", body: '{"preferences":[],"platform_preferences":{"optional_notice":false}}' }],
  ]);
  expect(invalidate).toHaveBeenCalledWith({ queryKey: channelKeys.personal(space) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["notify-contract"], predicate: expect.any(Function) });
});

it.each([
  [403, "permission_denied", "Channel settings require a Space Manager.", "Channel settings require a Space Manager."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
  [404, "module_disabled", "This module is disabled.", "This module is disabled."],
  [423, "space_read_only", "Read only.", "This space is read-only: you can view and export, but nothing new can be created."],
  [503, "unavailable", "Channel settings are unavailable.", "Channel settings are unavailable."],
] as const)("preserves channel write status %s and code %s without changing caches", async (status, code, detail, message) => {
  const { invalidate, wrapper } = setup();
  const { result } = renderHook(() => useSaveChannel(space, "email"), { wrapper });
  staffRequest.mockRejectedValue(apiError(status, { code, detail }));
  await expect(result.current.mutateAsync(channelPatch)).rejects.toMatchObject({ status, code, message });
  expect(invalidate).not.toHaveBeenCalled();
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith(channelRoute + "/channels/email", { method: "PATCH", body: '{"personal_enabled":true}' });
});

it("patches reminder routing and wording, then replaces the reminder settings cache", async () => {
  const { client, wrapper } = setup();
  const { result } = renderHook(() => useSaveReminderSettings(space), { wrapper });
  const input = { routing: { grace_ending_enabled: false }, wording: { grace_ending: { email_subject: "Grace period", email_body: "Your grace period ends soon.", short_text: "Grace period ending" } } };
  const saved = { routing: input.routing, kinds: [] };
  staffRequest.mockResolvedValue(saved);
  await result.current.mutateAsync(input);
  expect(staffRequest).toHaveBeenCalledExactlyOnceWith("/admin/makerspace/5/reminder-messaging", { method: "PATCH", body: JSON.stringify(input) });
  expect(client.getQueryData(reminderKey(space))).toEqual(saved);
});

it.each([
  [400, undefined, { routing: { fallback_order: ["List each channel once."] } }, "List each channel once."],
  [404, "module_disabled", { detail: "Notifications are turned off for this makerspace." }, "Notifications are turned off for this makerspace."],
  [403, "permission_denied", { detail: "You do not have permission to perform this action." }, "You do not have permission to perform this action."],
  [404, "not_found", { detail: "Not found." }, "This item doesn't exist or you can't access it."],
  [503, "unavailable", { detail: "Reminder settings unavailable." }, "Reminder settings unavailable."],
] as const)("preserves reminder refusal or outage %s %s and keeps the last settings", async (status, code, body, message) => {
  const { client, invalidate, wrapper } = setup();
  client.setQueryData(reminderKey(space), { kinds: [] });
  const { result } = renderHook(() => useSaveReminderSettings(space), { wrapper });
  staffRequest.mockRejectedValue(apiError(status, { ...body, code }));
  await expect(result.current.mutateAsync({ routing: { grace_ending_enabled: false } })).rejects.toMatchObject({ status, code, message });
  expect(client.getQueryData(reminderKey(space))).toEqual({ kinds: [] });
  expect(invalidate).not.toHaveBeenCalled();
});

it.each([false, true])("writes SMS opt-in and withdrawal and refreshes only the session cache member=%s", async member => {
  const { client, invalidate, wrapper } = setup();
  const { result } = renderHook(() => useSaveSmsConsent(space, member), { wrapper });
  const transport = member ? memberRequest : staffRequest;
  transport.mockImplementation(async (_path, init) => ({ sms: { consented: JSON.parse(init.body).action === "opted_in" } }));
  for (const [allowed, action] of [[true, "opted_in"], [false, "opted_out"]] as const) {
    await result.current.mutateAsync(allowed);
    expect(transport).toHaveBeenLastCalledWith("/me/messaging/consent", {
      method: "POST", body: JSON.stringify({ makerspace: space, channel: "sms", action }),
    });
    expect(client.getQueryData(smsConsentKey(space))).toEqual({ sms: { consented: allowed } });
  }
  expect(transport).toHaveBeenCalledTimes(2);
  expect(member ? staffRequest : memberRequest).not.toHaveBeenCalled();
  expect(invalidate.mock.calls).toEqual([[{ queryKey: channelKeys.personal(space) }], [{ queryKey: channelKeys.personal(space) }]]);
});

it("keeps previous SMS consent when phone verification is refused", async () => {
  const { client, invalidate, wrapper } = setup();
  const previous = { sms: { consented: false } };
  client.setQueryData(smsConsentKey(space), previous);
  const { result } = renderHook(() => useSaveSmsConsent(space), { wrapper });
  memberRequest.mockRejectedValue(apiError(409, { code: "phone_unverified", detail: "Verify your phone before opting in." }));
  await expect(result.current.mutateAsync(true)).rejects.toMatchObject({ status: 409, code: "phone_unverified", message: "Verify your phone before opting in." });
  expect(client.getQueryData(smsConsentKey(space))).toEqual(previous);
  expect(invalidate).not.toHaveBeenCalled();
});
