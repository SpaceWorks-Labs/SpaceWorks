import { render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";

import { MonthCalendar } from "./MonthCalendar";

it("P2-F16 shows a zero-length event at local midnight on its own day and not the previous one", () => {
  // Midnight on 5 November in Kolkata (UTC+05:30) is 18:30 UTC on the 4th.
  render(<MonthCalendar month="2026-11" timeZone="Asia/Kolkata" label="Lab events" entries={[
    { id: "midnight", startsAt: "2026-11-04T18:30:00Z", endsAt: "2026-11-04T18:30:00Z", label: "Doors marker" },
  ]} />);
  const matches = screen.getAllByText("Doors marker");
  expect(matches).toHaveLength(1);
  const cell = matches[0].closest("td")!;
  expect(within(cell).getByText("5")).toHaveAttribute("aria-hidden", "true");
});
