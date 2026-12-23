import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { SpaceDiscoveryCalendar } from "./SpaceDiscoveryCalendar";
import { usePublicAvailability, type PublicBookableSpace } from "./publicBookingsApi";

// Line-web-02-r2 F6 (decision 2093): rows are told apart by `booking_id`, never by their times.
vi.mock("./publicBookingsApi", () => ({ usePublicAvailability: vi.fn() }));
const space = { public_token: "bench", name: "Bench", show_public_availability: true, show_public_booker_names: true } as PublicBookableSpace;
type Result = ReturnType<typeof usePublicAvailability>;
const answer = (availability: object[]) => ({ data: { availability }, isLoading: false, error: null }) as unknown as Result;

beforeEach(() => {
  vi.spyOn(Date, "now").mockReturnValue(Date.parse("2026-10-01T00:00:00Z"));
  vi.mocked(usePublicAvailability).mockReset();
});
afterEach(() => { vi.restoreAllMocks(); });

it("renders two bookings with identical times as two entries", () => {
  const at = { starts_at: "2026-11-16T10:00:00Z", ends_at: "2026-11-16T11:00:00Z" };
  vi.mocked(usePublicAvailability).mockReturnValue(answer([
    { ...at, booking_id: "a1", booker_name: "Asha" }, { ...at, booking_id: "b2", booker_name: "Asha" },
  ]));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-11" timeZone="UTC" />);
  expect(screen.getAllByText(/Booked .* · Asha/)).toHaveLength(2);
});

it("keeps one entry per booking id across the two windows of a split month", () => {
  // Europe/London October 2026 is longer than 31 days, so it is read as two windows that both return
  // the bookings crossing the split point; two different bookings share the same times and name.
  const crossing = { starts_at: "2026-10-15T22:00:00Z", ends_at: "2026-10-16T02:00:00Z", booker_name: "Asha" };
  vi.mocked(usePublicAvailability).mockReturnValue(answer([
    { ...crossing, booking_id: "a1" }, { ...crossing, booking_id: "b2" },
  ]));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-10" timeZone="Europe/London" />);
  expect(vi.mocked(usePublicAvailability).mock.calls).toHaveLength(2);
  expect(screen.getAllByText(/Booked .* · Asha/)).toHaveLength(2);
});

it("shows a booking approved between the two window reads once, by its id", () => {
  // The first window still saw the pending event hold; the second sees it confirmed with its name.
  const crossing = { starts_at: "2026-10-15T22:00:00Z", ends_at: "2026-10-16T02:00:00Z", booking_id: "a1" };
  vi.mocked(usePublicAvailability)
    .mockReturnValueOnce(answer([{ ...crossing, booker_name: null, tentative: true }]))
    .mockReturnValueOnce(answer([{ ...crossing, booker_name: "Asha", tentative: false }]));
  render(<SpaceDiscoveryCalendar slug="lab" space={space} month="2026-10" timeZone="Europe/London" />);
  expect(screen.getAllByText(/Tentative|Booked/)).toHaveLength(1);
});
