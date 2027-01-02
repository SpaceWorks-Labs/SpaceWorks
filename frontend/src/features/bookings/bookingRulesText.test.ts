import { expect, it } from "vitest";
import { bookingRulesText, bookingSpanText } from "./bookingRulesText";

// screens-07 F13: nobody should have to turn 2880 minutes into two days.
it("says a span in the largest units that are exact", () => {
  expect([45, 60, 90, 120, 1440, 2880, 1500].map(bookingSpanText)).toEqual(
    ["45 minutes", "1 hour", "1 hour 30 minutes", "2 hours", "1 day", "2 days", "25 hours"]);
});

it("writes the rules as whole sentences and leaves out a notice of zero", () => {
  const rules = { minimum_minutes: 60, maximum_minutes: 240, lead_minutes: 2880, advance_days: 1 };
  expect(bookingRulesText(rules)).toBe("Book from 1 hour to 4 hours. Request at least 2 days ahead, and up to 1 day ahead.");
  expect(bookingRulesText({ ...rules, lead_minutes: 0 })).toBe("Book from 1 hour to 4 hours, up to 1 day ahead.");
});
