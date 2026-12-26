import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { PolicySnapshotLine } from "./RefundCaseRow";
import { REASON_LABELS } from "./refundsApi";

it("shows the refund reason and policy for a loan closed before pickup", () => {
  expect(REASON_LABELS.loan_not_collected).toBe("Loan closed before pickup");
  render(<PolicySnapshotLine snapshot={{ rule: "loan_not_collected_full" }} />);
  expect(screen.getByText("The loan closed before pickup. Return the remaining deposit.")).toBeInTheDocument();
});

it("B25-r9 O5: says that part of the order's money went back without a ticket named", () => {
  render(<PolicySnapshotLine currency="usd" snapshot={{ shares: [{ rule: "policy", unplaced: "50.00" }, { rule: "explicit_share" }] }} />);
  expect(screen.getByText(/^\$50\.00 of this order already went back without saying for which ticket\./)).toBeInTheDocument();
});
