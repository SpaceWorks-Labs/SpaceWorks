/** space-clock-r2 F5 (guest passes): a day pass is one day of the space. Its end is the next midnight there, so the
 *  shown day is the last one it covers, on the space's calendar. Pacific/Chatham: the pass for 20 December runs
 *  2026-12-19T10:15Z to 2026-12-20T10:15Z. */
import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";

import { guestPassLabel } from "../staff/DirectLoanIssueFields";
import { StaffListContext } from "../staff/StaffListContext";
import { passLastDay, passWindow } from "./labels";
import { GuestPassScanResult } from "./staff/GuestPassScan";

const zone = "Pacific/Chatham";
const from = "2026-12-19T10:15:00Z";
const until = "2026-12-20T10:15:00Z";

it("names the pass's own day, not the day after it", () => {
  expect(passLastDay(until, zone)).toBe("Dec 20, 2026");
  expect(passWindow(from, until, zone)).toBe("Dec 20, 2026");
  expect(passWindow(from, "2026-12-22T10:15:00Z", zone)).toBe("Dec 20, 2026 – Dec 22, 2026");
  expect(guestPassLabel({ is_guest_pass: true, pass_valid_until: until } as never, zone)).toBe("Guest pass until Dec 20, 2026");
});

it("shows a timed pass window and the desk scan on the space's clock, naming the zone", () => {
  expect(passWindow("2026-12-19T05:15:00Z", "2026-12-20T08:15:00Z", zone))
    .toMatch(/^Dec 19, 2026, 7:00\sPM GMT\+13:45 – Dec 20, 2026, 10:00\sPM GMT\+13:45$/);
  render(<StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>
    <GuestPassScanResult result={{ valid: true, holder_name: "Ada", kind: "day", valid_until: "2026-12-19T12:30:00Z", entitlements: undefined } as never} />
  </StaffListContext.Provider>);
  expect(screen.getByText(/Valid until Dec 20, 2026, 2:15\sAM GMT\+13:45\./)).toBeVisible();
});
