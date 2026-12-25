/** space-clock-r2 F8: a zone the browser does not know never reads as the space's time, and the schedule starts at the
 *  space's midnight even when the zone arrives after the first render (a drawer for another space). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { isoToWallTime } from "../../lib/format";
import { BookingAgenda } from "./BookingAgenda";
import { StaffBookingAvailability } from "./StaffBookingAvailability";
import { StaffListContext } from "./StaffListContext";

const mock = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));

const reader = new Intl.DateTimeFormat().resolvedOptions().timeZone;
beforeEach(() => { mock.request.mockReset(); });

it("does not claim the space's time for a zone the browser does not know, and names the reader's", async () => {
  mock.request.mockResolvedValue({ space_id: 8, timezone: "Not/AZone", range_starts_at: "2026-12-19T00:00:00Z", range_ends_at: "2026-12-20T00:00:00Z",
    opening_intervals: [{ starts_at: "2026-12-19T12:30:00Z", ends_at: "2026-12-19T13:30:00Z" }], busy: [], pending: [],
    requested: { within_rules: true, rule_detail: "", conflict: false, holds_room_on_create: false } });
  render(<StaffBookingAvailability spaceId={8} start="2026-12-19T12:30:00Z" end="2026-12-19T13:30:00Z" />);
  expect(await screen.findByText(new RegExp(`Room calendar in your own time \\(${reader}\\)`))).toBeVisible();
  expect(screen.queryByText(/space's time \(/)).toBeNull();
  const shortName = new Intl.DateTimeFormat("en-US", { timeZoneName: "short" }).formatToParts(new Date("2026-12-19T12:30:00Z"))
    .find(part => part.type === "timeZoneName")!.value;
  expect(screen.getByText(new RegExp(`${shortName.replace("+", "\\+")} –`))).toBeVisible();
});

it("asks the schedule from the space's midnight once the zone arrives", async () => {
  mock.request.mockResolvedValue({ count: 0, next: null, previous: null, results: [], unavailable: [] });
  const zone = "Pacific/Chatham";
  const inSpace = (timezone: string | undefined, children: ReactNode) => <QueryClientProvider client={client}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone } }}>{children}</StaffListContext.Provider>
  </QueryClientProvider>;
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const { rerender } = render(inSpace(undefined, <BookingAgenda spaceId={8} onOpen={vi.fn()} />));
  rerender(inSpace(zone, <BookingAgenda spaceId={8} onOpen={vi.fn()} />));
  await waitFor(() => {
    const listPath = mock.request.mock.calls.map(([path]) => String(path)).filter(path => path.includes("ordering=")).at(-1)!;
    expect(isoToWallTime(new URLSearchParams(listPath.split("?")[1]).get("starts_at")!, zone).slice(11)).toBe("00:00");
  });
});
