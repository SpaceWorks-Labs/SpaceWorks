import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("../../../lib/api", async (original) => ({ ...await original<object>(), staffRequest: vi.fn() }));

import { PolicySnapshotLine, policySentence } from "./RefundCaseRow";
import { RefundDecisionDialog } from "./RefundDecisionDialog";
import { staffRequest } from "../../../lib/api";
import type { RefundCase } from "./refundsApi";

const orderCase: RefundCase = {
  id: 31, kind: "request", area: "events", reason_code: "member_request", member_reason: "", due_amount: "30.00",
  policy_snapshot: { rule: "manual" }, status: "open", approved_amount: null, decision_note: "", refund: null,
  refundable_balance: "30.00", lost_to_dispute: "0.00", lost_in_other_currency: [], needs_finance_approval: false, created_at: "2026-11-01T10:00:00Z", decided_at: null,
  payment: { id: 5, subject_type: "event_order", subject_label: "Robot night", status: "paid_online", amount: "30.00", currency: "usd", member_name: "Ravi" },
};

function mount(refundCase: RefundCase, cancelTicketsAvailable: boolean) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(<QueryClientProvider client={client}>
    <RefundDecisionDialog makerspaceId={7} refundCase={refundCase} onClose={vi.fn()} cancelTicketsAvailable={cancelTicketsAvailable} />
  </QueryClientProvider>);
  fireEvent.click(screen.getByRole("radio", { name: "Approve" }));
}

describe("F11: the refund dialog says what happens to the ticket (decision 2145)", () => {
  it("states plainly that the ticket stays valid when events.refund_cancels_tickets is off", () => {
    mount(orderCase, false);
    expect(screen.getByText(/The ticket stays valid after this refund/)).toBeVisible();
    expect(screen.queryByRole("checkbox", { name: /cancel the tickets/ })).toBeNull();
  });

  it("shows the checkbox with its consequence, not the warning, when the switch is on", () => {
    mount(orderCase, true);
    expect(screen.getByRole("checkbox", { name: "Also cancel the tickets this payment bought" })).toBeVisible();
    expect(screen.getByText(/the tickets stay valid/)).toBeVisible();
    expect(screen.queryByText(/The ticket stays valid after this refund/)).toBeNull();
  });

  it("does not claim a ticket is valid when the cancellation already voided it, or for a non-ticket charge", () => {
    mount({ ...orderCase, reason_code: "event_cancelled" }, false);
    expect(screen.queryByText(/The ticket stays valid/)).toBeNull();
  });

  it("says nothing about tickets on a booking refund", () => {
    mount({ ...orderCase, area: "bookings", payment: { ...orderCase.payment, subject_type: "booking" } }, false);
    expect(screen.queryByText(/The ticket stays valid/)).toBeNull();
  });
});

describe("F12: the policy band of a share-based (ticket order) case", () => {
  const shares = { shares: [
    { rule: "explicit_share", share: "5.00", reason_code: "registration_cancelled", order_id: 4 },
    { rule: "policy", band: "partial", minutes_before_start: 1440, share: "20.00", cancellation_fee: "2.00", fee_applied: "2.00", order_id: 4 },
  ] };

  it("falls back to the last share's facts when the snapshot has no top-level rule", () => {
    // The order share keeps no percentage, so the band is named without a number (never "undefined%").
    expect(policySentence(shares)).toBe("Cancelled 1 day before the start. The policy refunds part of the amount. A cancellation fee of 2.00 is taken off.");
    render(<PolicySnapshotLine snapshot={shares} />);
    expect(screen.getByText(/Cancelled 1 day before the start/)).toBeVisible();
  });

  it("keeps the percentage when a share carries one", () => {
    expect(policySentence({ shares: [{ rule: "policy", band: "partial", partial_percent: 50, minutes_before_start: 120 }] }))
      .toBe("Cancelled 2 hours before the start. The policy refunds 50% of the amount.");
  });

  it("r2 F8: the decision dialog for a ticket share names the percentage the share now records", () => {
    const withPercent = { shares: [{ ...shares.shares[1], partial_percent: 40 }] };
    mount({ ...orderCase, policy_snapshot: withPercent }, false);
    expect(screen.getByText("Cancelled 1 day before the start. The policy refunds 40% of the amount. A cancellation fee of 2.00 is taken off."))
      .toBeVisible();
  });

  it("keeps a top-level rule first", () => {
    expect(policySentence({ rule: "event_cancelled_full", shares: shares.shares })).toMatch(/full amount is owed/);
  });
});

it("sends a decimal comma as the dot decimal the server takes (screens-01b F33)", async () => {
  vi.mocked(staffRequest).mockResolvedValue({} as never);
  mount(orderCase, false);
  fireEvent.change(screen.getByLabelText("Amount to refund"), { target: { value: "12,50" } });
  fireEvent.click(screen.getByRole("button", { name: /^Refund \$12\.50/ }));
  await waitFor(() => expect(staffRequest).toHaveBeenCalled());
  const body = vi.mocked(staffRequest).mock.calls.map(([, init]) => init?.body).find(Boolean);
  expect(JSON.parse(String(body)).amount).toBe("12.50");
});

it("B25-r9 F7: names what the bank took back in a dispute, and says nothing without one", () => {
  mount({ ...orderCase, refundable_balance: "0.00", lost_to_dispute: "30.00" }, false);
  expect(screen.getByText(/^The bank already took .*30\.00 back in a dispute\./)).toBeVisible();
  cleanup();
  mount({ ...orderCase, lost_to_dispute: "0.00" }, false);
  expect(screen.queryByText(/back in a dispute/)).toBeNull();
});
