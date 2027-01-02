import { describe, expect, it } from "vitest";
import { issueBlockText } from "./issueBlockText";

describe("issueBlockText", () => {
  it("names each block with its own sentence", () => {
    const reasons = ["deposit_due", "guest_pass", "membership_required", "membership_paused", "term_lapsed",
      "waiver_missing", "not_checked_in", "minor_rules", "not_eligible", "item_archived", "event_only",
      "borrower_blocked", "overdue", "borrow_limit", "lending_rules"];
    expect(new Set(reasons.map(issueBlockText)).size).toBe(reasons.length);
    expect(issueBlockText("something_new")).toMatch(/can't be handed out/);
  });
});
