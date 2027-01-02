/** space-clock-r3 F5: a booking opened from an event keeps the event's times untouched, also the second 02:30 of the
 *  autumn night in Berlin (2026-10-25T01:30Z), which as text would mean the first (decision 2339). */
import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { EventTimeZone } from "../events/EventTimeInput";
import { StaffBookingForm } from "./StaffBookingForm";
import type { BookableSpace } from "./bookingsApi";

const { create } = vi.hoisted(() => ({ create: vi.fn() }));
vi.mock("./staffBookingApi", () => ({
  useBookingEligibleMembers: () => ({ data: { results: [], next: null, previous: null }, isLoading: false, error: null }),
  useStaffCreateBooking: () => ({ mutate: create, isPending: false, isSuccess: false, error: null }),
  previewStaffBookingPrice: vi.fn(),
}));
vi.mock("./StaffBookingAvailability", () => ({ StaffBookingAvailability: () => null, toLocalInput: () => "" }));
vi.mock("./BookingReadiness", () => ({ StaffBookingReadiness: () => null }));

it("sends an event's second 02:30 back unchanged", () => {
  render(<EventTimeZone.Provider value="Europe/Berlin">
    <StaffBookingForm makerspaceId={2} space={{ id: 4, makerspace_id: 2, machine_type: 9, custom_form: null } as BookableSpace}
      initialWindow={{ starts_at: "2026-10-25T01:30:00Z", ends_at: "2026-10-25T03:00:00Z" }} />
  </EventTimeZone.Provider>);
  expect(screen.getByLabelText("Starts (event time, Europe/Berlin)")).toHaveValue("2026-10-25T02:30");
  fireEvent.click(screen.getByRole("checkbox", { name: "House booking (no member, no charge)" }));
  fireEvent.click(screen.getByRole("button", { name: "Create house booking" }));
  expect(create).toHaveBeenCalledWith(expect.objectContaining({ starts_at: "2026-10-25T01:30:00.000Z", ends_at: "2026-10-25T03:00:00.000Z" }), expect.anything());
});
