import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { BookingDrawer } from "./BookingDrawer";

// UI-EDIT-A 1.0.0 (decision 1121): a refused booking decision in the space drawer stays in its dialog, with the typed
// reason kept, instead of closing the dialog and showing the refusal behind it.
const { action, update } = vi.hoisted(() => ({ action: { error: null as Error | null, isPending: false, mutate: vi.fn(), reset: vi.fn() },
  update: { error: null as Error | null, isPending: false, mutate: () => undefined } }));
vi.mock("./bookingsApi", () => ({
  useBookableSpace: () => ({ data: { id: 4, name: "Bench", location: "Lab", is_active: true, can_manage_grants: true,
    effective_requester_notifications_enabled: false }, isLoading: false, error: null, refetch: vi.fn() }),
  useSpaceBookings: () => ({ isLoading: false, error: null, refetch: vi.fn(), data: { count: 1, next: null, previous: null, results: [{ id: 9, name: "Ada",
    starts_at: "2099-11-01T10:00:00Z", ends_at: "2099-11-01T11:00:00Z", status: "confirmed", email: "ada@example.test", phone: "1", custom_answers: null, payment: null }] } }),
  useUpdateBookableSpace: () => update,
  useDeactivateBookableSpace: () => ({ error: null, isPending: false, mutate: vi.fn() }),
  useReactivateBookableSpace: () => ({ error: null, isPending: false, mutate: vi.fn() }),
  useBookingAction: () => action,
}));
vi.mock("./PaymentReconcileActions", () => ({ PaymentReconcileActions: () => null }));
vi.mock("./BookableSpaceForm", () => ({ BookableSpaceForm: () => null, valuesForSpace: () => ({}) }));
vi.mock("./StaffBookingForm", () => ({ StaffBookingForm: () => null }));
vi.mock("./BookingUnavailableBlocks", () => ({ BookingUnavailableBlocks: () => null }));
beforeEach(() => { update.error = null; action.error = null; action.mutate.mockReset(); action.reset.mockReset(); });

function mount() {
  return render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })}><MemoryRouter initialEntries={["/admin/bookings?space=4&booking=9"]}><BookingDrawer makerspaceId={7} spaceId={4} onClose={vi.fn()} /></MemoryRouter></QueryClientProvider>);
}

it("keeps the cancel dialog and its reason when the cancel is refused, with the refusal inside", () => {
  const view = mount();
  fireEvent.click(screen.getByRole("button", { name: "Actions for Ada" }));
  fireEvent.click(screen.getByRole("menuitem", { name: /^Cancel/ }));
  const dialog = screen.getByRole("dialog", { name: "Cancel booking" });
  fireEvent.change(within(dialog).getByLabelText(/Reason \(optional\)/), { target: { value: "Room flooded" } });
  fireEvent.click(within(dialog).getByRole("button", { name: "Cancel booking" }));
  expect(action.mutate).toHaveBeenCalledWith({ bookingId: 9, action: "cancel", reason: "Room flooded" }, expect.objectContaining({ onSuccess: expect.any(Function) }));
  expect(action.mutate.mock.calls[0][1]).not.toHaveProperty("onError");
  action.error = new Error("Cancelled bookings cannot change.");
  view.rerender(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } })}><MemoryRouter initialEntries={["/admin/bookings?space=4&booking=9"]}><BookingDrawer makerspaceId={7} spaceId={4} onClose={vi.fn()} /></MemoryRouter></QueryClientProvider>);
  const open = screen.getByRole("dialog", { name: "Cancel booking" });
  expect(within(open).getByText("Cancelled bookings cannot change.")).toBeInTheDocument();
  expect(screen.getAllByText("Cancelled bookings cannot change.")).toHaveLength(1);
  expect(within(open).getByLabelText(/Reason \(optional\)/)).toHaveValue("Room flooded");
  fireEvent.click(within(open).getByRole("button", { name: "Keep booking" }));
  expect(action.reset).toHaveBeenCalled();
});

// FLOW-MACH decision 1124: re-pointing a space's machine with upcoming bookings answers 409 space_has_live_bookings.
it("explains a space edit refused for its upcoming bookings in plain words", () => {
  update.error = new StructuredApiError(409, { code: "space_has_live_bookings", detail: "raw", count: 2, booking_ids: [1, 2] });
  mount();
  expect(screen.getByText("2 upcoming bookings still use this space. Cancel or move them first, then try again.")).toBeInTheDocument();
  expect(screen.queryByText("raw")).not.toBeInTheDocument();
});
