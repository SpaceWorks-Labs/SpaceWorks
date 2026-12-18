import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { MoneyNoticeTiming } from "./MoneyNoticeTiming";

it("keeps deadline offsets negative and exposes queue digest without security controls", () => {
  const change = vi.fn();
  render(<MoneyNoticeTiming value={{}} onChange={change} />);
  const reminder = within(screen.getByRole("group", { name: "Claim reminder" }));
  fireEvent.click(reminder.getByRole("checkbox", { name: "1 hours" }));
  expect(change).toHaveBeenLastCalledWith({ "reimbursement.claim_reminder": { offsets: [-604800, -86400, -3600] } });
  fireEvent.click(screen.getByRole("checkbox", { name: "Reimbursement claim submitted" }));
  expect(change).toHaveBeenLastCalledWith({ "reimbursement.claim_submitted": { digest: true } });
  expect(screen.queryByText("Account access restricted")).not.toBeInTheDocument();
});
