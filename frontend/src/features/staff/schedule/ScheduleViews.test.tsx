import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { formatLocale } from "../../../lib/format";
import { CalendarGrid } from "./ScheduleViews";

const routing = { slug: "venue", guestOnly: false, singleTenantLocked: false };

it("reads each calendar day as its full date, not only the day number (line-web-02-r5 F3)", () => {
  render(<CalendarGrid days={["2026-12-14", "2026-12-20"]} entries={[]} timeZone="UTC" routing={routing} label="December" />);
  const full = new Date(Date.UTC(2026, 11, 19)).toLocaleDateString(formatLocale(), { dateStyle: "full", timeZone: "UTC" });
  expect(screen.getByText(full)).toHaveClass("sr-only");
  expect(screen.getByText("19")).toHaveAttribute("aria-hidden", "true");
});
