import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api/errors";
import type { Booking } from "./bookingsApi";
import { bookingRefusalText } from "../bookings/bookingRefusals";

/** UI-EDIT-A (decision 1121): why a booking's note, answers and time are read-only in its current state. */
export function bookingEditBlockedReason(booking: Pick<Booking, "status" | "arrived_at">): string {
  if (booking.arrived_at && ["pending", "confirmed"].includes(booking.status)) return t`The booker has checked in. Reverse the arrival before changing this booking.`;
  switch (booking.status) {
    case "cancelled": return t`This booking is cancelled, so it can't be edited.`;
    case "rejected": return t`This booking was rejected, so it can't be edited.`;
    case "completed": return t`This booking has finished, so it can't be edited.`;
    case "no_show": return t`This booking is marked as a no-show, so it can't be edited.`;
    default: return "";
  }
}

/**
 * A refused reservation edit. `general` is what `placeFieldErrors` left over for a 400. A 409 `invalid_transition`
 * from the booking workflow shares one code across several rules (cutoff passed, arrival recorded, space inactive), so
 * its server sentence is kept after ours; the list has already been refreshed by `useEditBooking`.
 */
export function bookingEditRefusalText(error: unknown, general = ""): string {
  if (error instanceof StructuredApiError && error.status === 409) {
    const refusal = bookingRefusalText(error);
    if (refusal) return refusal;
    if (error.code === "booking_conflict") return t`That time overlaps another booking. Choose a different time.`;
    if (error.code === "invalid_transition") return `${t`This booking can't be changed that way now; it has been refreshed.`} ${error.detail ?? ""}`.trim();
  }
  if (error instanceof StructuredApiError && error.status === 400) return general;
  return general || (error instanceof Error ? error.message : "");
}
