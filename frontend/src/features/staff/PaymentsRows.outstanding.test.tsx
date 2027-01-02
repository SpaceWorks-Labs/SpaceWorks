import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { paymentColumns } from "./PaymentsRows";
import type { PaymentRow } from "./paymentsApi";

const status = paymentColumns({ access: () => ({ record: true, waive: true, refund: false }), pending: false, amendPending: false,
  run: () => {}, onAmend: () => {}, onRefund: () => {}, onCorrectRefund: () => {} }).find(column => column.key === "status")!;
const row = (state: string, notCollectable: boolean) => ({ status: state,
  ledger_flags: { method_label: "", awaiting_confirmation_id: null, open_claim_id: null, open_flags: 0, disputed: false,
    taxed: false, pay_link_available: false, not_collectable: notCollectable } }) as PaymentRow;

// Decision 2412: the row is kept, and says it is not money the space will receive.
it("says there is nothing to collect on a charge nobody can pay any more", () => {
  render(<>{status.render!(row("pending", true))}</>);
  expect(screen.getByText("Nothing to collect")).toBeInTheDocument();
  expect(screen.queryByText("Pending")).not.toBeInTheDocument();
});

it("shows the usual status otherwise", () => {
  render(<>{status.render!(row("pending", false))}</>);
  expect(screen.getByText("Pending")).toBeInTheDocument();
});
