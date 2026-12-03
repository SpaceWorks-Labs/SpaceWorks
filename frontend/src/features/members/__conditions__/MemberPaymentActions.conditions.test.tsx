import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest } from "../../../lib/api";
import { MemberPaymentOffline } from "../MemberPaymentOffline";
import { MemberRefundControl } from "../MemberRefundRequest";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(),
}));
const request = vi.mocked(memberRequest);
const key = ["member", "forge", "payments"];
const claimPath = "/member/makerspaces/4/payments/31/paid-claim";
const refundPath = "/member/makerspaces/4/payments/31/refund-request";
const suggestionPath = "/member/makerspaces/4/payments/31/refund-suggestion";
const withdrawPath = "/member/makerspaces/4/refund-requests/9/withdraw";
const canonical = "This item doesn't exist or you can't access it.";
const offline = { upi: null, instructions: "Pay by bank transfer.", claim: null, claimable: true };
const claimInput = { reference: "UTR-123456", paid_on: "2026-11-01" };
const claimPost = { method: "POST", body: JSON.stringify(claimInput) };
const refundPost = { method: "POST", body: JSON.stringify({ reason: "Could not attend" }) };
const withdrawPost = { method: "POST", body: "{}" };
const openCase = { id: 9, kind: "request" as const, status: "open" as const, decision_note: "", withdrawable: true,
  created_at: "2026-10-20T10:00:00Z", decided_at: null };

function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(key, []);
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return client;
}

async function refuse(client: QueryClient, status: number, code: string, copy: string) {
  expect(await screen.findByText(copy)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryState(key)?.isInvalidated).toBe(false);
}

function fillClaim() {
  const client = show(<MemberPaymentOffline makerspaceId={4} paymentId={31} offline={offline} />);
  fireEvent.change(screen.getByLabelText("Transaction reference (UTR)"), { target: { value: claimInput.reference } });
  fireEvent.change(screen.getByLabelText("Paid on"), { target: { value: claimInput.paid_on } });
  return client;
}

beforeEach(() => { request.mockReset(); });

it("sends one paid claim and invalidates only member payment queries", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const client = fillClaim();
  client.setQueryData(["member", "profile"], {});
  const restricted = ["member", "restricted-payments", 4];
  client.setQueryData(restricted, []);
  const button = screen.getByRole("button", { name: "I've paid" });
  fireEvent.click(button);
  await waitFor(() => expect(button).toBeDisabled());
  fireEvent.submit(button.closest("form")!);
  expect(request).toHaveBeenCalledExactlyOnceWith(claimPath, claimPost);
  finish({ id: 1, status: "submitted" });
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
  expect(client.getQueryState(["member", "profile"])?.isInvalidated).toBe(false);
  expect(client.getQueryState(restricted)?.isInvalidated).toBe(true);
});

it.each([
  [409, "claim_exists", "A claim for this charge is already waiting for staff.", "You already told the space about this payment. They will confirm it soon."],
  [409, "payment_terminal", "This charge is no longer waiting for payment.", "This charge is no longer waiting for payment. Refresh to see its latest status."],
  [404, "not_found", "Not found.", canonical],
  [404, "feature_disabled", "billing.offline_claims is turned off for this makerspace.", "The space no longer takes \"I've paid\" notes here. Pay at the space or contact them."],
  [429, "throttled", "Request was throttled.", "Too many attempts. Wait a minute and try again."],
] as const)("shows paid claim refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = fillClaim();
  fireEvent.click(screen.getByRole("button", { name: "I've paid" }));
  await refuse(client, status, code, copy);
  expect(request).toHaveBeenCalledExactlyOnceWith(claimPath, claimPost);
});

it.each([
  ["claim_reference_invalid", "Transaction reference (UTR)", "Enter the 6-35 character transaction reference (UTR) from your bank or UPI app."],
  ["claim_date_invalid", "Paid on", "The payment date cannot be in the future."],
] as const)("associates paid claim refusal %s with its field", async (code, label, copy) => {
  request.mockRejectedValue(new StructuredApiError(409, { code, detail: copy }));
  const client = fillClaim();
  fireEvent.click(screen.getByRole("button", { name: "I've paid" }));
  await waitFor(() => expect(screen.getByLabelText(label)).toHaveAccessibleDescription(copy));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 409, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("offers Retry for a paid claim outage and preserves the payment details", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValueOnce({ id: 1, status: "submitted" });
  const client = fillClaim();
  fireEvent.click(screen.getByRole("button", { name: "I've paid" }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
  expect(request.mock.calls).toEqual([[claimPath, claimPost], [claimPath, claimPost]]);
});

it("shows an existing claim without exposing another submission", () => {
  show(<MemberPaymentOffline makerspaceId={4} paymentId={31} offline={{ ...offline, claimable: false,
    claim: { id: 1, ...claimInput, status: "awaiting_confirmation", decision_note: "" } }} />);
  expect(screen.getByRole("status")).toHaveTextContent("Your payment is being confirmed by a second person.");
  expect(screen.queryByRole("button", { name: "I've paid" })).toBeNull();
  expect(request).not.toHaveBeenCalled();
});

const startRefund = () => {
  fireEvent.click(screen.getByRole("button", { name: "Request refund" }));
  fireEvent.change(screen.getByLabelText("Why are you asking?"), { target: { value: "  Could not attend  " } });
  return screen.getByRole("button", { name: "Send request" });
};

function refundMock(action: () => Promise<unknown>) {
  request.mockImplementation((path, options) => {
    if (path === suggestionPath) return Promise.resolve({ applies: false }) as never;
    if (path === refundPath && options?.method === "POST") return action() as never;
    throw new Error("Unexpected refund request " + path);
  });
}

it("cancels the refund form locally and sends one reason before refreshing the member cache", async () => {
  let finish: (value: unknown) => void = () => undefined;
  refundMock(() => new Promise(resolve => { finish = resolve; }));
  const client = show(<MemberRefundControl makerspaceId={4} payment={{ id: 31, refund_requestable: true }} />);
  startRefund();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request.mock.calls.filter(([path]) => path === refundPath)).toHaveLength(0);
  fireEvent.click(startRefund());
  const busy = await screen.findByRole("button", { name: "Sending…" });
  expect(busy).toBeDisabled();
  fireEvent.click(busy);
  expect(request.mock.calls.filter(([path]) => path === refundPath)).toEqual([[refundPath, refundPost]]);
  finish(openCase);
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
});

it.each([
  [400, "refund_request_not_allowed", "Deposits are released by staff when the loan closes.", "Deposits are released by staff when the loan closes."],
  [400, "refund_not_settled", "Only a paid charge can be refunded.", "Only a paid charge can be refunded."],
  [400, "refund_exceeds_balance", "This charge has already been refunded in full.", "This charge has already been refunded in full."],
  [403, "permission_denied", "An active membership or an existing charge is required.", "An active membership or an existing charge is required."],
  [404, "not_found", "Payment not found.", canonical],
  [409, "refund_request_exists", "A refund request is already open for this charge.", "You already asked for a refund on this charge. Staff will reply here."],
] as const)("explains refund request refusal %s %s without Retry", async (status, code, detail, copy) => {
  refundMock(() => Promise.reject(new StructuredApiError(status, { code, detail })));
  const client = show(<MemberRefundControl makerspaceId={4} payment={{ id: 31, refund_requestable: true }} />);
  fireEvent.click(startRefund());
  await refuse(client, status, code, copy);
  expect(request.mock.calls.filter(([path]) => path === refundPath)).toEqual([[refundPath, refundPost]]);
});

function openWithdrawal() {
  fireEvent.click(screen.getByRole("button", { name: "Withdraw request" }));
  return within(screen.getByRole("dialog", { name: "Withdraw this refund request?" }));
}

it("confirms an open refund withdrawal, suppresses duplicate writes and refreshes payments", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const client = show(<MemberRefundControl makerspaceId={4} payment={{ id: 31, refund_case: openCase }} />);
  const dialog = openWithdrawal();
  expect(dialog.getByText("The team will stop reviewing this refund request. You cannot undo the withdrawal.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Cancel" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(openWithdrawal().getByRole("button", { name: "Withdraw request" }));
  const button = screen.getByRole("button", { name: "Withdraw request" });
  await waitFor(() => expect(button).toBeDisabled());
  fireEvent.click(button);
  expect(request).toHaveBeenCalledExactlyOnceWith(withdrawPath, withdrawPost);
  finish({ ...openCase, status: "withdrawn" });
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
});

it.each([
  [403, "permission_denied", "An active membership or an existing charge is required.", "An active membership or an existing charge is required."],
  [404, "not_found", "Refund request not found.", canonical],
  [409, "refund_case_not_withdrawable", "This refund can no longer be withdrawn.", "This refund can no longer be withdrawn."],
] as const)("explains refund withdrawal refusal %s %s without Retry", async (status, code, detail, copy) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberRefundControl makerspaceId={4} payment={{ id: 31, refund_case: openCase }} />);
  fireEvent.click(openWithdrawal().getByRole("button", { name: "Withdraw request" }));
  await refuse(client, status, code, copy);
  expect(request).toHaveBeenCalledExactlyOnceWith(withdrawPath, withdrawPost);
});

it("links refund reason validation to the field", async () => {
  refundMock(() => Promise.reject(new StructuredApiError(400, { reason: ["Ensure this field has no more than 500 characters."] })));
  const client = show(<MemberRefundControl makerspaceId={4} payment={{ id: 31, refund_requestable: true }} />);
  fireEvent.click(startRefund());
  await waitFor(() => expect(screen.getByLabelText("Why are you asking?")).toHaveAccessibleDescription("Ensure this field has no more than 500 characters."));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it.each(["request", "withdraw"] as const)("offers Retry for a refund %s outage", async action => {
  const isRequest = action === "request";
  const write = vi.fn().mockRejectedValueOnce(new StructuredApiError(503, {
    code: "tenant_migration_gate_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce(openCase);
  if (isRequest) refundMock(write);
  else request.mockImplementation(write);
  const client = show(<MemberRefundControl makerspaceId={4} payment={{
    id: 31, refund_requestable: isRequest, refund_case: isRequest ? null : openCase,
  }} />);
  fireEvent.click(isRequest ? startRefund() : openWithdrawal().getByRole("button", { name: "Withdraw request" }));
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  if (!isRequest) {
    expect(write).toHaveBeenCalledTimes(1);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw request" }));
  }
  await waitFor(() => expect(client.getQueryState(key)?.isInvalidated).toBe(true));
  const [path, options] = isRequest ? [refundPath, refundPost] : [withdrawPath, withdrawPost];
  expect(request.mock.calls.filter(([route]) => route === path)).toEqual([[path, options], [path, options]]);
});
