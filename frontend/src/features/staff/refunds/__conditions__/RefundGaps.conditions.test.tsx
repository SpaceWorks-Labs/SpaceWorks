import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { apiError } from "../../../../lib/api/errors";
import { RefundDecisionDialog } from "../RefundDecisionDialog";
import { RefundPolicyPanel } from "../RefundPolicyPanel";
import type { RefundCase } from "../refundsApi";

// Decisions 1121-1123: refund policies and one refund decision in each state, refusals in plain words, guarded submits.
const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), staffRequest }));

const wrap = (node: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } })}>{node}</QueryClientProvider>);
const never = () => new Promise(() => undefined);
const writes = (method?: string) => staffRequest.mock.calls.filter(([, init]) => (method ? init?.method === method : ["POST", "PATCH", "PUT", "DELETE"].includes(init?.method)));
beforeEach(() => { staffRequest.mockReset(); });

describe("refund policies (RefundPolicyPanel and RefundMembershipPolicies)", () => {
  const base = { plan: null, plan_name: "", currency: "usd", updated_at: "2026-10-20T10:00:00Z", full_within_days: 0, partial_mode: "percent" };
  const policies = [
    { ...base, area: "events", configured: true, full_before_minutes: 2880, partial_before_minutes: 1440, partial_percent: 50, cancellation_fee: "2.00" },
    { ...base, area: "bookings", configured: false, full_before_minutes: 0, partial_before_minutes: 0, partial_percent: 0, cancellation_fee: "0.00" },
    { ...base, area: "membership", configured: true, full_before_minutes: 0, partial_before_minutes: 0, full_within_days: 14, partial_mode: "pro_rata", partial_percent: 0, cancellation_fee: "0.00" },
    { ...base, area: "membership", plan: 5, plan_name: "Annual", configured: true, full_within_days: 30, partial_mode: "percent", partial_percent: 25, cancellation_fee: "5.00", full_before_minutes: 0, partial_before_minutes: 0 },
  ];
  const plans = [{ id: 5, name: "Annual", currency: "usd" }, { id: 6, name: "Monthly", currency: "usd" }];
  const serve = (write?: () => unknown) => staffRequest.mockImplementation(async (path: string, init?: { method?: string }) => {
    if (init?.method) return write ? write() : policies[1];
    return path.includes("membership-plans") ? plans : policies;
  });
  it("a failed load says so in words and offers no editing", async () => {
    staffRequest.mockRejectedValue(apiError(500, { detail: "down" }));
    wrap(<RefundPolicyPanel makerspaceId={7} canEdit />);
    expect(await screen.findByText("Couldn't load the refund policy.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Edit policy" })).toBeNull();
  });
  it("someone who cannot edit reads every policy and sees no Set, Edit or Remove button", async () => {
    serve();
    wrap(<RefundPolicyPanel makerspaceId={7} canEdit={false} />);
    expect(await screen.findByText("Bookings")).toBeVisible();
    expect(screen.queryByRole("button", { name: /Set a policy|Edit policy|Remove/ })).toBeNull();
    expect(screen.queryByLabelText("Add a rule for one plan")).toBeNull();
  });
  it("removing asks first and says what changes; Keep sends nothing and Remove sends once and reloads", async () => {
    serve();
    wrap(<RefundPolicyPanel makerspaceId={7} canEdit />);
    fireEvent.click((await screen.findAllByRole("button", { name: "Remove" }))[0]);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Refunds already decided are not changed\./)).toBeVisible();
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(writes()).toHaveLength(0);
    fireEvent.click((await screen.findAllByRole("button", { name: "Remove" }))[0]);
    const reads = staffRequest.mock.calls.filter(([, init]) => !init?.method).length;
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Remove policy" }));
    await waitFor(() => expect(writes("DELETE")).toHaveLength(1));
    await waitFor(() => expect(staffRequest.mock.calls.filter(([, init]) => !init?.method).length).toBeGreaterThan(reads));
  });
  it("a refused save shows the sentence on the card and keeps the typed hours", async () => {
    serve(() => { throw apiError(409, { code: "refund_amount_invalid" }); });
    wrap(<RefundPolicyPanel makerspaceId={7} canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: "Set a policy" }));
    fireEvent.change(screen.getByLabelText("Full refund if cancelled at least (hours before)"), { target: { value: "72" } });
    fireEvent.click(screen.getByRole("button", { name: "Save policy" }));
    expect(await screen.findByText("Enter an amount greater than zero that fits the currency.")).toBeVisible();
    expect(screen.getByLabelText("Full refund if cancelled at least (hours before)")).toHaveValue("72");
  });
  it("saving is guarded while in flight", async () => {
    serve(() => never());
    wrap(<RefundPolicyPanel makerspaceId={7} canEdit />);
    fireEvent.click(await screen.findByRole("button", { name: "Set a policy" }));
    fireEvent.click(screen.getByRole("button", { name: "Save policy" }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving/ })).toBeDisabled());
    expect(writes("PUT")).toHaveLength(1);
  });
  it("a plan rule can be removed from the membership card; plans with a rule are not offered again", async () => {
    serve();
    wrap(<RefundPolicyPanel makerspaceId={7} canEdit />);
    const select = await screen.findByLabelText("Add a rule for one plan");
    expect(within(select).queryByRole("option", { name: "Annual" })).toBeNull();
    expect(within(select).getByRole("option", { name: "Monthly" })).toBeInTheDocument();
    const buttons = screen.getAllByRole("button", { name: "Remove" });
    fireEvent.click(buttons[buttons.length - 1]);
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Remove policy" }));
    await waitFor(() => expect(writes("DELETE")).toHaveLength(1));
    expect(String(writes("DELETE")[0][0])).toContain("/5");
  });
});

describe("one refund decision (RefundDecisionDialog)", () => {
  const refundCase: RefundCase = { id: 21, kind: "due", area: "events", reason_code: "member_request", member_reason: "", due_amount: "30.00", policy_snapshot: { rule: "manual" },
    status: "open", approved_amount: null, decision_note: "", refund: null, refundable_balance: "30.00", lost_to_dispute: "0.00", lost_in_other_currency: [], needs_finance_approval: false, created_at: "2026-11-01T10:00:00Z", decided_at: null,
    payment: { id: 5, subject_type: "event_order", subject_label: "Robot night", status: "paid_online", amount: "30.00", currency: "usd", member_name: "Ravi" } };
  const show = (onClose = vi.fn()) => wrap(<RefundDecisionDialog makerspaceId={7} refundCase={refundCase} onClose={onClose} />);
  const approve = (amount = "30.00") => {
    fireEvent.click(screen.getByRole("radio", { name: "Approve" }));
    fireEvent.change(screen.getByLabelText("Amount to refund"), { target: { value: amount } });
  };
  it("an amount above the balance is refused before sending, with the sentence on the dialog", () => {
    staffRequest.mockResolvedValue({});
    show();
    approve("99");
    fireEvent.click(screen.getByRole("button", { name: /Refund/ }));
    expect(screen.getByRole("alert")).toHaveTextContent("Refund amount cannot exceed the remaining balance.");
    expect(writes()).toHaveLength(0);
  });
  it("declining needs a note the member will see, then sends the decline", async () => {
    staffRequest.mockResolvedValue({});
    show();
    fireEvent.click(screen.getByRole("radio", { name: "Decline" }));
    fireEvent.click(screen.getByRole("button", { name: "Decline refund" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Tell the member why. They will see this note.");
    expect(writes()).toHaveLength(0);
    fireEvent.change(screen.getByLabelText("Note to the member"), { target: { value: "Past the deadline" } });
    fireEvent.click(screen.getByRole("button", { name: "Decline refund" }));
    await waitFor(() => expect(writes()).toHaveLength(1));
    expect(String(writes()[0][0])).toMatch(/decline$/);
  });
  it("a case someone else already decided says so in words and the dialog stays for the next step", async () => {
    staffRequest.mockImplementation(async () => { throw apiError(409, { code: "refund_case_closed" }); });
    const onClose = vi.fn();
    show(onClose);
    approve();
    fireEvent.click(screen.getByRole("button", { name: /Refund/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Someone already decided this refund. The list has been refreshed.");
    expect(onClose).not.toHaveBeenCalled();
  });
  it("a decision in flight shows Saving decision and cannot be sent twice", async () => {
    staffRequest.mockReturnValue(never());
    show();
    approve();
    fireEvent.click(screen.getByRole("button", { name: /Refund/ }));
    await waitFor(() => expect(screen.getByRole("button", { name: /Saving decision/ })).toBeDisabled());
    expect(writes()).toHaveLength(1);
  });
});
