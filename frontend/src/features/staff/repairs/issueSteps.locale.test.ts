import { afterEach, describe, expect, it, vi } from "vitest";

import { activatePseudoLocale, pseudo } from "../../../test/pseudoLocale";
import { stepSpecs } from "./issueSteps";
import type { IssueDetail } from "./repairsApi";

const issue = { quote_amount: "1500.00", quote_currency: "inr", source: "staff" } as IssueDetail;
const option = (spec: ReturnType<typeof stepSpecs>[string], name: string) => spec.fields.find(field => field.name === name);

let restore: (() => void) | null = null;
afterEach(() => { restore?.(); restore = null; vi.useRealTimers(); });

describe("repair step forms (UX-B P2)", () => {
  it("builds priorities, payout methods and submit labels in the active locale", () => {
    restore = activatePseudoLocale(["Urgent", "Bank transfer", "Log visit", "Record payout"]);
    const specs = stepSpecs(issue, []);
    expect(option(specs.triage, "priority")?.options).toContainEqual({ value: "urgent", label: pseudo("Urgent") });
    expect(option(specs.payout, "method")?.options).toContainEqual({ value: "bank_transfer", label: pseudo("Bank transfer") });
    expect(specs.visit.submit).toBe(pseudo("Log visit"));
    expect(specs.payout.submit).toBe(pseudo("Record payout"));
  });

  // persona-fx-workshop F7: the form assumed Indian rupees everywhere.
  it("starts a quote in the space's currency, or the one already quoted", () => {
    const euro = { ...issue, quote_currency: "", space_currency: "eur" } as IssueDetail;
    expect(option(stepSpecs(euro, []).quote, "currency")?.initial).toBe("eur");
    expect(option(stepSpecs({ ...euro, quote_currency: "usd" }, []).quote, "currency")?.initial).toBe("usd");
    expect(option(stepSpecs({ ...euro, space_currency: undefined }, []).quote, "currency")?.initial).toBe("");
  });

  // persona-fx-workshop-r2 F1: the form promises a reader only when somebody will read it.
  it.each([
    ["reporter", "The person who reported it is sent this reason.", "The person who reported it is told it is fixed."],
    ["borrower", "The borrower is told it was closed without a repair, but not this reason.", "The borrower is told it is fixed."],
    ["", undefined, undefined],
  ] as const)("says who will read the reason (%s)", (told_on_close, reject, fix) => {
    const specs = stepSpecs({ ...issue, source: "loan", told_on_close } as IssueDetail, []);
    expect([specs.reject.note, specs.fix.note]).toEqual([reject, fix]);
  });

  it("shows the quote to approve as money", () => {
    // formatMoney instead of the old "1500.00 INR".
    expect(stepSpecs(issue, []).approve.note).toBe("₹1,500.00");
  });

  // Each case is a moment when the device's date and UTC's differ in some zone: just after local midnight
  // (east of UTC, UTC is still yesterday) and just before it (west of UTC, UTC is already tomorrow).
  it.each([
    [new Date(2026, 11, 2, 0, 30), "2026-12-02"],
    [new Date(2026, 11, 1, 23, 30), "2026-12-01"],
  ])("defaults the visit and payout dates to the local day at %s", (now, expected) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(now);
    const specs = stepSpecs(issue, []);
    expect(option(specs.visit, "occurred_on")?.initial).toBe(expected);
    expect(option(specs.payout, "entry_date")?.initial).toBe(expected);
  });

  it("uses the space's clock when the zone is known", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-01T20:00:00Z")); // 2 December in Kolkata, 1 December in New York
    expect(option(stepSpecs(issue, [], [], "Asia/Kolkata").visit, "occurred_on")?.initial).toBe("2026-12-02");
    expect(option(stepSpecs(issue, [], [], "America/New_York").visit, "occurred_on")?.initial).toBe("2026-12-01");
  });
});
