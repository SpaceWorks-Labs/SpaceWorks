/** Decision 2306: room and machine bookings read and are typed on the SPACE's clock, naming the zone when it is not
 *  the reader's. Pacific/Chatham (+13:45 in summer, +12:45 after the clocks go back in April) is nobody's reader zone
 *  here, so the old reader-clock code showed other hours, sent other instants and never named the zone. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeEach, expect, it, vi } from "vitest";

import { isoToWallTime } from "../../lib/format";
import { BookingAgenda } from "./BookingAgenda";
import { BookingReservationEditor } from "./BookingReservationEditor";
import type { BookableSpace, Booking } from "./bookingsApi";
import { MachineBookingsScreen } from "./panels/machine/MachineBookingsScreen";
import { AffectedBookingRow } from "./repairs/AffectedBookings";
import { StaffListContext } from "./StaffListContext";
import { StaffOrganizationBookingForm } from "./StaffOrganizationBookingForm";

const mock = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), staffRequest: mock.request }));
vi.mock("./StaffBookingAvailability", () => ({ StaffBookingAvailability: () => null }));

const zone = "Pacific/Chatham";
const inSpace = (children: ReactNode) => <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
  <StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 2, timezone: zone } }}>{children}</StaffListContext.Provider>
</QueryClientProvider>;
const booking = {
  id: 4, public_token: "r", space_id: 8, name: "Maker", email: "", phone: "", status: "confirmed", note: "", payment: null,
  starts_at: "2099-12-19T12:30:00Z", ends_at: "2099-12-19T13:30:00Z", created_at: "2026-10-15T10:00:00Z", linked_event: null,
} as unknown as Booking;

beforeEach(() => { mock.request.mockReset(); });

it("books for an organization on the space's clock, across the April clock change", async () => {
  mock.request.mockImplementation(async (path: string) => path.endsWith("/choices/")
    ? [{ organization_id: 5, name: "Robotics club", contacts: [{ member_id: 8, name: "Ada" }] }] : { id: 30, status: "confirmed" });
  render(inSpace(<StaffOrganizationBookingForm makerspaceId={2} space={{ id: 4, makerspace_id: 2 } as BookableSpace} />));
  fireEvent.change(await screen.findByRole("combobox", { name: "Organization" }), { target: { value: "5" } });
  fireEvent.change(screen.getByRole("combobox", { name: "Contact" }), { target: { value: "8" } });
  fireEvent.change(screen.getByLabelText(`Starts (space time, ${zone})`), { target: { value: "2030-01-01T10:00" } });
  fireEvent.change(screen.getByLabelText(`Ends (space time, ${zone})`), { target: { value: "2030-04-08T10:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Create organization booking" }));
  await waitFor(() => expect(mock.request).toHaveBeenCalledWith("/admin/spaces/4/organization-bookings/", expect.objectContaining({
    body: JSON.stringify({ organization_id: 5, contact_member_id: 8, starts_at: "2029-12-31T20:15:00.000Z", ends_at: "2030-04-07T21:15:00.000Z", note: "" }) })));
});

it("moves a reservation to a time typed on the space's clock", async () => {
  mock.request.mockResolvedValue(booking);
  const space = { id: 8, makerspace_id: 3, custom_form: [], cancellation_cutoff_hours: 0 } as unknown as BookableSpace;
  render(inSpace(<BookingReservationEditor space={space} booking={booking} />));
  fireEvent.click(screen.getByRole("button", { name: "Edit booking time" }));
  fireEvent.change(screen.getByLabelText(`New start (space time, ${zone})`), { target: { value: "2099-12-21T09:00" } });
  fireEvent.change(screen.getByLabelText(`New end (space time, ${zone})`), { target: { value: "2099-12-21T10:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save booking time" }));
  await waitFor(() => expect(mock.request).toHaveBeenCalled());
  const body = JSON.parse(mock.request.mock.calls[0][1].body);
  expect([body.starts_at, body.ends_at]).toEqual(["2099-12-20T19:15:00.000Z", "2099-12-20T20:15:00.000Z"]);
});

it("groups the schedule by the space's day and starts it at the space's midnight", async () => {
  mock.request.mockImplementation(async (path: string) => path.includes("ordering=")
    ? { count: 1, next: null, previous: null, results: [booking] } : { unavailable: [], timezone: zone });
  render(inSpace(<BookingAgenda spaceId={8} onOpen={vi.fn()} />));
  expect(await screen.findByText(/2:15\sAM – 3:15\sAM GMT\+13:45/)).toBeVisible();
  expect(screen.getByText("Sunday, December 20, 2099")).toBeVisible();
  const listPath = mock.request.mock.calls.map(([path]) => String(path)).find(path => path.includes("ordering="))!;
  const from = new URLSearchParams(listPath.split("?")[1]).get("starts_at")!;
  expect(isoToWallTime(from, zone).slice(11)).toBe("00:00");
});

it("shows machine-time bookings and outage-hit bookings on the space's clock", async () => {
  mock.request.mockResolvedValue({ count: 1, results: [{ id: 1, machine_id: 10, machine_name: "Laser A", member_name: "Alice",
    status: "confirmed", starts_at: "2027-04-04T20:15:00Z", ends_at: "2027-04-04T21:15:00Z" }] });
  render(inSpace(<MachineBookingsScreen makerspaceId={2} onBack={vi.fn()} />));
  // After the clocks go back on 4 April 2027 the space is at +12:45: 20:15Z is 09:00 on the 5th.
  expect(await screen.findByText(/Apr 5, 2027,? 9:00\sAM GMT\+12:45 · Apr 5, 2027,? 10:00\sAM GMT\+12:45/)).toBeVisible();
  render(inSpace(<AffectedBookingRow row={{ id: 7, starts_at: "2026-12-19T12:30:00Z", status: "confirmed" }} />));
  expect(screen.getByText(/Dec 20, 2026,? 2:15\sAM GMT\+13:45/)).toBeVisible();
});
