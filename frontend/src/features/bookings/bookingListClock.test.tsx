process.env.TZ = "Europe/Berlin";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { expect, it, vi } from "vitest";

import { ContextualRequest } from "../inventory/ContextualRequest";
import { PendingIntake } from "../inventory/contextualIntake";
import { BookingQueuePanel } from "../staff/BookingQueuePanel";
import { StaffListContext } from "../staff/StaffListContext";
import { MyBookings } from "./MyBookings";

const { memberRequest, staffRequest } = vi.hoisted(() => ({ memberRequest: vi.fn(), staffRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...(await original<object>()), memberRequest, staffRequest, getAccessToken: () => null }));

// screens-01a-r4 sweep: a booking reads on the space's clock (decision 2306). 21:30 in Berlin is 2:00 the next day in Kolkata.
const times = { starts_at: "2030-01-15T20:30:00Z", ends_at: "2030-01-15T21:30:00Z" };
const booking = { public_token: "room-token", space_name: "Hall", timezone: "Asia/Kolkata", ...times, status: "confirmed",
  cancellation_cutoff_at: "2030-01-14T10:00:00Z", can_cancel: true };
const show = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>{ui}</QueryClientProvider>);

it("dates a member's booking by the space's day", async () => {
  memberRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [booking] });
  show(<MyBookings slug="lab" />);
  expect(await screen.findByLabelText("January 16, 2030")).toBeVisible();
});

it("shows the staff booking queue on the space's clock and names it", async () => {
  staffRequest.mockResolvedValue({ count: 1, next: null, previous: null, results: [{ id: 41, space_id: 4, space_name: "Hall", name: "Ada", email: "", phone: "",
    status: "confirmed", custom_answers: null, payment: null, ...times }] });
  show(<StaffListContext.Provider value={{ ownerName: "", canShare: false, makerspace: { id: 7, timezone: "Asia/Kolkata" } }}>
    <BookingQueuePanel makerspaceId={7} status="all" onStatus={vi.fn()} onOpenBooking={vi.fn()} /></StaffListContext.Provider>);
  expect(await screen.findByLabelText("January 16, 2030")).toBeVisible();
  expect(screen.getByText(/Jan 16, 2030.*2:00.*GMT\+5:30.*3:00.*GMT\+5:30/)).toBeVisible();
});

it("offers a booking to link to a request with the space's time", async () => {
  memberRequest.mockImplementation(async (path: string) => path.includes("my-bookings") ? { count: 1, results: [booking], next: null } : { registrations: [], results: [], next: null });
  show(<ContextualRequest scope="person:1:lab" slug="lab" makerspaceId={7} eventsEnabled={false} bookingsEnabled fields={{ items: [{ product_id: 2, quantity: 1 }], requested_for: "Build" }}
    pendingOwner={new PendingIntake()} admitted={() => true} onChoice={vi.fn()} onLock={vi.fn()} onDenied={vi.fn()} />);
  expect(await screen.findByRole("option", { name: /Hall - Jan 16, 2030.*2:00.*GMT\+5:30/ })).toBeInTheDocument();
});
