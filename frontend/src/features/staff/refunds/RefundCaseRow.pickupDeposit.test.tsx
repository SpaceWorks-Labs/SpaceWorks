import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { PolicySnapshotLine } from "./RefundCaseRow";
import { REASON_LABELS } from "./refundsApi";

it("shows the refund reason and policy for a loan closed before pickup", () => {
  expect(REASON_LABELS.loan_not_collected).toBe("Loan closed before pickup");
  render(<PolicySnapshotLine snapshot={{ rule: "loan_not_collected_full" }} />);
  expect(screen.getByText("The loan closed before pickup. Return the remaining deposit.")).toBeInTheDocument();
});
