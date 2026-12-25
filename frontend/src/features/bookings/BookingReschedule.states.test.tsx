import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import { StructuredApiError } from "../../lib/api/errors";
import { hasUnsavedWork } from "../../lib/unsavedWork";
import { BookingReschedule } from "./BookingReschedule";
import type { MemberBooking } from "./MyBookings";

const { memberRequest } = vi.hoisted(() => ({ memberRequest: vi.fn() }));
vi.mock("../../lib/api", async original => ({ ...await original<typeof import("../../lib/api")>(), memberRequest }));

const booking = { public_token: "own-token", space_name: "Room", timezone: "Asia/Kolkata" } as MemberBooking;
function show(onClose = vi.fn()) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  const invalidate = vi.spyOn(client, "invalidateQueries");
  render(<QueryClientProvider client={client}><BookingReschedule booking={booking} slug="forge" onClose={onClose} /></QueryClientProvider>);
  return { invalidate, onClose };
}
function pick() {
  fireEvent.change(screen.getByLabelText("New start (Asia/Kolkata)"), { target: { value: "2030-01-01T10:00" } });
  fireEvent.change(screen.getByLabelText("New end (Asia/Kolkata)"), { target: { value: "2030-01-01T11:00" } });
  fireEvent.click(screen.getByRole("button", { name: "Save new time" }));
}
beforeEach(() => { memberRequest.mockReset(); });

it("reads the new time on the space's clock and sends it as UTC", async () => {
  memberRequest.mockResolvedValue(booking);
  const { onClose } = show();
  pick();
  await waitFor(() => expect(onClose).toHaveBeenCalledOnce());
  expect(JSON.parse(memberRequest.mock.calls[0][1].body)).toEqual({ starts_at: "2030-01-01T04:30:00.000Z", ends_at: "2030-01-01T05:30:00.000Z" });
});

it("explains a refused move past the cancellation cutoff in the server's words and keeps the editor open", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The booking reschedule cutoff has passed.", code: "reschedule_cutoff_passed" }));
  const { onClose, invalidate } = show();
  pick();
  expect(await screen.findByRole("alert")).toHaveTextContent("It is too late to move this booking: the reschedule cutoff has passed.");
  expect(onClose).not.toHaveBeenCalled();
  expect(invalidate).not.toHaveBeenCalled();
});

it("turns an eligibility refusal into what to do next", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(403, { detail: "no", code: "membership_lapsed" }));
  show();
  pick();
  expect(await screen.findByRole("alert")).toHaveTextContent("Your membership term has ended. Renew your membership from your member area");
});

it("disables both buttons while the move is in flight", async () => {
  memberRequest.mockReturnValue(new Promise(() => {}));
  show();
  pick();
  await waitFor(() => expect(screen.getByRole("button", { name: "Save new time" })).toBeDisabled());
  expect(screen.getByRole("button", { name: "Keep current time" })).toBeDisabled();
});

it("keeps the current time without sending anything", () => {
  const { onClose } = show();
  fireEvent.click(screen.getByRole("button", { name: "Keep current time" }));
  expect(onClose).toHaveBeenCalledOnce();
  expect(memberRequest).not.toHaveBeenCalled();
});

it("says a typed reschedule_cutoff_passed refusal in plain words and keeps the editor open", async () => {
  memberRequest.mockRejectedValue(new StructuredApiError(409, { detail: "The booking reschedule cutoff has passed.", code: "reschedule_cutoff_passed" }));
  const { onClose } = show();
  pick();
  expect(await screen.findByRole("alert")).toHaveTextContent("It is too late to move this booking: the reschedule cutoff has passed.");
  expect(onClose).not.toHaveBeenCalled();
});

it("still counts as unsaved while a new price waits to be confirmed (leave-guard-r2 F9)", async () => {
  memberRequest.mockRejectedValueOnce(new StructuredApiError(409, { detail: "The price changed.", code: "price_changed", confirmation: { charges: "off", quote: null, price_confirmation: "a".repeat(64) } }));
  const view = show();
  pick();
  await screen.findByRole("button", { name: "Confirm price and save new time" });
  expect(hasUnsavedWork()).toBe(true);
  expect(view.onClose).not.toHaveBeenCalled();
});
