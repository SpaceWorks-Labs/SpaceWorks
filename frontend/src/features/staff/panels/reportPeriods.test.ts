import { afterEach, expect, it, vi } from "vitest";
import { presetRange } from "./reportPeriods";

afterEach(() => vi.useRealTimers());

it("counts presets from the space's own day (persona-fx-setup F5)", () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-02-28T20:00:00Z")); // already 1 March in India
  expect(presetRange("month", "Asia/Kolkata")).toEqual({ start: "2026-03-01", end: "2026-03-01" });
  expect(presetRange("last_month", "Asia/Kolkata")).toEqual({ start: "2026-02-01", end: "2026-02-28" });
  expect(presetRange("last_month", "America/New_York")).toEqual({ start: "2026-01-01", end: "2026-01-31" });
  expect(presetRange("7", "Asia/Kolkata")).toEqual({ start: "2026-02-23", end: "2026-03-01" });
  vi.setSystemTime(new Date("2027-01-10T12:00:00Z"));
  expect(presetRange("last_month", "UTC")).toEqual({ start: "2026-12-01", end: "2026-12-31" });
});
