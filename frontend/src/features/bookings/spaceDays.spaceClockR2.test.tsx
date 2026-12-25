/** space-clock-r2 F5 (room availability, shop report): a 14-day window and a report's "today" start from the space's
 *  midnight; the calendar learns the zone from the availability answer. At 2026-12-19T12:30Z it is already 20 December in Pacific/Chatham (midnight there was 10:15Z). */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { ShopReports } from "../staff/shop/ShopReports";
import { StaffListContext } from "../staff/StaffListContext";
import { AvailabilityCalendar } from "./AvailabilityCalendar";

const mocks = vi.hoisted(() => ({ availability: vi.fn(), staff: vi.fn() }));
vi.mock("./publicBookingsApi", async original => ({ ...(await original<object>()), usePublicAvailability: mocks.availability }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), staffRequest: mocks.staff }));

beforeEach(() => { vi.useFakeTimers({ toFake: ["Date"] }); vi.setSystemTime(new Date("2026-12-19T12:30:00Z")); });
afterEach(() => { vi.useRealTimers(); });

it("asks room availability from the space's midnight", () => {
  mocks.availability.mockReturnValue({ data: { timezone: "Pacific/Chatham" } });
  render(<AvailabilityCalendar makerspaceSlug="lab" publicToken="room" />);
  expect(mocks.availability).toHaveBeenLastCalledWith("lab", "room", "2026-12-19T10:15:00.000Z", "2027-01-02T10:15:00.000Z");
  expect(screen.getByText("Dec 20, 2026 – Jan 2, 2027")).toBeVisible();
});

it("ends the shop report on the space's today", async () => {
  mocks.staff.mockResolvedValue({ by_currency: [] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 4, timezone: "Pacific/Chatham" } }}>
      <ShopReports makerspaceId={4} /></StaffListContext.Provider></QueryClientProvider>);
  await waitFor(() => expect(mocks.staff).toHaveBeenCalledWith(expect.stringContaining("from=2026-10-01&to=2026-12-20")));
});
