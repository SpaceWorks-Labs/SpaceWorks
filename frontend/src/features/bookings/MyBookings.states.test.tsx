import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { MyBookings, type MemberBooking } from "./MyBookings";

const { memberRequest, getAccessToken } = vi.hoisted(() => ({ memberRequest: vi.fn(), getAccessToken: vi.fn((): string | null => null) }));
vi.mock("../../lib/api", async importOriginal => ({ ...(await importOriginal<object>()), memberRequest, getAccessToken }));

const booking: MemberBooking = { public_token: "my-token", space_name: "Laser room", timezone: "UTC", starts_at: "2030-01-15T10:00:00Z",
  ends_at: "2030-01-15T11:00:00Z", status: "confirmed", cancellation_cutoff_at: "2030-01-14T10:00:00Z", can_cancel: true };

function show(row: MemberBooking, post: (path: string) => Promise<unknown> = async () => ({ ...row, status: "cancelled" })) {
  memberRequest.mockImplementation((path: string, options?: { method?: string }) => options?.method === "POST" ? post(path)
    : Promise.resolve(path.includes("calendar/") ? { enabled: false } : { count: 1, next: null, previous: null, results: [row] }));
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><MyBookings slug="lab" /></QueryClientProvider>);
  return invalidate;
}
const startCancel = async () => {
  await screen.findByText("Laser room");
  fireEvent.click(screen.getByRole("button", { name: "Booking actions" }));
  fireEvent.click(screen.getByRole("menuitem", { name: "Cancel booking" }));
};
const posted = () => memberRequest.mock.calls.filter(call => call[1]?.method === "POST");
beforeEach(() => { memberRequest.mockReset(); getAccessToken.mockReturnValue(null); });

it("warns that cancelling a booking holding an event's room removes it, and sends the confirmation flag", async () => {
  show({ ...booking, hosts_event: { kind: "event", title: "Laser night" } });
  await startCancel();
  expect(screen.getByRole("alert")).toHaveTextContent("This room is held for the event “Laser night”.");
  fireEvent.click(screen.getByRole("button", { name: "Cancel the event's room" }));
  await waitFor(() => expect(posted()).toHaveLength(1));
  expect(posted()[0]).toEqual(["/public/lab/my-bookings/my-token/cancel/", { method: "POST", body: JSON.stringify({ confirm_event_room: true }) }]);
});

it("shows the event warning when the server refuses with booking_hosts_event on a row that did not carry the label", async () => {
  const invalidate = show(booking, async () => { throw new StructuredApiError(409, { code: "booking_hosts_event", event: { kind: "reserved" } }); });
  await startCancel();
  fireEvent.click(screen.getByRole("button", { name: "Confirm cancellation" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("This room is held for an event.");
  expect(screen.getByRole("button", { name: "Cancel the event's room" })).toBeEnabled();
  expect(invalidate).not.toHaveBeenCalled();
});

it("a cancelled booking shows the staff reason and offers no cancel or reschedule", async () => {
  show({ ...booking, status: "cancelled", can_cancel: false, decision_reason: "Space closed for repairs" });
  expect(await screen.findByText("Reason from staff: Space closed for repairs")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Reschedule booking" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Booking actions" })).toBeNull();
});

it("a pending request can still be cancelled and is not labelled confirmed", async () => {
  show({ ...booking, status: "pending" });
  await startCancel();
  expect(screen.getByRole("button", { name: "Confirm cancellation" })).toBeEnabled();
});

it("a booking that can check out offers it, records the leave remark and refreshes the member area", async () => {
  const invalidate = show({ ...booking, can_cancel: false, can_checkout: true }, async () => ({ ...booking, departed_at: "2030-01-15T10:50:00Z" }));
  fireEvent.click(await screen.findByRole("button", { name: "Check out" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Check out" })[1]);
  await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["member", "lab"] }));
  expect(posted()[0]).toEqual(["/public/lab/my-bookings/my-token/checkout/", { method: "POST", body: JSON.stringify({ outcome: "all_good", remark: "" }) }]);
});

it("a refused check-out keeps the form open with the refusal inside", async () => {
  show({ ...booking, can_cancel: false, can_checkout: true }, async () => { throw new Error("Already checked out"); });
  fireEvent.click(await screen.findByRole("button", { name: "Check out" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Check out" })[1]);
  expect(await screen.findByText("Already checked out")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Not now" })).toBeInTheDocument();
});

it("a past booking that was checked out shows the recorded outcome and no check-out", async () => {
  show({ ...booking, can_cancel: false, departure_outcome: "damaged", departed_at: "2030-01-15T10:50:00Z" });
  expect(await screen.findByText("Checked out: Something was damaged")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Check out" })).toBeNull();
});

it("says a typed departure_window_closed refusal in plain words inside the check-out form", async () => {
  show({ ...booking, can_cancel: false, can_checkout: true }, async () => { throw new StructuredApiError(409, { code: "departure_window_closed", detail: "raw" }); });
  fireEvent.click(await screen.findByRole("button", { name: "Check out" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Check out" })[1]);
  expect(await screen.findByText("Check-out opens 30 minutes before the start of a confirmed booking.")).toBeInTheDocument();
});

it("says a typed cancel_cutoff_passed refusal in plain words and keeps the booking", async () => {
  show({ ...booking, can_cancel: true }, async () => { throw new StructuredApiError(409, { code: "cancel_cutoff_passed", detail: "raw" }); });
  await startCancel();
  fireEvent.click(screen.getByRole("button", { name: "Confirm cancellation" }));
  expect(await screen.findByText("It is too late to cancel this booking: the cancellation cutoff has passed.")).toBeInTheDocument();
});
