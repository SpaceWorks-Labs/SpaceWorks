import { expect, it } from "vitest";
import { endOfDayIn } from "../staff/HoldRequestDialog";
import { accessEndIso } from "./accessEnd";

it("ends access at the end of the chosen local day, never at UTC midnight before it (UX-B 1.0.0)", () => {
  expect(accessEndIso("2026-12-01", "America/Los_Angeles")).toBe("2026-12-02T07:59:00.000Z");
  expect(accessEndIso("2026-12-01", "Asia/Kolkata")).toBe("2026-12-01T18:29:00.000Z");
  // Never null: to the server that is access with no end (space-clock-r6 F1).
  expect(accessEndIso("20266-12-20", "Asia/Kolkata")).toBe("20266-12-20");
});

it.each([
  ["America/Santiago", "2027-04-03", "2027-04-04T03:59:00.000Z"], // 23:59 comes twice: the second one ends the day
  ["Pacific/Auckland", "2027-04-03", "2027-04-03T10:59:00.000Z"], // the clocks change the next night
  ["America/Santiago", "2026-09-05", "2026-09-06T03:59:00.000Z"], // the next midnight does not exist
])("ends the day in %s on %s where the next day starts (space-clock-r6 F3)", (zone, day, end) => {
  expect(accessEndIso(day, zone)).toBe(end);
  expect(endOfDayIn(day, zone)).toBe(end);
});
