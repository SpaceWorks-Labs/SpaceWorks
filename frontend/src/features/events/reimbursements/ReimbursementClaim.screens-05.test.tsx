// screens-05 F5: never "saved" over unsaved expenses. F13: no exchange questions for a receipt in the award currency.
import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { ReimbursementClaim } from "./ReimbursementClaim";
import type { ClaimLine } from "./types";

const mocked = vi.hoisted(() => ({ mutate: vi.fn(), success: false, row: undefined as unknown }));
vi.mock("./api", () => ({ reimbursementPath: () => "/r/", useReimbursement: () => ({ data: mocked.row, error: null, refetch: vi.fn() }),
  useApplicantCommand: () => ({ mutate: mocked.mutate, isPending: false, error: null, isSuccess: mocked.success }) }));
vi.mock("../stagedForms/useNow", () => ({ useNow: () => Date.parse("2026-12-01T00:00:00Z") }));

const line = (over: Partial<ClaimLine> = {}): ClaimLine => ({ line_uuid: "a", category: "rail", vendor: "State bus", description: "Trip", traveller: "Asha",
  expense_date: "2026-11-20", original_amount_minor: 45000, original_currency: "INR", fx_rate: "1", rate_date: "", rate_source: "receipt", source_note: "",
  route: {}, receipt: { asset_id: 5, generation: 1, sha256: "a".repeat(64), receipt_total_minor: 45000 }, ...over });
const show = (draft: ClaimLine) => {
  const claim = { id: 9, uuid: "c", version: 4, state: "draft", display_state: "draft", current_revision: 1, effective_due_at: "2026-12-20T00:00:00Z",
    info_due_at: null, allowed_actions: ["edit", "submit"], decisions: [], draft: { lines: [draft] } };
  mocked.row = { timezone_name: "Asia/Kolkata", programme: { currency: "INR", allowed_categories: ["rail"] }, award: { currency: "INR" }, claim, allowed_actions: [] };
  render(<ReimbursementClaim scope={{ actorId: 1, makerspaceId: 2, eventId: 41 }} />);
};
beforeEach(() => { mocked.mutate.mockReset(); mocked.success = false; });

it("says the expenses are unsaved after an edit that follows a save", () => {
  mocked.success = true;
  show(line());
  expect(screen.getByText("Your claim was saved.")).toBeVisible();
  fireEvent.change(screen.getByLabelText("Vendor"), { target: { value: "City bus" } });
  expect(screen.getByText("You have unsaved expenses.")).toBeVisible();
  expect(screen.queryByText("Your claim was saved.")).toBeNull();
});

it("saves a rupee receipt of a rupee award without asking for an exchange rate", () => {
  show(line());
  expect(screen.queryByLabelText("Exchange-rate date")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save claim draft" }));
  expect(screen.queryByRole("alert")).toBeNull();
  expect(mocked.mutate.mock.calls[0][0].body.lines[0]).toMatchObject({ fx_rate: "1", rate_date: "2026-11-20", rate_source: "receipt", source_note: "" });
});

it("still asks for the rate of a foreign receipt", () => {
  show(line({ original_currency: "EUR" }));
  expect(screen.getByLabelText("Exchange-rate date")).toBeRequired();
  fireEvent.click(screen.getByRole("button", { name: "Save claim draft" }));
  expect(screen.getByRole("alert")).toBeVisible();
  expect(mocked.mutate).not.toHaveBeenCalled();
});

it("names the clock of the deadline (r2 F6)", () => {
  show(line());
  expect(screen.getByText(/Due Dec 20, 2026, 5:30\sAM GMT\+5:30/)).toBeVisible();
});

it("names emptied lodging nights at the box, saves nothing, and saves exactly the nights typed (line-web-04b-r5)", () => {
  show(line({ category: "lodging", lodging_starts_on: "2026-11-20", lodging_ends_on: "2026-11-22", lodging_nights: 2 }));
  const nights = screen.getByRole("spinbutton", { name: "Nights" });
  expect(nights).toHaveValue(2);
  fireEvent.change(nights, { target: { value: "" } });
  expect(screen.getByText("Enter a number.")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Save claim draft" }));
  expect(mocked.mutate).not.toHaveBeenCalled();
  fireEvent.change(nights, { target: { value: "3" } });
  expect(screen.queryByText("Enter a number.")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "Save claim draft" }));
  expect(mocked.mutate.mock.calls[0][0].body.lines[0]).toMatchObject({ lodging_nights: 3 });
});
