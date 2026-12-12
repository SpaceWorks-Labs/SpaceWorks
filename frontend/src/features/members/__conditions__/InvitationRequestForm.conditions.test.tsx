import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, tenantPublicRequest } from "../../../lib/api";
import { InvitationRequestForm } from "../InvitationRequestForm";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), tenantPublicRequest: vi.fn(),
}));
const request = vi.mocked(tenantPublicRequest);
const path = "/public/forge/invitation-requests";
const payload = { method: "POST", body: JSON.stringify({ name: "Sam", email: "sam@example.test", phone: "", message: "", website: "" }) };

function fill() {
  const client = new QueryClient({ defaultOptions: { mutations: { retry: false } } });
  render(<QueryClientProvider client={client}><InvitationRequestForm slug="forge" /></QueryClientProvider>);
  expect(screen.getByRole("button", { name: "Send request" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Sam" } });
  fireEvent.change(screen.getByLabelText("Email"), { target: { value: "sam@example.test" } });
  return client;
}

beforeEach(() => { request.mockReset(); });

it.each([
  [404, "module_disabled", "membership is turned off for this makerspace.", "This makerspace is not taking invitation requests right now."],
  [404, "not_found", "Not found.", "This makerspace is not taking invitation requests right now."],
  [429, "throttled", "Request was throttled.", "Too many requests from this connection. Please try again later."],
] as const)("explains invitation request refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = fill();
  fireEvent.click(screen.getByRole("button", { name: "Send request" }));
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request).toHaveBeenCalledExactlyOnceWith("forge", path, payload);
});

it("associates a server validation error with the email field", async () => {
  request.mockRejectedValue(new StructuredApiError(400, { email: ["Enter a valid email address."] }));
  const client = fill();
  fireEvent.click(screen.getByRole("button", { name: "Send request" }));
  await waitFor(() => expect(screen.getByLabelText("Email")).toHaveAccessibleDescription("Enter a valid email address."));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("prevents a duplicate invitation request and retries after an outage", async () => {
  let fail: (error: Error) => void = () => undefined;
  request.mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject; }));
  request.mockResolvedValue({ detail: "Your request was received." });
  const client = fill();
  fireEvent.click(screen.getByRole("button", { name: "Send request" }));
  const busy = await screen.findByRole("button", { name: "Sending…" });
  expect(busy).toBeDisabled();
  fireEvent.submit(busy.closest("form")!);
  expect(request).toHaveBeenCalledExactlyOnceWith("forge", path, payload);
  fail(new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByRole("status")).toHaveTextContent("Your request was received.");
  expect(request).toHaveBeenNthCalledWith(2, "forge", path, payload);
});
