import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { BookingReschedule } from "./BookingReschedule";
import type { MemberBooking } from "./MyBookings";

// UIUX-AUDIT-1.0.0 (UX-A, decision 627): My bookings lists times in the booking's zone, so the new
// time is entered and sent on that same clock, and the label names it.
const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest }));

it("reads the new time on the space's clock", async () => {
  memberRequest.mockResolvedValue({});
  const booking = { public_token: "own-token", space_name: "Room", timezone: "Asia/Kolkata" } as MemberBooking;
  render(<QueryClientProvider client={new QueryClient()}><BookingReschedule booking={booking} slug="forge" onClose={vi.fn()} /></QueryClientProvider>);
  fireEvent.change(screen.getByLabelText("New start (Asia/Kolkata)"), { target: { value: "2030-01-15T09:30" } });
  fireEvent.change(screen.getByLabelText("New end (Asia/Kolkata)"), { target: { value: "2030-01-15T10:30" } });
  fireEvent.click(screen.getByRole("button", { name: "Save new time" }));
  await waitFor(() => expect(memberRequest).toHaveBeenCalled());
  expect(JSON.parse(String(memberRequest.mock.calls[0][1].body))).toEqual({ starts_at: "2030-01-15T04:00:00.000Z", ends_at: "2030-01-15T05:00:00.000Z" });
});
