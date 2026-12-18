import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import type { ReactElement } from "react";
import { beforeEach, expect, it, vi } from "vitest";
import { apiError } from "../../../lib/api/errors";
import { ReminderMessagingPanel } from "../ReminderMessagingPanel";
import { SmsConsent } from "../SmsConsent";
import { channelKeys } from "../channelsApi";
import { reminderKey, type ReminderSettings } from "../reminderMessagingApi";
import { smsConsentKey, type AddressedConsents } from "../smsConsentApi";

const { memberRequest, staffRequest } = vi.hoisted(() => ({ memberRequest: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async original => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest, staffRequest,
}));

const space = 7;
const reminderPath = "/admin/makerspace/7/reminder-messaging";
const consentRead = "/me/messaging?makerspace=7";
const consentWrite = "/me/messaging/consent";
const reminder: ReminderSettings = {
  routing: { fallback_order: ["whatsapp", "sms"], grace_ending_enabled: true,
    payment_pending_after_hours: 48, application_waiting_after_days: 3 },
  available_channels: ["whatsapp", "sms"], placeholders: [], kinds: [], whatsapp_note: "",
};
const consent: AddressedConsents = {
  sms: { available: true, consented: false, phone_verified: true, phone_masked: "***0101", suppressed: false },
  whatsapp: { available: false, consented: false, phone_verified: false, phone_masked: "", suppressed: false },
};

beforeEach(() => { memberRequest.mockReset(); staffRequest.mockReset(); });

function mount(node: ReactElement) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>{node}</QueryClientProvider>);
  return client;
}

it("keeps the fallback draft after a 503 and retries the same reminder patch", async () => {
  const detail = "Reminder settings unavailable.";
  const fallback = ["sms", "whatsapp"];
  const saved = { ...reminder, routing: { ...reminder.routing, fallback_order: fallback } };
  const patch = vi.fn().mockRejectedValueOnce(apiError(503, { code: "unavailable", detail })).mockResolvedValue(saved);
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === reminderPath && init?.method === "PATCH") return patch(path, init);
    if (path === reminderPath && !init?.method) return reminder;
    throw new Error(`Unexpected reminder request: ${path}`);
  });
  const client = mount(<ReminderMessagingPanel makerspaceId={space} />);
  fireEvent.click(await screen.findByRole("button", { name: "Move WhatsApp down" }));
  fireEvent.click(screen.getByRole("button", { name: "Save fallback order" }));
  const alert = within(await screen.findByRole("alert"));
  const request = [reminderPath, { method: "PATCH", body: JSON.stringify({ routing: { fallback_order: fallback } }) }];
  expect(alert.getByText(detail)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "unavailable" });
  expect(client.getQueryData(reminderKey(space))).toEqual(reminder);
  expect(screen.getByRole("button", { name: "Move SMS up" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "Save fallback order" })).toBeEnabled();
  expect(patch.mock.calls).toEqual([request]);

  fireEvent.click(alert.getByRole("button", { name: "Retry" }));
  await waitFor(() => expect(client.getQueryData(reminderKey(space))).toEqual(saved));
  await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
  expect(patch.mock.calls).toEqual([request, request]);
});

it.each([
  [403, "permission_denied", "You do not have permission to perform this action.", "You do not have permission to perform this action."],
  [404, "not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("shows the reminder write refusal %s %s without Retry", async (status, code, detail, message) => {
  staffRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path !== reminderPath) throw new Error(`Unexpected reminder request: ${path}`);
    if (init?.method === "PATCH") throw apiError(status, { code, detail });
    return reminder;
  });
  const client = mount(<ReminderMessagingPanel makerspaceId={space} />);
  fireEvent.click(await screen.findByRole("checkbox", { name: "Remind members the day before their grace period ends" }));
  const alert = within(await screen.findByRole("alert"));
  expect(alert.getByText(message)).toBeVisible();
  expect(alert.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(client.getQueryData(reminderKey(space))).toEqual(reminder);
  expect(staffRequest.mock.calls.filter(([, init]) => init?.method === "PATCH")).toEqual([
    [reminderPath, { method: "PATCH", body: '{"routing":{"grace_ending_enabled":false}}' }],
  ]);
});

it.each([
  ["opted_in", true, false],
  ["opted_out", false, true],
] as const)("retries the same SMS %s request and updates the selected session cache", async (action, member, wasConsented) => {
  const detail = "Sender configuration changed. Try again.";
  let current = { ...consent, sms: { ...consent.sms, consented: wasConsented,
    available: !wasConsented, phone_verified: !wasConsented } };
  const write = vi.fn().mockRejectedValueOnce(apiError(503, { code: "sender_changed", detail }))
    .mockImplementation(async () => {
      current = { ...current, sms: { ...current.sms, consented: !wasConsented } };
      return current;
    });
  const transport = member ? memberRequest : staffRequest;
  transport.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === consentWrite && init?.method === "POST") return write(path, init);
    if (path === consentRead && !init?.method) return current;
    throw new Error(`Unexpected messaging request: ${path}`);
  });
  const client = mount(<SmsConsent makerspaceId={space} member={member} />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const checkbox = await screen.findByRole("checkbox", { name: "Allow SMS notifications" });
  fireEvent.click(checkbox);
  const alert = within(await screen.findByRole("alert"));
  expect(alert.getByText(detail)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "sender_changed" });
  expect(client.getQueryData(smsConsentKey(space))).toEqual(current);
  expect(invalidate).not.toHaveBeenCalled();
  const request = [consentWrite, { method: "POST", body: JSON.stringify({ makerspace: space, channel: "sms", action }) }];
  expect(write.mock.calls).toEqual([request]);

  fireEvent.click(alert.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("SMS consent saved.")).toBeVisible();
  expect(write.mock.calls).toEqual([request, request]);
  expect(client.getQueryData(smsConsentKey(space))).toEqual(current);
  expect(invalidate).toHaveBeenCalledExactlyOnceWith({ queryKey: channelKeys.personal(space) });
  expect(member ? staffRequest : memberRequest).not.toHaveBeenCalled();
});

it("shows the 409 phone_unverified refusal without retrying SMS opt-in", async () => {
  const detail = "Verify your phone before opting in.";
  memberRequest.mockImplementation(async (path: string, init?: RequestInit) => {
    if (path === consentWrite && init?.method === "POST") throw apiError(409, { code: "phone_unverified", detail });
    if (path === consentRead && !init?.method) return consent;
    throw new Error(`Unexpected messaging request: ${path}`);
  });
  const client = mount(<SmsConsent makerspaceId={space} />);
  const checkbox = await screen.findByRole("checkbox", { name: "Allow SMS notifications" });
  fireEvent.click(checkbox);
  const alert = within(await screen.findByRole("alert"));
  expect(alert.getByText(detail)).toBeVisible();
  expect(alert.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(checkbox).not.toBeChecked();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 409, code: "phone_unverified" });
  expect(client.getQueryData(smsConsentKey(space))).toEqual(consent);
  expect(memberRequest.mock.calls.filter(([, init]) => init?.method === "POST")).toEqual([
    [consentWrite, { method: "POST", body: '{"makerspace":7,"channel":"sms","action":"opted_in"}' }],
  ]);
});
