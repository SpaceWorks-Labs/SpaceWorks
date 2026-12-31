import { describe, expect, it } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { handoutRefusalText, isStaleLendingConflict, lendingRefusalText, renewalRefusalText } from "./lendingRefusals";

// UI-EDIT-A (decision 1121): every lending refusal code from hardware_requests/exceptions.py has staff copy.
const refuse = (status: number, code: string) => new StructuredApiError(status, { code, detail: "English detail." });

describe("lending refusals", () => {
  it.each([
    [409, "invalid_transition", /already moved on/], [409, "deposit_required", /deposit for this request has not been paid/],
    [409, "box_unavailable", /already out on another loan/], [400, "box_validation_error", /box code isn't recognised/],
    [409, "evidence_not_uploaded", /photo hasn't finished uploading/], [503, "evidence_storage_unavailable", /nothing was saved/],
    [409, "insufficient_stock", /isn't enough stock/], [403, "requester_blocked", /blocked from borrowing/],
    [403, "lending_rules", /doesn't meet the lending rules.*manages members can check/],
    [403, "presence_required", /not checked in.*under Members/],
    [403, "membership_paused", /membership is paused.*Resume it/],
    [400, "loan_limit", /as many loans as the space allows/], [400, "item_limit", /more items than the space allows/],
  ])("%s %s reads as plain staff copy", (status, code, copy) => {
    const text = lendingRefusalText(refuse(status, code));
    expect(text).toMatch(copy);
    expect(text).not.toContain("English detail.");
  });

  it("keeps the server message for a code it does not know, and the fallback for a non-error", () => {
    expect(lendingRefusalText(refuse(400, "brand_new"))).toBe("English detail.");
    expect(lendingRefusalText("boom", "Request failed")).toBe("Request failed");
  });

  it("tells the desk, not the borrower, what to do when a handout needs a check-in", () => {
    expect(handoutRefusalText(refuse(403, "presence_required"))).toMatch(/The borrower is not checked in/);
    expect(handoutRefusalText(refuse(403, "tool_unavailable"))).toMatch(/currently unavailable to borrow/);
  });

  it("reads DRF's list-wrapped renewal code and falls back to the lending copy", () => {
    expect(renewalRefusalText(new StructuredApiError(400, { code: ["renewals_off"], detail: ["x"] }))).toMatch(/switched off/);
    expect(renewalRefusalText(refuse(409, "invalid_transition"))).toMatch(/already moved on/);
  });

  it("treats only a 409 invalid_transition as a stale view", () => {
    expect(isStaleLendingConflict(refuse(409, "invalid_transition"))).toBe(true);
    expect(isStaleLendingConflict(refuse(409, "box_unavailable"))).toBe(false);
    expect(isStaleLendingConflict(new Error("x"))).toBe(false);
  });
});
