import { describe, expect, it } from "vitest";
import { creditLabel, creditStatusLabel, entryStatusLabel, hoursLabel } from "./labels";

describe("volunteer labels", () => {
  it("splits minutes into hours and minutes, dropping whichever part is zero", () => {
    expect(hoursLabel(45)).toBe("45 min");
    expect(hoursLabel(120)).toBe("2 h");
    expect(hoursLabel(135)).toBe("2 h 15 min");
    expect(hoursLabel(0)).toBe("0 min");
  });

  it("names entry and credit statuses, and passes an unknown status through unchanged", () => {
    expect(entryStatusLabel("pending")).toBe("Waiting for approval");
    expect(entryStatusLabel("approved")).toBe("Approved");
    expect(entryStatusLabel("withdrawn")).toBe("withdrawn");
    expect(creditStatusLabel("used")).toBe("Applied to a charge");
    expect(creditStatusLabel("void")).toBe("Voided");
    expect(creditStatusLabel("mystery")).toBe("mystery");
  });

  it("describes a credit as free days or an amount off", () => {
    expect(creditLabel({ kind: "free_days", days: 7, amount: null, currency: null } as never)).toBe("7 free days");
    expect(creditLabel({ kind: "discount", days: null, amount: "5.00", currency: "usd" } as never)).toMatch(/5\.00.* off/);
  });
});
