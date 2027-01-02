import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";

import { MyBookings, type MemberBooking } from "./MyBookings";

const { memberRequest, getAccessToken, availability } = vi.hoisted(() => ({
  memberRequest: vi.fn(), getAccessToken: vi.fn((): string | null => null), availability: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest, getAccessToken }));
vi.mock("./AvailabilityCalendar", () => ({ AvailabilityCalendar: (props: object) => { availability(props); return <p>Taken times</p>; } }));

const booking: MemberBooking = { public_token: "my-token", space_token: "room-token", space_name: "Laser room", timezone: "UTC",
  starts_at: "2030-01-15T10:00:00Z", ends_at: "2030-01-15T11:00:00Z", status: "confirmed",
  cancellation_cutoff_at: "2030-01-14T10:00:00Z", can_cancel: true, can_checkout: true };

beforeEach(() => {
  memberRequest.mockReset();
  memberRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [booking] });
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MyBookings slug="lab" /></QueryClientProvider>);
});

// screens-07 F4: both used to render under the whole list, with no focus move, so nothing seemed to happen.
it("opens cancelling in a dialog that holds the focus", async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Booking actions" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Cancel booking" }));
  const dialog = screen.getByRole("dialog", { name: "Cancel booking" });
  expect(within(dialog).getByText(/Cancel your booking for Laser room\?/)).toBeVisible();
  expect(dialog).toContainElement(document.activeElement as HTMLElement);
});

it("opens check-out in a dialog that holds the focus", async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Check out" }));
  const dialog = screen.getByRole("dialog", { name: "Check out of Laser room" });
  expect(dialog).toContainElement(document.activeElement as HTMLElement);
});

// screens-07 F15
it("shows the current time and what is taken while rescheduling", async () => {
  fireEvent.click(await screen.findByRole("button", { name: "Reschedule booking" }));
  const dialog = screen.getByRole("dialog", { name: "Reschedule booking" });
  expect(within(dialog).getByText(/^Booked now: .*10:00.*11:00/)).toBeVisible();
  expect(within(dialog).getByText("Taken times")).toBeVisible();
  expect(availability).toHaveBeenCalledWith({ makerspaceSlug: "lab", publicToken: "room-token" });
});
