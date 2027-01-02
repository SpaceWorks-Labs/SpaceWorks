import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";

import { publicV1Request, StructuredApiError } from "../../../lib/api";
import { TechnicianOptInPage } from "../TechnicianOptInPage";

vi.mock("../../../lib/api", async original => ({ ...await original<object>(), publicV1Request: vi.fn() }));
const request = vi.mocked(publicV1Request);
const path = "/public/technician-opt-in/abc";
const key = ["technician-opt-in", "abc"];
const data = { makerspace_name: "Lab", technician_name: "Ravi", has_phone: true, telegram_start: "/start abc",
  consent: { email: true, telegram: false, whatsapp: false, sms: false } };
beforeEach(() => request.mockReset().mockResolvedValue(data));

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/technician-opt-in/abc"]}>
    <Routes><Route path="/technician-opt-in/:token" element={<TechnicianOptInPage />} /></Routes>
  </MemoryRouter></QueryClientProvider>);
  return client;
}

it("submits selected consent once and replaces the cached consent", async () => {
  const client = show();
  const agree = await screen.findByRole("button", { name: "I agree" });
  fireEvent.click(screen.getByRole("checkbox", { name: "SMS" }));
  let finish!: (value: typeof data) => void;
  request.mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  act(() => { fireEvent.click(agree); fireEvent.click(agree); });
  await waitFor(() => expect(agree).toBeDisabled());
  expect(request.mock.calls).toEqual([[path], [path, { method: "POST", body: JSON.stringify({ channels: ["whatsapp", "sms"] }) }]]);
  const updated = { ...data, consent: { ...data.consent, whatsapp: true, sms: true } };
  finish(updated);
  expect(await screen.findByText("Thanks, you agreed to WhatsApp and SMS.")).toBeVisible();
  expect(screen.getByRole("checkbox", { name: "SMS (agreed)" })).toBeDisabled();
  expect(client.getQueryData(key)).toEqual(updated);
});

it("offers only Telegram and email if the technician has no phone", async () => {
  request.mockResolvedValueOnce({ ...data, has_phone: false });
  show();
  expect(await screen.findByText("The space has no phone number for you, so only Telegram and email are possible.")).toBeVisible();
  expect(screen.getByText("/start abc")).toBeVisible();
  expect(screen.queryByRole("checkbox")).not.toBeInTheDocument();
  // Blocked with a visible reason: aria-disabled, described, and a click sends nothing.
  const agree = screen.getByRole("button", { name: "I agree" });
  expect(agree).toHaveAttribute("aria-disabled", "true");
  expect(agree).toHaveAccessibleDescription("WhatsApp and SMS need a phone number. Ask the space to add yours.");
  fireEvent.click(agree);
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("shows a fresh Telegram command when consent already exists on an older chat", async () => {
  request.mockResolvedValueOnce({ ...data, consent: { ...data.consent, telegram: true } });
  show();
  expect(await screen.findByText("/start abc")).toBeVisible();
  expect(screen.getByText("You agreed to receive repair requests on Telegram.")).toBeVisible();
  expect(screen.queryByText("Ask the space for a fresh link to opt in to Telegram.")).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("shows Telegram consent when the link has already been used", async () => {
  request.mockResolvedValueOnce({ ...data, telegram_start: null, consent: { ...data.consent, telegram: true } });
  show();
  expect(await screen.findByText("You agreed to receive repair requests on Telegram.")).toBeVisible();
  expect(screen.queryByText(/\/start/)).not.toBeInTheDocument();
  expect(screen.queryByText("Ask the space for a fresh link to opt in to Telegram.")).not.toBeInTheDocument();
  expect(request).toHaveBeenCalledExactlyOnceWith(path);
});

it("places a 400 invalid channels error on the choices and keeps the selection", async () => {
  const client = show();
  const agree = await screen.findByRole("button", { name: "I agree" });
  request.mockRejectedValueOnce(new StructuredApiError(400, { code: "invalid", channels: ["The space has no phone number for you yet."] }));
  fireEvent.click(agree);
  const choices = screen.getByRole("group", { name: "On the number the space has for you" });
  expect((await within(choices).findByRole("alert")).textContent).toBe("The space has no phone number for you yet.");
  expect(choices).toHaveAccessibleDescription("The space has no phone number for you yet.");
  expect(screen.getByRole("checkbox", { name: "WhatsApp" })).toBeChecked();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status: 400, code: "invalid" });
});

it.each([
  ["opt_in_invalid", "This opt-in link is invalid or has expired.", "This link is invalid or has expired. Ask the space for a new one."],
  ["not_found", "Not found.", "This item doesn't exist or you can't access it."],
] as const)("explains a 404 %s read without an agree or retry control", async (code, detail, message) => {
  request.mockRejectedValueOnce(new StructuredApiError(404, { code, detail }));
  const client = show();
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 404, code });
  expect(screen.queryByRole("button", { name: /retry|try again|I agree/i })).not.toBeInTheDocument();
});

it("offers a retry after a 503 read outage", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Repair requests are unavailable." }));
  const client = show();
  const retry = await screen.findByRole("button", { name: /retry|try again/i });
  expect(client.getQueryState(key)?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByRole("button", { name: "I agree" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "I agree" })).not.toHaveAttribute("aria-disabled");
  expect(request.mock.calls).toEqual([[path], [path]]);
});

it.each([
  [404, "opt_in_invalid", "This opt-in link is invalid or has expired."],
  [423, "space_read_only", "This space is read-only: you can view and export, but nothing new can be created."],
] as const)("shows the %s %s consent write refusal without offering Retry", async (status, code, message) => {
  const client = show();
  const agree = await screen.findByRole("button", { name: "I agree" });
  request.mockRejectedValueOnce(new StructuredApiError(status, { code, detail: message }));
  fireEvent.click(agree);
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0].state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).not.toBeInTheDocument();
  expect(client.getQueryData(key)).toEqual(data);
});

it("retries a consent write after a network outage", async () => {
  const client = show();
  const agree = await screen.findByRole("button", { name: "I agree" });
  request.mockRejectedValueOnce(new TypeError("We couldn't reach the server. Check your connection, then try again."));
  fireEvent.click(agree);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("We couldn't reach the server. Check your connection, then try again.")).toBeVisible();
  expect(client.getQueryData(key)).toEqual(data);
  request.mockResolvedValueOnce({ ...data, consent: { ...data.consent, whatsapp: true } });
  fireEvent.click(retry);
  expect(await screen.findByText("Thanks, you agreed to WhatsApp.")).toBeVisible();
  const post = [path, { method: "POST", body: JSON.stringify({ channels: ["whatsapp"] }) }];
  expect(request.mock.calls).toEqual([[path], post, post]);
});
