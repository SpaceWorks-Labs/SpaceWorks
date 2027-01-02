// screens-05 F22: an empty statement is not explained as a missed deadline.
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ReimbursementAppeal } from "./ReimbursementAppeal";

vi.mock("./api", () => ({ reimbursementPath: () => "/r/", useApplicantCommand: () => ({ mutate: vi.fn(), isPending: false, isSuccess: false, error: null }),
  useReimbursement: () => ({ isPending: false, error: null, data: { timezone_name: "Asia/Kolkata", claim: { version: 1, current_revision: 1, decisions: [],
    allowed_actions: ["appeal"], appeal_due_at: "2026-12-20T18:30:00Z" } } }) }));
vi.mock("../stagedForms/useNow", () => ({ useNow: () => Date.parse("2026-12-01T00:00:00Z") }));

it("asks for the statement while there is still time", () => {
  render(<ReimbursementAppeal scope={{ actorId: 1, makerspaceId: 2, eventId: 3 }} />);
  expect(screen.getByRole("button", { name: "Submit appeal" })).toHaveAccessibleDescription("Write your statement first.");
  expect(screen.getByText(/Dec 21, 2026, 12:00\sAM GMT\+5:30/)).toBeVisible();
  fireEvent.change(screen.getByLabelText("Appeal statement"), { target: { value: "The receipt was valid." } });
  expect(screen.getByRole("button", { name: "Submit appeal" })).not.toHaveAttribute("aria-disabled", "true");
});
