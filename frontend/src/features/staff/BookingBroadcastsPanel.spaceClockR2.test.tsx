/** space-clock-r2 F4: the booker broadcast window picks future bookings of the space, so it is typed and shown on the
 *  space's clock and names the zone. Pacific/Chatham: 2026-12-20T02:15 there is 2026-12-19T12:30Z. */
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { BookingBroadcastsPanel } from "./BookingBroadcastsPanel";
import { StaffListContext } from "./StaffListContext";

const { hook } = vi.hoisted(() => ({ hook: vi.fn() }));
vi.mock("./units/unitLimit", () => ({ useUnitLimited: () => false }));
vi.mock("./bookingBroadcastsApi", () => ({ useBookingBroadcasts: hook }));

const zone = "Pacific/Chatham";
const compose = vi.fn();
const draft = { id: 7, space: 9, subject: "Workshop closed", body: "Hi", statuses: ["confirmed"], window_start: "2026-12-19T12:30:00Z",
  window_end: "2027-04-04T20:15:00Z", created_at: "2026-12-01T09:00:00Z", status: "draft" };
hook.mockReturnValue({ history: { data: { count: 1, next: null, previous: null, results: [draft] }, isLoading: false, error: null },
  compose: { mutate: compose, isPending: false, error: null }, action: { mutate: vi.fn(), reset: vi.fn(), isPending: false, error: null } });

const show = () => render(<StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 3, timezone: zone } }}>
  <BookingBroadcastsPanel makerspaceId={3} spaceId={9} /></StaffListContext.Provider>);

it("sends the typed window as the space's instants", () => {
  show();
  expect(screen.queryByText(/device timezone/)).toBeNull();
  fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "Closed" } });
  fireEvent.change(screen.getByLabelText("Message"), { target: { value: "Hi" } });
  fireEvent.change(screen.getByLabelText(`Booking starts from (space time, ${zone}; blank means now)`), { target: { value: "2026-12-20T02:15" } });
  fireEvent.change(screen.getByLabelText(`Booking starts before (space time, ${zone})`), { target: { value: "2027-04-05T09:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save draft" }));
  expect(compose.mock.calls[0][0]).toMatchObject({ window_start: "2026-12-19T12:30:00.000Z", window_end: "2027-04-04T20:15:00.000Z" });
});

it("names the space's zone in the list and in the send confirmation", () => {
  show();
  expect(screen.getByText(/Dec 20, 2026, 2:15\sAM GMT\+13:45 – Apr 5, 2027, 9:00\sAM GMT\+12:45/)).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Send broadcast" }));
  expect(screen.getByRole("dialog", { name: "Send this broadcast?" })).toHaveTextContent(/between Dec 20, 2026, 2:15\sAM GMT\+13:45 and Apr 5, 2027, 9:00\sAM GMT\+12:45/);
});
