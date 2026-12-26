import { describe, expect, it } from "vitest";
import { policySentence } from "./RefundCaseRow";

describe("a refund case whose payment time is unknown", () => {
  it("tells staff to check before refunding", () => {
    const share = { reason_code: "membership_cancelled", unfulfilled_admission: true };
    expect(policySentence({ shares: [{ ...share, payment_time_unknown: true }] }))
      .toBe("We do not know when this was paid. It may have been before the deadline. Check before you refund.");
    expect(policySentence({ shares: [share] })).toBeNull();
  });

  it("names both reasons when a cancellation joined a price drop", () => {
    const drop = { source: "price_drop", share: "6.00" };
    const cancelled = { rule: "staff_cancelled_full", reason_code: "staff_cancelled", share: "24.00" };
    expect(policySentence({ shares: [drop, cancelled] })).toBe(
      "Part of the amount is a price that was lowered after this was paid. Staff cancelled this booking, so the full amount is owed.");
    expect(policySentence({ shares: [drop] })).toMatch(/The amount is the difference/);
  });
});
