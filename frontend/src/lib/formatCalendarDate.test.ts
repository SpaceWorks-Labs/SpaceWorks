import { describe, expect, it } from "vitest";

import { formatCalendarDate, formatDate } from "./format";

// A date-only value is a calendar day: `new Date("2026-11-02")` is UTC midnight, the 1st anywhere west of UTC.
describe("formatCalendarDate", () => {
  it("reads YYYY-MM-DD at local midnight, so the day shown is the day stored", () => {
    expect(formatCalendarDate("2026-11-02")).toBe(formatDate(new Date(2026, 10, 2)));
    expect(formatCalendarDate("2026-01-01", { year: "numeric", month: "2-digit", day: "2-digit" }))
      .toBe(formatDate(new Date(2026, 0, 1), { year: "numeric", month: "2-digit", day: "2-digit" }));
  });

  it("preserves a calendar day west of UTC while converting an instant", () => {
    const options = { timeZone: "America/Los_Angeles", day: "numeric" } as const;
    expect(formatDate("2026-12-01", options)).toBe("1");
    expect(formatCalendarDate("2026-12-01", options)).toBe("1");
    expect(formatDate("2026-12-01T00:00:00Z", options)).toBe("30");
  });

  it("formats any other input as given", () => {
    expect(formatCalendarDate("2026-11-02T10:00:00Z")).toBe(formatDate("2026-11-02T10:00:00Z"));
  });
});
