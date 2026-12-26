import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { StructuredApiError } from "../../../lib/api";
import { RefundQueue } from "./RefundQueue";

import { policySentence } from "./RefundCaseRow";
import { caseErrorMessage, formatWindow, type RefundCase } from "./refundsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));
vi.mock("../../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../../lib/api")>("../../../lib/api");
  return { ...actual, staffRequest };
});

const sampleCase: RefundCase = {
  id: 12, kind: "due", area: "events", reason_code: "event_cancelled", member_reason: "Moving away",
  due_amount: "20.00", policy_snapshot: { rule: "event_cancelled_full" }, status: "open", approved_amount: null,
  decision_note: "", refund: null, refundable_balance: "20.00", lost_to_dispute: "0.00", lost_in_other_currency: [], needs_finance_approval: false,
  created_at: "2026-10-20T10:00:00Z", decided_at: null,
  payment: { id: 3, subject_type: "event_registration", subject_label: "Laser basics", status: "paid_offline",
    amount: "20.00", currency: "usd", member_name: "Asha Rao" },
};

function renderQueue(canDecide = true) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  return render(<QueryClientProvider client={client}>
    <RefundQueue makerspaceId={7} makerspaceName="North Lab" canDecide={canDecide} canEditPolicy={false} />
  </QueryClientProvider>);
}

beforeEach(() => {
  staffRequest.mockReset();
  staffRequest.mockImplementation((path: string) => path.includes("/refund-cases?")
    ? Promise.resolve({ count: 1, next: null, previous: null, results: [sampleCase] })
    : Promise.resolve({ ...sampleCase, status: "approved" }));
});

describe("RefundQueue", () => {
  it("lists open cases and approves a cash refund with its receipt", async () => {
    renderQueue();
    fireEvent.click(await screen.findByRole("button", { name: /Asha Rao · Laser basics/ }));
    expect(screen.getByText(/full amount is owed/)).toBeInTheDocument();
    expect(screen.getByText(/“Moving away”/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "Approve" }));
    fireEvent.change(screen.getByLabelText("Amount to refund"), { target: { value: "20.00" } });
    fireEvent.change(screen.getByLabelText("Refund reference (optional)"), { target: { value: "slip-9" } });
    fireEvent.click(screen.getByRole("button", { name: /Record \$20\.00 returned/ }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/refund-cases/12/approve",
      expect.objectContaining({ method: "POST" })));
    const body = JSON.parse(staffRequest.mock.calls.find(([path]) => String(path).endsWith("/approve"))![1].body);
    expect(body).toMatchObject({ amount: "20.00", receipt: { method: "cash", reference: "slip-9" } });
  });

  it("declining needs a note the member will see", async () => {
    renderQueue();
    fireEvent.click(await screen.findByRole("button", { name: /Asha Rao/ }));
    fireEvent.click(screen.getByRole("radio", { name: "Decline" }));
    fireEvent.click(screen.getByRole("button", { name: "Decline refund" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/They will see this note/);
    fireEvent.change(screen.getByLabelText("Note to the member"), { target: { value: "Outside the window" } });
    fireEvent.click(screen.getByRole("button", { name: "Decline refund" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspace/7/refund-cases/12/decline",
      { method: "POST", body: JSON.stringify({ note: "Outside the window" }) }));
  });

  it("finance readers see cases but cannot open a decision", async () => {
    renderQueue(false);
    expect(await screen.findByText("Asha Rao · Laser basics")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Asha Rao/ })).not.toBeInTheDocument();
  });

  it("starts with a blank decision and a blank amount for a member's request", async () => {
    staffRequest.mockResolvedValue({ count: 1, results: [{ ...sampleCase, kind: "request", due_amount: "0.00" }] });
    renderQueue();
    fireEvent.click(await screen.findByRole("button", { name: /Asha Rao · Laser basics/ }));
    expect(screen.getByRole("radio", { name: "Approve" })).not.toBeChecked();
    expect(screen.getByRole("radio", { name: "Decline" })).not.toBeChecked();
    // Blocked with a reason: focusable (aria-disabled), and a click records nothing.
    const writes = () => staffRequest.mock.calls.filter(([, init]) => init?.method && init.method !== "GET");
    const save = screen.getByRole("button", { name: "Save decision" });
    expect(save).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(save);
    fireEvent.click(screen.getByRole("radio", { name: "Approve" }));
    expect(screen.getByLabelText("Amount to refund")).toHaveValue("");
    const record = screen.getByRole("button", { name: /Record .* returned/ });
    expect(record).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(record);
    expect(writes()).toHaveLength(0);
  });

  it("shows counts and totals per currency before approving a bulk refund", async () => {
    const first = { ...sampleCase, payment: { ...sampleCase.payment, status: "paid_online" } };
    const second = { ...first, id: 13, due_amount: "15.00", payment: { ...first.payment, currency: "inr" } };
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/bulk/approve")
      ? { decided: 2, ids: [12, 13] } : { count: 2, results: [first, second] });
    renderQueue();
    fireEvent.click(await screen.findByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all 2" }));
    fireEvent.click(screen.getByRole("button", { name: /Approve refunds…/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Approve 2 refunds totaling up to USD .*20.*INR .*15/)).toBeVisible();
    expect(staffRequest.mock.calls.some(([, init]) => init?.method === "POST")).toBe(false);
    fireEvent.click(within(dialog).getByRole("button", { name: "Approve refunds (2)" }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/refund-cases/bulk/approve",
      { method: "POST", body: JSON.stringify({ ids: [12, 13], reason: "" }) }));
  });

  it("requires an explicit membership choice when the server supports it", async () => {
    const memberCase = { ...sampleCase, area: "membership", payment: { ...sampleCase.payment, status: "paid_online" } };
    staffRequest.mockImplementation(async (path: string) => path.endsWith("/bulk/approve")
      ? { decided: 2, ids: [12, 13] } : { count: 2, bulk_keep_membership: true, results: [memberCase, { ...memberCase, id: 13 }] });
    renderQueue();
    fireEvent.click(await screen.findByRole("button", { name: "Decide several at once" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all 2" }));
    fireEvent.click(screen.getByRole("button", { name: /Approve refunds…/ }));
    const dialog = within(await screen.findByRole("dialog"));
    const confirm = dialog.getByRole("button", { name: "Approve refunds" });
    expect(confirm).toBeDisabled();
    expect(dialog.getByRole("radio", { name: "End the membership terms" })).not.toBeChecked();
    fireEvent.click(dialog.getByRole("radio", { name: "Keep the memberships" }));
    fireEvent.click(confirm);
    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith("/admin/makerspaces/7/refund-cases/bulk/approve",
      { method: "POST", body: JSON.stringify({ ids: [12, 13], reason: "", keep_membership: true }) }));
  });

  it("explains figures and errors in plain words", () => {

    expect(policySentence({ rule: "policy", band: "partial", partial_percent: 50, minutes_before_start: 1500,
      fee_applied: "2.00" })).toBe("Cancelled 25 hours before the start. The policy refunds 50% of the amount. A cancellation fee of 2.00 is taken off.");
    expect(policySentence({ rule: "policy", area: "membership", band: "pro_rata", fee_applied: "0.00" }))
      .toBe("Membership term cancelled. The policy refunds the unused part of the term.");
    const taken = "Staff took this place away and no refund policy is set, so the full remaining amount is offered. You decide.";
    expect(policySentence({ rule: "space_ended_no_policy" })).toBe(taken);
    expect(policySentence({ shares: [{ rule: "space_ended_no_policy", band: "full" }] })).toBe(taken);
    expect(policySentence({ rule: "staff_cancelled_full" })).toMatch(/Staff cancelled this booking/);
    expect(formatWindow(2880)).toBe("2 days before");
    expect(formatWindow(0)).toBe("until the start");
    expect(caseErrorMessage(new StructuredApiError(409, { detail: "x", code: "refund_rail_unavailable" }))).toMatch(/Decline the case/);
  });
});
