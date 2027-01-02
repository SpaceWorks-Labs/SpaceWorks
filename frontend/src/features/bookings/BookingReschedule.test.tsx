import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { BookingReschedule } from "./BookingReschedule";
import type { MemberBooking } from "./MyBookings";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async (original) => ({ ...(await original<typeof import("../../lib/api")>()), memberRequest }));

it("keeps the editor open on conflict and refreshes booking and availability caches on success", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  const close = vi.fn();
  const booking = { public_token: "own-token", space_name: "Room" } as MemberBooking;
  memberRequest.mockRejectedValueOnce(new StructuredApiError(409, { code: "booking_conflict", detail: "This slot is occupied" })).mockResolvedValueOnce(booking);
  const { unmount } = render(<QueryClientProvider client={client}><BookingReschedule booking={booking} slug="forge" onClose={close} /></QueryClientProvider>);
  try {
    fireEvent.change(screen.getByLabelText("New start (your local time)"), { target: { value: "2026-10-20T18:00" } });
    fireEvent.change(screen.getByLabelText("New end (your local time)"), { target: { value: "2026-10-20T19:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save new time" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("That time overlaps another booking. Choose a different time.");
    expect(screen.queryByText("This slot is occupied")).toBeNull();
    expect(close).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Save new time" }));
    await waitFor(() => expect(close).toHaveBeenCalledOnce());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "forge"] });
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["public-space-availability"] });
    expect(memberRequest.mock.calls[0][0]).toBe("/public/forge/my-bookings/own-token/reschedule/");
  } finally { unmount(); client.clear(); }
});

it("shows the new price and sends its digest back, or says to ask staff when there is nothing to confirm", async () => {
  memberRequest.mockReset();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const close = vi.fn();
  const booking = { public_token: "own-token", space_name: "Room", status: "confirmed" } as MemberBooking;
  const digest = "a".repeat(64);
  memberRequest
    .mockRejectedValueOnce(new StructuredApiError(409, { code: "price_changed", detail: "x" }))
    .mockRejectedValueOnce(new StructuredApiError(409, { code: "price_changed", detail: "x", confirmation: { charges: "off", quote: null, price_confirmation: digest } }))
    .mockResolvedValueOnce(booking);
  const { unmount } = render(<QueryClientProvider client={client}><BookingReschedule booking={booking} slug="forge" onClose={close} /></QueryClientProvider>);
  try {
    fireEvent.change(screen.getByLabelText("New start (your local time)"), { target: { value: "2026-10-20T18:00" } });
    fireEvent.change(screen.getByLabelText("New end (your local time)"), { target: { value: "2026-10-20T22:00" } });
    fireEvent.click(screen.getByRole("button", { name: "Save new time" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ask the staff to move it for you.");
    fireEvent.click(screen.getByRole("button", { name: "Save new time" }));
    fireEvent.click(await screen.findByRole("button", { name: "Confirm price and save new time" }));
    await waitFor(() => expect(close).toHaveBeenCalledOnce());
    expect(JSON.parse(memberRequest.mock.calls[2][1].body).price_confirmation).toBe(digest);
  } finally { unmount(); client.clear(); }
});
