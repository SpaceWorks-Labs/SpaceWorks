import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { clearToasts } from "../../components/ui/toastStore";
import { StructuredApiError } from "../../lib/api";
import { NetworkError } from "../../lib/api/errors";
import { expectNoA11yViolations } from "../../test/axe";
import { PaymentRefundDialog, validateRefundAmount } from "./PaymentRefundDialog";
import { formatMoney, refundErrorMessage, remainingRefundable, type PaymentRow } from "./paymentsApi";

const { staffRequest } = vi.hoisted(() => ({ staffRequest: vi.fn() }));

vi.mock("../../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../../lib/api")>("../../lib/api");
  return { ...actual, staffRequest };
});

const payment: PaymentRow = {
  id: 41,
  subject_type: "booking",
  subject_id: 9,
  subject_label: "Laser cutter booking",
  status: "paid_online",
  amount: "100.00",
  currency: "usd",
  refunded_amount: "20.00",
  refunds: [
    { id: 1, amount: "20.00", currency: "usd", status: "succeeded", reason: "Overcharge", created_at: "2026-08-01T10:00:00Z", settled_at: "2026-08-01T10:00:05Z" },
    { id: 2, amount: "10.00", currency: "usd", status: "pending", reason: "", created_at: "2026-08-02T10:00:00Z", settled_at: null },
    { id: 3, amount: "5.00", currency: "usd", status: "failed", reason: "", created_at: "2026-08-03T10:00:00Z", settled_at: "2026-08-03T10:00:05Z" },
  ],
  created_at: "2026-07-20T10:00:00Z",
  updated_at: "2026-07-20T10:00:00Z",
};

function renderDialog(row: PaymentRow = payment) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(queryClient, "invalidateQueries");
  const onClose = vi.fn();
  const view = render(
    <QueryClientProvider client={queryClient}>
      <PaymentRefundDialog makerspaceId={7} payment={row} onClose={onClose} />
    </QueryClientProvider>,
  );
  return { ...view, invalidate, onClose };
}

beforeEach(() => {
  clearToasts();
  staffRequest.mockReset();
  staffRequest.mockResolvedValue({ ...payment, refunded_amount: "90.00" });
});

describe("PaymentRefundDialog", () => {
  it("shows the remaining balance in the currency's own minor unit, not two places (PAY-REVIEW)", () => {
    const kwd: PaymentRow = { ...payment, amount: "10.000", currency: "kwd", refunded_amount: "8.745",
      refunds: [{ ...payment.refunds[0], amount: "8.745", currency: "kwd" }] };
    renderDialog(kwd);
    expect(screen.getByText(`remaining ${formatMoney("1.255", "kwd").replace(/\s/g, " ")}`, { exact: false })).toBeVisible();
  });

  it("counts pending and succeeded refunds against the balance, never failed ones", () => {
    expect(remainingRefundable(payment)).toBe(70);
    expect(validateRefundAmount("70.00", 70)).toBeNull();
    expect(validateRefundAmount("70.01", 70)).toMatch(/exceed/);
    expect(validateRefundAmount("0", 70)).toMatch(/greater than zero/);
    expect(validateRefundAmount("1.2345", 70)).toMatch(/decimals/);
  });

  it("lists the refunds, defaults the amount to the remaining balance and posts the refund", async () => {
    const { container, invalidate, onClose } = renderDialog();

    expect(screen.getByRole("dialog")).toBeVisible();
    expect(screen.getByText("Overcharge", { exact: false })).toBeVisible();
    expect(screen.getByText("Pending")).toBeVisible();
    expect(screen.getByRole("textbox", { name: "Refund amount" })).toHaveValue("70.00");

    fireEvent.change(screen.getByRole("textbox", { name: "Refund amount" }), { target: { value: "25.50" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Reason (optional)" }), { target: { value: "Damaged on arrival" } });
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));

    await waitFor(() => expect(staffRequest).toHaveBeenCalledWith(
      "/admin/makerspace/7/payments/41/refund",
      { method: "POST", headers: { "Idempotency-Key": expect.any(String) }, body: JSON.stringify({ amount: "25.50", reason: "Damaged on arrival" }) },
    ));
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 7] });

    await expectNoA11yViolations(container);
  });

  it("sends the same idempotency key on retry and refreshes the balance after an ambiguous failure", async () => {
    staffRequest.mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable", detail: "Try again." }));
    const { invalidate } = renderDialog();
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    await screen.findByRole("alert");
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["payments", 7] });
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(2));
    const [first, second] = staffRequest.mock.calls.map(([, init]) => init.headers["Idempotency-Key"]);
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(second).toBe(first);
  });

  it("money-once: closed after a lost answer and opened again, the same part refund goes out with the same key", async () => {
    staffRequest.mockRejectedValueOnce(new NetworkError());
    const press = (amount: string) => {
      fireEvent.change(screen.getByRole("textbox", { name: "Refund amount" }), { target: { value: amount } });
      fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    };
    const first = renderDialog();
    press("10");
    expect(await screen.findByRole("alert")).toHaveTextContent(/may already be saved/);
    first.unmount();
    const again = renderDialog();
    press("10");
    await waitFor(() => expect(again.onClose).toHaveBeenCalled());
    again.unmount();
    const next = renderDialog(); // clearly answered: the next one is a new refund
    press("10");
    await waitFor(() => expect(next.onClose).toHaveBeenCalled());
    const [lost, retry, fresh] = staffRequest.mock.calls.map(([, init]) => init.headers["Idempotency-Key"]);
    expect(retry).toBe(lost);
    expect(fresh).not.toBe(lost);
  });

  it("B25-r9 O3 O4: offers what the server says is left, and names what the bank took", () => {
    const row: PaymentRow = { ...payment, amount: "200.00", refunds: [], refundable_balance: "50.00", lost_to_dispute: "150.00",
      lost_in_other_currency: [{ amount: "9.00", currency: "eur" }] };
    expect(remainingRefundable(row)).toBe(50);
    renderDialog(row);
    expect(screen.getByRole("textbox", { name: "Refund amount" })).toHaveValue("50.00");
    expect(screen.getByText(/The bank already took \$150\.00 back in a dispute/)).toBeVisible();
    expect(screen.getByText(/also took €9\.00 back in a dispute, in another currency/)).toBeVisible();
  });

  it("refuses an over-balance amount locally without calling the API", () => {
    renderDialog();

    fireEvent.change(screen.getByRole("textbox", { name: "Refund amount" }), { target: { value: "80" } });
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));

    expect(screen.getByText("Refund amount cannot exceed the remaining balance.")).toBeVisible();
    expect(staffRequest).not.toHaveBeenCalled();
  });

  it("uses a new key on a deliberate retry after the provider definitively rejected the refund", async () => {
    staffRequest
      .mockRejectedValueOnce(new StructuredApiError(502, { code: "refund_provider_failed" }))
      .mockRejectedValueOnce(new StructuredApiError(503, { code: "service_unavailable" }));
    renderDialog();
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/No money was sent back/);
    fireEvent.change(screen.getByRole("textbox", { name: "Refund amount" }), { target: { value: "25.50" } });
    fireEvent.change(screen.getByRole("textbox", { name: "Reason (optional)" }), { target: { value: "Corrected amount" } });
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    await screen.findByRole("alert");
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    await waitFor(() => expect(staffRequest).toHaveBeenCalledTimes(3));
    const [first, second, third] = staffRequest.mock.calls.map(([, init]) => init);
    expect(second.headers["Idempotency-Key"]).not.toBe(first.headers["Idempotency-Key"]);
    expect(third.headers["Idempotency-Key"]).toBe(second.headers["Idempotency-Key"]);
    expect(JSON.parse(second.body)).toEqual({ amount: "25.50", reason: "Corrected amount" });
  });

  it("turns the backend refund codes into readable messages", async () => {
    staffRequest.mockRejectedValue(new StructuredApiError(502, { detail: "The payment provider rejected the refund.", code: "refund_provider_failed" }));
    renderDialog();

    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));

    expect(await screen.findByRole("alert")).toHaveTextContent("The payment provider rejected the refund. No money was sent back");
    expect(refundErrorMessage(new StructuredApiError(400, { code: "refund_not_online" }))).toMatch(/settled online/);
    expect(refundErrorMessage(new StructuredApiError(400, { code: "refund_exceeds_balance" }))).toMatch(/remaining refundable balance/);
    expect(refundErrorMessage(new StructuredApiError(400, { code: "refund_amount_invalid" }))).toMatch(/greater than zero/);
    expect(refundErrorMessage(new StructuredApiError(403, { detail: "Permission denied." }))).toBe("Permission denied.");
  });
  it("keeps the refund dialog open while money is being returned", async () => {
    let finish: ((value: PaymentRow) => void) | undefined;
    staffRequest.mockImplementation(() => new Promise(resolve => { finish = resolve; }));
    const { onClose } = renderDialog();
    fireEvent.click(screen.getByRole("button", { name: /^Refund / }));
    await screen.findByRole("button", { name: "Recording refund…" });
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onClose).not.toHaveBeenCalled();
    finish?.(payment);
    await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
  });
});

it("takes a decimal comma, and puts a date problem on the date (screens-01b F21 F33)", async () => {
  expect(validateRefundAmount("12,50", 70, "eur")).toBeNull();
  renderDialog({ ...payment, status: "paid_offline" });
  const amount = screen.getByLabelText(/Refund amount/);
  const date = document.querySelector('input[type="datetime-local"]') as HTMLInputElement;
  fireEvent.change(date, { target: { value: "" } });
  fireEvent.submit(document.getElementById("payment-refund-form")!);
  await waitFor(() => expect(date).toHaveAccessibleDescription(/.+/));
  expect(amount).not.toHaveAttribute("aria-invalid", "true");
  expect(staffRequest).not.toHaveBeenCalled();
});

describe("a part refund of a ticket order with several places (decision 2265)", () => {
  const order: PaymentRow = { ...payment, subject_type: "event_order", amount: "20.00", refunded_amount: "0", refunds: [] };
  const places = [
    { seat_id: 9, number: 1, ticket: "General", status: "claimed", attendee: "a***@example.test", price: "10.00", returned: "0" },
    { seat_id: 10, number: 2, ticket: "General", status: "unclaimed", attendee: "", price: "10.00", returned: "4.00" }];
  const refundTen = () => {
    fireEvent.change(screen.getByLabelText("Refund amount"), { target: { value: "10" } });
    fireEvent.click(screen.getByRole("button", { name: /^Refund \$10/ }));
  };
  const sent = () => JSON.parse(staffRequest.mock.calls.at(-1)![1].body);

  it("asks which place the money is for and sends the answer", async () => {
    staffRequest.mockRejectedValueOnce(new StructuredApiError(409, { code: "refund_place_required", detail: "x", places }));
    const { container, onClose } = renderDialog(order);
    expect(screen.getByText(/nobody has taken yet can no longer be taken once its money went back/)).toBeVisible();
    refundTen();
    const group = await screen.findByRole("group", { name: "Which place is this money for?" });
    expect(group).toHaveFocus();
    expect(sent()).not.toHaveProperty("seat_ids");
    expect(group).toHaveTextContent("$4.00 already returned");
    await expectNoA11yViolations(container);
    fireEvent.click(screen.getByRole("checkbox", { name: /Place 2/ }));
    refundTen();
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(sent().seat_ids).toEqual([10]);
  });

  it("B25-r9 F3: shows money that waits apart, and why it cannot also go back directly", async () => {
    staffRequest.mockRejectedValueOnce(new StructuredApiError(409, { code: "refund_place_required", detail: "x",
      places: [{ ...places[0], waiting: "10.00" }, places[1]] }));
    renderDialog(order);
    refundTen();
    const group = await screen.findByRole("group", { name: "Which place is this money for?" });
    expect(group).toHaveTextContent("$10.00 waits for a decision");
    expect(group).not.toHaveTextContent("$10.00 already returned");
    const why = "A refund of 10.00 USD for this place waits for a decision. Approve that one instead.";
    staffRequest.mockRejectedValueOnce(new StructuredApiError(409, { code: "refund_waiting_for_place", detail: why, case_id: 4 }));
    fireEvent.click(screen.getByRole("checkbox", { name: /Place 1/ }));
    refundTen();
    expect(await screen.findByText(why)).toBeVisible();
  });

  it("lets staff say the money is for no place", async () => {
    staffRequest.mockRejectedValueOnce(new StructuredApiError(409, { code: "refund_place_required", detail: "x", places }));
    const { onClose } = renderDialog(order);
    refundTen();
    fireEvent.click(await screen.findByRole("checkbox", { name: /Place 1/ }));
    fireEvent.click(screen.getByRole("checkbox", { name: /For none of them/ }));
    expect(screen.getByRole("checkbox", { name: /Place 1/ })).not.toBeChecked();
    refundTen();
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(sent().seat_ids).toEqual([]);
  });
});
