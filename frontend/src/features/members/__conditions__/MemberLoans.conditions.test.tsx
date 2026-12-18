import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { StructuredApiError, memberRequest, tenantPublicRequest } from "../../../lib/api";
import { waitlistKeys, type WaitlistEntry } from "../../inventory/waitlistApi";
import { MemberLoanRenew } from "../MemberLoanRenew";
import { MemberRequestWithdraw } from "../MemberRequestWithdraw";
import { MemberWaitlist } from "../MemberWaitlist";

vi.mock("../../../lib/api", async (original) => ({
  ...await original<typeof import("../../../lib/api")>(), memberRequest: vi.fn(), tenantPublicRequest: vi.fn(),
}));

const request = vi.mocked(memberRequest);
const claim = vi.mocked(tenantPublicRequest);
const activity = ["member", "forge", "activity"];
const borrowing = ["member", "borrowing-history"];
const base = "/member/makerspaces/7";
const renewPath = base + "/loans/12/renew";
const withdrawPath = base + "/requests/12/withdraw";
const leavePath = base + "/waitlist/2/leave";
const post = { method: "POST", body: "{}" };
const keyedRenewal = { ...post, headers: { "Idempotency-Key": expect.stringMatching(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i) } };
const canonical = "This item doesn't exist or you can't access it.";
const moduleOff = "request_workflow is turned off for this makerspace.";
const loanOff = "loans.enabled is turned off for this makerspace.";
const offered: WaitlistEntry = {
  id: 2, product: 5, product_name: "Saw", quantity: 2, status: "offered", position: null, created_at: "2026-11-01T00:00:00Z",
  offered_at: "2026-11-01T00:00:00Z", offer_expires_at: "2026-11-02T00:00:00Z",
};

function show(ui: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  client.setQueryData(activity, {});
  client.setQueryData(borrowing, {});
  render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
  return client;
}

async function refusal(client: QueryClient, status: number, code: string, message: string) {
  expect(await screen.findByText(message)).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status, code });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(client.getQueryState(activity)?.isInvalidated).toBe(false);
}

beforeEach(() => { request.mockReset(); claim.mockReset(); });

it.each([
  [400, "loan_not_active", "Only an issued loan with a due date can be renewed.", "Only an issued loan with a due date can be renewed."],
  [400, "renewals_off", "Automatic loan renewals are disabled.", "Loan renewals are switched off in this space. Ask space staff."],
  [400, "self_renewal_off", "Self-service renewal is not enabled here. Please ask staff.", "You can't renew loans yourself here. Ask space staff to renew it."],
  [400, "borrower_restricted", "The borrower is inactive or restricted.", "Your account is restricted at this space. Talk to space staff to resolve it."],
  [400, "membership_inactive", "The borrower membership is inactive.", "Your membership of this space is not active. Ask space staff to review it."],
  [400, "membership_required", "An active borrower membership is required.", "This needs an active membership of this space. Join or renew from your member area, or ask space staff if you think your membership should be active."],
  [400, "membership_lapsed", "Renew your membership before extending this loan.", "Your membership term has ended. Renew your membership from your member area, then try again."],
  [400, "renewal_limit", "This loan has reached its renewal limit.", "This loan has reached its renewal limit. Return it, or ask space staff."],
  [400, "request_waiting", "Another borrower is waiting for an item in this loan.", "Another borrower is waiting for an item in this loan."],
  [400, "due_date_out_of_range", "The renewed due date exceeds the supported range.", "The renewed due date exceeds the supported range."],
  [403, "permission_denied", "An active, unrestricted actor is required to renew a loan.", "An active, unrestricted actor is required to renew a loan."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [404, "module_disabled", "membership is turned off for this makerspace.", "membership is turned off for this makerspace."],
  [404, "feature_disabled", "loans.renewals is turned off for this makerspace.", "loans.renewals is turned off for this makerspace."],
] as const)("explains loan renewal refusal %s %s without Retry (%s)", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberLoanRenew makerspaceId={7} makerspaceSlug="forge" requestId={12} />);
  fireEvent.click(screen.getByRole("button", { name: "Renew loan" }));
  await refusal(client, status, code, message);
  expect(request).toHaveBeenCalledExactlyOnceWith(renewPath, keyedRenewal);
});

it("holds one loan renewal pending and retries an outage before refreshing both loan views", async () => {
  let fail: (error: Error) => void = () => undefined;
  request.mockImplementationOnce(() => new Promise((_resolve, reject) => { fail = reject; }));
  request.mockResolvedValue({ renewal_count: 2, return_due_at: "2026-12-09T12:00:00Z" });
  const client = show(<MemberLoanRenew makerspaceId={7} makerspaceSlug="forge" requestId={12} />);
  fireEvent.click(screen.getByRole("button", { name: "Renew loan" }));
  const busy = await screen.findByRole("button", { name: "Renewing..." });
  expect(busy).toBeDisabled();
  fireEvent.click(busy);
  expect(request).toHaveBeenCalledExactlyOnceWith(renewPath, keyedRenewal);
  fail(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }));
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(retry);
  expect(await screen.findByRole("button", { name: "Loan renewed" })).toBeDisabled();
  expect(request.mock.calls).toEqual([[renewPath, keyedRenewal], [renewPath, keyedRenewal]]);
  expect(client.getQueryState(activity)?.isInvalidated).toBe(true);
  expect(request.mock.calls[1][1]?.headers).toEqual(request.mock.calls[0][1]?.headers);
  expect(client.getQueryState(borrowing)?.isInvalidated).toBe(true);
});

function openWithdraw() {
  fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
  return within(screen.getByRole("dialog", { name: "Withdraw this request?" }));
}

it("keeps a loan request on Cancel, then withdraws it once and refreshes both histories", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const client = show(<MemberRequestWithdraw makerspaceId={7} makerspaceSlug="forge" requestId={12} />);
  const dialog = openWithdraw();
  expect(dialog.getByText("Staff stop preparing it and any items held for you go back on the shelf.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Keep it" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request).not.toHaveBeenCalled();
  fireEvent.click(openWithdraw().getByRole("button", { name: "Withdraw request" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "Withdraw" })).toBeDisabled());
  fireEvent.click(screen.getByRole("button", { name: "Withdraw" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(withdrawPath, post);
  finish({ id: 12, status: "cancelled" });
  expect(await screen.findByRole("status")).toHaveTextContent("Request withdrawn.");
  expect(client.getQueryState(activity)?.isInvalidated).toBe(true);
  expect(client.getQueryState(borrowing)?.isInvalidated).toBe(true);
});

it.each([
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [404, "feature_disabled", loanOff, loanOff],
  [404, "feature_disabled", "loans.withdrawals is turned off for this makerspace.", "loans.withdrawals is turned off for this makerspace."],
  [409, "invalid_transition", "Cannot cancel hardware request with status issued.", "Cannot cancel hardware request with status issued."],
] as const)("shows withdrawal refusal %s %s without Retry (%s)", async (status, code, detail, message) => {
  request.mockRejectedValue(new StructuredApiError(status, { code, detail }));
  const client = show(<MemberRequestWithdraw makerspaceId={7} makerspaceSlug="forge" requestId={12} />);
  fireEvent.click(openWithdraw().getByRole("button", { name: "Withdraw request" }));
  await refusal(client, status, code, message);
  expect(request).toHaveBeenCalledExactlyOnceWith(withdrawPath, post);
});

it("offers Retry after a withdrawal outage and asks for confirmation again", async () => {
  request.mockRejectedValueOnce(new StructuredApiError(503, { code: "tenant_migration_gate_unavailable", detail: "Service unavailable." }))
    .mockResolvedValue({ id: 12, status: "cancelled" });
  show(<MemberRequestWithdraw makerspaceId={7} makerspaceSlug="forge" requestId={12} />);
  fireEvent.click(openWithdraw().getByRole("button", { name: "Withdraw request" }));
  fireEvent.click(await screen.findByRole("button", { name: "Retry" }));
  expect(request).toHaveBeenCalledExactlyOnceWith(withdrawPath, post);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw request" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Request withdrawn.");
  expect(request).toHaveBeenNthCalledWith(2, withdrawPath, post);
});

async function openLeave() {
  fireEvent.click(await screen.findByRole("button", { name: "Leave" }));
  return within(screen.getByRole("dialog", { name: "Leave the waitlist for Saw?" }));
}

it("confirms leaving a held offer and refreshes the waitlist and activity", async () => {
  let finish: (value: unknown) => void = () => undefined;
  request.mockImplementation((_path, options) => options?.method === "POST"
    ? new Promise(resolve => { finish = resolve; }) : Promise.resolve([offered]) as never);
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const dialog = await openLeave();
  expect(dialog.getByText("The items held for you go to the next person in line.")).toBeVisible();
  fireEvent.click(dialog.getByRole("button", { name: "Stay in line" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(request.mock.calls).toEqual([[base + "/waitlist"]]);
  fireEvent.click((await openLeave()).getByRole("button", { name: "Leave waitlist" }));
  const busy = await screen.findByRole("button", { name: "Leaving…" });
  expect(busy).toBeDisabled();
  fireEvent.click(busy);
  expect(request.mock.calls.filter(([, options]) => options?.method === "POST")).toEqual([[leavePath, post]]);
  finish({ ...offered, status: "claimed" });
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: waitlistKeys.member(7) }));
  expect(invalidate).toHaveBeenCalledWith({ queryKey: activity });
});

it.each([
  [400, "invalid", "This waitlist entry cannot be left.", "This waitlist entry cannot be left."],
  [404, "not_found", "Not found.", canonical],
  [404, "module_disabled", moduleOff, moduleOff],
  [404, "feature_disabled", loanOff, loanOff],
] as const)("shows waitlist leave refusal %s %s without Retry", async (status, code, detail, message) => {
  request.mockImplementation(async (_path, options) => {
    if (options?.method === "POST") throw new StructuredApiError(status, { code, detail });
    return [offered] as never;
  });
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  fireEvent.click((await openLeave()).getByRole("button", { name: "Leave waitlist" }));
  await refusal(client, status, code, message);
  expect(request.mock.calls.filter(([, options]) => options?.method === "POST")).toEqual([[leavePath, post]]);
});

const claimCall = ["forge", "/public/forge/requests", { method: "POST",
  body: JSON.stringify({ requested_for: "Cutting boards", items: [{ product_id: 5, quantity: 2 }], waitlist_entry_id: 2 }) }] as const;

async function openClaim() {
  fireEvent.click(await screen.findByRole("button", { name: "Request it" }));
  const button = screen.getByRole("button", { name: "Send request" });
  expect(button).toBeDisabled();
  fireEvent.change(screen.getByLabelText("What do you need it for?"), { target: { value: "Cutting boards" } });
  return button;
}

it("claims the held quantity once and refreshes the waitlist and activity", async () => {
  request.mockResolvedValue([offered]);
  let finish: (value: unknown) => void = () => undefined;
  claim.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  const invalidate = vi.spyOn(client, "invalidateQueries");
  fireEvent.click(await openClaim());
  const busy = await screen.findByRole("button", { name: "Sending…" });
  expect(busy).toBeDisabled();
  fireEvent.submit(busy.closest("form")!);
  expect(claim).toHaveBeenCalledExactlyOnceWith(...claimCall);
  finish({ id: 13 });
  expect(await screen.findByText("Request sent. Staff will review it.")).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: waitlistKeys.member(7) });
  expect(invalidate).toHaveBeenCalledWith({ queryKey: activity });
});

it("explains an unavailable waitlist offer without retrying or closing the form", async () => {
  request.mockResolvedValue([offered]);
  claim.mockRejectedValue(new StructuredApiError(400, { waitlist_entry_id: ["This waitlist offer is not open."] }));
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  fireEvent.click(await openClaim());
  expect(await screen.findByRole("alert")).toHaveTextContent("This waitlist offer is not open.");
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(claim).toHaveBeenCalledExactlyOnceWith(...claimCall);
  expect(screen.getByLabelText("What do you need it for?")).toHaveValue("Cutting boards");
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});

it("keeps waitlist read Retry for an outage and distinguishes a disabled feature", async () => {
  let fail = new StructuredApiError(503, { code: "service_unavailable", detail: "Service unavailable." });
  request.mockImplementation(async () => { throw fail; });
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  const retry = await screen.findByRole("button", { name: "Retry" });
  expect(screen.getByText("Couldn't load your waitlist places. Try again later.")).toBeVisible();
  expect(client.getQueryState(waitlistKeys.member(7))?.error).toMatchObject({ status: 503, code: "service_unavailable" });
  fail = new StructuredApiError(404, { code: "feature_disabled", detail: "loans.waitlist is turned off for this makerspace." });
  fireEvent.click(retry);
  expect(await screen.findByText("loans.waitlist is turned off for this makerspace.")).toBeVisible();
  expect(client.getQueryState(waitlistKeys.member(7))?.error).toMatchObject({ status: 404, code: "feature_disabled" });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  expect(request.mock.calls).toEqual([[base + "/waitlist"], [base + "/waitlist"]]);
});

it("keeps the waitlist claim purpose when retrying an outage", async () => {
  request.mockResolvedValue([offered]);
  claim.mockRejectedValueOnce(new StructuredApiError(503, {
    code: "tenant_migration_gate_unavailable", detail: "Service unavailable.",
  })).mockResolvedValueOnce({ id: 13 });
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  fireEvent.click(await openClaim());
  expect(await screen.findByText("Service unavailable.")).toBeVisible();
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 503, code: "tenant_migration_gate_unavailable" });
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  expect(await screen.findByText("Request sent. Staff will review it.")).toBeVisible();
  expect(claim.mock.calls).toEqual([claimCall, claimCall]);
});

it("places a refused waitlist request purpose on its field", async () => {
  request.mockResolvedValue([offered]);
  const copy = "Ensure this field has no more than 500 characters.";
  claim.mockRejectedValue(new StructuredApiError(400, { requested_for: [copy] }));
  const client = show(<MemberWaitlist makerspaceId={7} makerspaceSlug="forge" />);
  const send = await openClaim();
  fireEvent.change(screen.getByLabelText("What do you need it for?"), { target: { value: "x".repeat(501) } });
  fireEvent.click(send);
  await waitFor(() => expect(screen.getByLabelText("What do you need it for?")).toHaveAccessibleDescription(copy));
  expect(client.getMutationCache().getAll()[0]?.state.error).toMatchObject({ status: 400, code: undefined });
  expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
});
