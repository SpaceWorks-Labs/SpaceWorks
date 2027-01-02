import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { MemberPaymentRows, type MemberPayment } from "./MemberPayments";

const base: MemberPayment = {
  id: 5,
  subject_type: "loan_deposit",
  subject_label: "Loan deposit - request #12",
  status: "paid_online",
  amount: "10.00",
  currency: "usd",
  due_date: null,
  due_state: "none",
  checkout_url: "",
  online_payment_available: true,
  settlement: null,
  refunded_amount: 4,
  refunds: [],
  created_at: "2026-10-01T10:00:00Z",
  offline_collection: { upi: null, instructions: "", instructions_unit: null, claim: null, claimable: false },
  still_owed: false,
};

describe("MemberPaymentRows", () => {
  it.each([[true, "Nothing to pay on this page. Check your other pages too."], [false, "Nothing to pay. You are all settled."]] as const)(
    "with more pages %s, an empty To pay view says so (screens-05 F16)", (morePages, text) => {
      render(<MemberPaymentRows onCheckout={vi.fn()} payments={[base]} morePages={morePages} />);
      fireEvent.click(screen.getByRole("radio", { name: morePages ? "To pay" : "To pay (0)" }));
      expect(screen.getByText(text)).toBeVisible();
    });
  it("P4-7 shows native payment guidance without a web payment action", () => {
    render(<MemberPaymentRows onCheckout={vi.fn()} payments={[{
      ...base, status: "pending", continue_in_app: true, online_payment_available: false,
    }]} />);
    expect(screen.getByText("Finish paying in the app.")).toBeVisible();
    expect(screen.queryByRole("button", { name: "Pay online" })).not.toBeInTheDocument();
    expect(screen.queryByText("Pay at the space")).not.toBeInTheDocument();
  });
  it("says why the charge of a rejected registration cannot be paid now", () => {
    const reason = "Do not pay this now: the space rejected the registration.";
    render(<MemberPaymentRows onCheckout={vi.fn()} payments={[{
      ...base, status: "pending", online_payment_available: false, not_payable_reason: reason,
    }]} />);
    expect(screen.getByText(reason)).toBeVisible();
    expect(screen.queryByText("Pay at the space")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Pay online" })).not.toBeInTheDocument();
    expect(screen.queryByText(/You owe/)).not.toBeInTheDocument();
    expect(screen.getByRole("radio", { name: "To pay (0)" })).toBeInTheDocument();
  });
  it("shows the payer the refunds recorded on their charge, never a failed attempt", () => {
    render(
      <MemberPaymentRows
        onCheckout={vi.fn()}
        payments={[{
          ...base,
          refunds: [
            { amount: "4.00", currency: "usd", status: "succeeded", reason: "returned early", settled_at: "2026-10-02T10:00:00Z", method: "", reference: "", refunded_at: null },
            { amount: "1.00", currency: "usd", status: "pending", reason: "", settled_at: null, method: "", reference: "", refunded_at: null },
            { amount: "2.00", currency: "usd", status: "failed", reason: "", settled_at: "2026-10-02T11:00:00Z", method: "", reference: "", refunded_at: null },
          ],
        }]}
      />,
    );

    expect(screen.getByText(/Refunded/)).toHaveTextContent("Refunded $4.00 (returned early)");
    expect(screen.getByText(/Refund pending/)).toHaveTextContent("Refund pending $1.00");
    expect(screen.queryByText(/2\.00 USD/)).toBeNull();
  });

  it("offers a live link from either rail and nothing for a settled charge", () => {
    render(
      <MemberPaymentRows
        onCheckout={vi.fn()}
        payments={[
          { ...base, id: 6, status: "pending", checkout_url: "https://rzp.io/i/live" },
          { ...base, id: 7, status: "paid_offline" },
        ]}
      />,
    );

    const pay = screen.getByRole("link", { name: "Pay now" });
    expect(pay).toHaveAttribute("href", "https://rzp.io/i/live");
    expect(screen.queryAllByRole("link", { name: "Pay now" })).toHaveLength(1);
  });

  it("offers no second, online payment while the payer's \"I paid\" note waits for staff", () => {
    const claim = { id: 1, reference: "UTR123456", paid_on: "2026-11-01", decision_note: "", method: "upi" as const, created_at: "2026-11-01T10:00:00Z" };
    render(
      <MemberPaymentRows
        onCheckout={vi.fn()}
        payments={[
          { ...base, id: 8, status: "pending", subject_label: "Claimed", offline_collection: { upi: null, instructions: "", instructions_unit: null, claimable: false, claim: { ...claim, status: "submitted" } } },
          { ...base, id: 9, status: "pending", subject_label: "Rejected claim", offline_collection: { upi: null, instructions: "", instructions_unit: null, claimable: true, claim: { ...claim, status: "rejected" } } },
        ]}
      />,
    );
    expect(screen.getAllByRole("button", { name: "Pay online" })).toHaveLength(1);
  });

  it("still counts a charge with a reason while the space checks the payer's \"I paid\" note", () => {
    const claim = { id: 1, reference: "UTR123456", paid_on: "2026-11-01", decision_note: "", method: "upi" as const, created_at: "2026-11-01T10:00:00Z", status: "submitted" as const };
    render(<MemberPaymentRows onCheckout={vi.fn()} payments={[{
      ...base, amount: "20.00", currency: "usd", status: "pending", not_payable_reason: "You are on the waiting list.", still_owed: true,
      offline_collection: { upi: null, instructions: "", instructions_unit: null, claimable: false, claim },
    }]} />);
    expect(screen.getByText("You owe $20.00.")).toBeTruthy();
  });

  it("counts a flagged charge of a rejected registration, without any note of the payer", () => {
    render(<MemberPaymentRows onCheckout={vi.fn()} payments={[{
      ...base, amount: "30.00", currency: "usd", status: "pending", not_payable_reason: "Your registration was rejected.", still_owed: true,
    }]} />);
    expect(screen.getByText("You owe $30.00.")).toBeTruthy();
  });

  it("shows a pending donation as an unfinished gift, not a debt", () => {
    render(<MemberPaymentRows onCheckout={vi.fn()} payments={[{ ...base, subject_type: "donation", status: "pending" }]} />);
    expect(screen.getByText("Gift not completed")).toBeVisible();
    expect(screen.queryByText("Pending")).toBeNull();
  });

  it.each([
    ["jpy", "1200.00", /1,200(?!\.)/],
    ["kwd", "1.25", /1\.250/],
  ])("shows a %s charge with that currency's minor-unit digits", (currency, amount, shown) => {
    render(<MemberPaymentRows onCheckout={vi.fn()} payments={[{ ...base, currency, amount }]} />);
    expect(screen.getByText(shown)).toBeVisible();
  });
});

it("hides checkout when the server reports the rail unavailable", () => {
  const pending: MemberPayment = { ...base, status: "pending" };
  const retained = { ...pending, id: 6, checkout_url: "https://rzp.io/i/live" };
  const show = (online: boolean) => <MemberPaymentRows onCheckout={vi.fn()}
    payments={[pending, retained].map(payment => ({ ...payment, online_payment_available: online }))} />;
  const view = render(show(false));
  expect(screen.getByText("Pay at the space")).toBeVisible();
  expect(screen.queryAllByRole("button", { name: "Pay online" })).toHaveLength(0);
  expect(screen.queryAllByRole("link", { name: "Pay now" })).toHaveLength(0);
  view.rerender(show(true));
  expect(screen.getByRole("button", { name: "Pay online" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Pay now" })).toHaveAttribute("href", retained.checkout_url);
});

it("adds amounts owed in each currency's minor units", () => {
  render(<MemberPaymentRows onCheckout={vi.fn()} payments={[
    { ...base, id: 10, status: "pending", amount: "1.255", currency: "kwd" },
    { ...base, id: 11, status: "pending", amount: "0.010", currency: "kwd" },
    { ...base, id: 12, status: "pending", amount: "10.00", currency: "usd" },
    { ...base, id: 13, status: "pending", amount: "0.01", currency: "usd" },
  ]} />);
  expect(screen.getByText(/^You owe /)).toHaveTextContent("You owe KWD 1.265 + $10.01.");
});

it("renders a pending payment without an amount and omits it from the owed total", () => {
  const { amount, ...withoutAmount } = base;
  render(<MemberPaymentRows onCheckout={vi.fn()} payments={[
    { ...withoutAmount, id: 14, status: "pending", subject_label: "Payment without an amount" } as MemberPayment,
    { ...base, id: 15, status: "pending", amount: "12.50", currency: "INR" },
  ]} />);
  expect(screen.getByText("Payment without an amount")).toBeVisible();
  expect(screen.getByText(/^You owe /)).toHaveTextContent(/^You owe ₹12\.50\.$/);
});
