import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { BookingReservationEditor } from "./BookingReservationEditor";
import type { BookableSpace, Booking } from "./bookingsApi";

// UI-EDIT-A 1.0.0 (decision 1121): the staff reservation editor in every booking state.
const { request } = vi.hoisted(() => ({ request: vi.fn() }));
vi.mock("../../lib/api", async () => ({ ...await vi.importActual<typeof import("../../lib/api")>("../../lib/api"), staffRequest: request }));

const space = {
  id: 8, makerspace_id: 3, public_token: "resource", name: "Workshop", kind: "bench", description: "", capacity: 1, location: "", image_url: "",
  is_public: false, show_public_availability: false, show_public_booker_names: false, approval_mode: "instant", payment_amount: "0.00",
  custom_form: [], requester_notifications_enabled: null, effective_requester_notifications_enabled: false, is_active: true, created_by_id: null,
  created_at: "2026-10-15T10:00:00Z", updated_at: "2026-10-15T10:00:00Z", cancellation_cutoff_hours: 2,
} as BookableSpace;
const booking: Booking = { id: 4, public_token: "reservation", space_id: 8, name: "Maker", email: "m@example.test", phone: "",
  starts_at: "2099-10-16T10:00:00Z", ends_at: "2099-10-16T11:00:00Z", status: "confirmed", note: "Note", payment: null, created_at: "2026-10-15T10:00:00Z", custom_answers: null };
let client: QueryClient;
const mount = (row: Booking) => render(<QueryClientProvider client={client}><BookingReservationEditor space={space} booking={row} /></QueryClientProvider>);
async function moveTo() {
  fireEvent.click(screen.getByRole("button", { name: "Edit booking time" }));
  fireEvent.change(screen.getByLabelText("New start (your local time)"), { target: { value: "2099-10-17T10:00" } });
  fireEvent.change(screen.getByLabelText("New end (your local time)"), { target: { value: "2099-10-17T11:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save booking time" }));
}
beforeEach(() => { request.mockReset(); client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } }); });

describe("reservation editor by booking state", () => {
  it.each([
    ["cancelled", /cancelled, so it can't be edited/], ["rejected", /was rejected/], ["completed", /has finished/], ["no_show", /no-show/],
  ] as const)("a %s booking is read-only and says why", (status, reason) => {
    mount({ ...booking, status });
    expect(screen.getByText(reason)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit note and answers" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit booking time" })).not.toBeInTheDocument();
  });

  it("a checked-in booking points to reversing the arrival", () => {
    mount({ ...booking, arrived_at: "2099-10-16T10:01:00Z" } as Booking);
    expect(screen.getByText(/Reverse the arrival before changing this booking/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit note and answers" })).not.toBeInTheDocument();
  });

  it("a confirmed booking inside the cutoff keeps its note editable but not its time, and says why", () => {
    mount({ ...booking, starts_at: new Date(Date.now() + 3600_000).toISOString(), ends_at: new Date(Date.now() + 7200_000).toISOString() });
    expect(screen.getByRole("button", { name: "Edit note and answers" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Edit booking time" })).not.toBeInTheDocument();
    expect(screen.getByText(/time can no longer be moved: it is within 2 hours/)).toBeInTheDocument();
  });

  it("a pending or confirmed future booking offers both edits", () => {
    mount({ ...booking, status: "pending" });
    expect(screen.getByRole("button", { name: "Edit note and answers" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Edit booking time" })).toBeInTheDocument();
  });
});

describe("refused time moves", () => {
  it("explains an overlapping slot, keeps the typed times and refreshes the bookings", async () => {
    request.mockRejectedValue(new StructuredApiError(409, { code: "booking_conflict", detail: "This space is already booked for that time." }));
    const invalidate = vi.spyOn(client, "invalidateQueries");
    mount(booking); await moveTo();
    expect(await screen.findByText("That time overlaps another booking. Choose a different time.")).toBeInTheDocument();
    expect(screen.getByLabelText("New start (your local time)")).toHaveValue("2099-10-17T10:00");
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["booking-space", 8, "bookings"] }));
  });

  it("names the rule a stale move hit and refreshes the booking", async () => {
    request.mockRejectedValue(new StructuredApiError(409, { code: "invalid_transition", detail: "The booking reschedule cutoff has passed." }));
    const invalidate = vi.spyOn(client, "invalidateQueries");
    mount(booking); await moveTo();
    expect(await screen.findByText(/can't be changed that way now; it has been refreshed\. The booking reschedule cutoff has passed\./)).toBeInTheDocument();
    await waitFor(() => expect(invalidate).toHaveBeenCalled());
  });

  it("places a 400 on the time field it belongs to", async () => {
    request.mockRejectedValue(new StructuredApiError(400, { ends_at: ["End must be after the start."] }));
    mount(booking); await moveTo();
    expect(await screen.findByText("End must be after the start.")).toBeInTheDocument();
    expect(screen.getByLabelText(/^New end/)).toHaveAttribute("aria-invalid", "true");
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});
