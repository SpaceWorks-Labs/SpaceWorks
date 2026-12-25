import { describe, expect, it } from "vitest";
import { policySentence } from "./RefundCaseRow";

describe("a refund case whose payment time is unknown", () => {
  it("tells staff to check before refunding", () => {
    const share = { reason_code: "membership_cancelled", unfulfilled_admission: true };
    expect(policySentence({ shares: [{ ...share, payment_time_unknown: true }] }))
      .toBe("We do not know when this was paid. It may have been before the deadline. Check before you refund.");
    expect(policySentence({ shares: [share] })).toBeNull();
  });
});
