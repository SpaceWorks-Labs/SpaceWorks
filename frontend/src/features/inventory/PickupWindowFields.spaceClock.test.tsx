/** Decision 2306: "When will you collect?" is typed on the SPACE's clock and says so. Pacific/Chatham (+13:45 in summer,
 *  +12:45 after the April clock change) is nobody's reader zone here, so the old reader-clock payload differed. */
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { PickupWindowFields, pickupWindowPayload, pickupWindowProblem } from "./PickupWindowFields";

const zone = "Pacific/Chatham";

it("sends the window typed on the space's clock, across the clock change", () => {
  expect(pickupWindowPayload({ from: "2030-01-01T10:00", until: "2030-04-08T10:00" }, zone))
    .toEqual({ pickup_from: "2029-12-31T20:15:00.000Z", pickup_until: "2030-04-07T21:15:00.000Z" });
});

it("judges a past collection time by the space's clock", () => {
  // 10:00 on 1 Jan 2030 in Chatham is 20:15Z the day before: already past at 21:00Z.
  expect(pickupWindowProblem({ from: "2030-01-01T10:00", until: "" }, Date.parse("2029-12-31T21:00:00Z"), zone)).toBe("Pick a collection time that hasn't passed.");
});

it("names the space's zone above the fields", () => {
  render(<PickupWindowFields value={{ from: "", until: "" }} onChange={vi.fn()} timeZone={zone} />);
  expect(screen.getByText(`Times are in the space's time zone (${zone}).`)).toBeVisible();
});

it("names a collection time that is no date instead of leaving it out (space-clock-r6 F1)", () => {
  expect(pickupWindowProblem({ from: "", until: "20300-01-01T10:00" }, Date.now(), zone)).toBe("Enter a valid date");
});
