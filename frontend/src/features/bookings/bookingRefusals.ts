import { t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api/errors";

/**
 * FLOW-MACH B4 (decisions 1121, 1136): every typed 409 the booking workflow raises, in plain words. The backend sentences
 * are gettext'd but share one status, so the screens say what to do next. Staff and member pages share this one table;
 * a refusal with no code is still the generic `invalid_transition` and keeps its own handling.
 */
export function bookingRefusalText(error: unknown): string | undefined {
  if (!(error instanceof StructuredApiError)) return undefined;
  if (error.status === 403 && error.code === "machine_access_expired") return t`The booker's machine access has ended. A space manager can renew it in Machines, under Machine access.`;
  if (error.status === 403 && error.code === "no_machine_access") return t`The booker needs machine access before this booking can be approved.`;
  if (error.status !== 409) return undefined;
  switch (error.code) {
    case "booking_status_conflict": return t`This booking was just changed by someone else. It has been refreshed; check its current status.`;
    case "booking_ended": return t`This booking has already ended, so it can't be approved.`;
    case "booking_not_ended": return t`This booking hasn't ended yet, so it can't be marked completed or as a no-show.`;
    case "booking_terminal": return t`This booking is already finished, cancelled or rejected, so it can't be reopened.`;
    case "booking_space_mismatch": return t`This booking no longer belongs to this space. Reload the page and try again.`;
    case "booking_not_editable": return t`Only a pending or confirmed booking can be edited.`;
    case "booking_owner_inactive": return t`The person who made this booking no longer has an active account, so it can't be moved or restored.`;
    case "booking_already_replaced": return t`This booking has already been replaced by a new one.`;
    case "replacement_status_ineligible": return t`Only a rejected or cancelled booking can be replaced.`;
    case "space_inactive": return t`This space is switched off, so it can't take bookings or be changed.`;
    case "space_already_inactive": return t`This space is already switched off. The page has been refreshed.`;
    case "machine_under_repair": return t`This machine is out of service for repair at that time. Choose another space or check with the front desk.`;
    case "machine_tagged_out": return t`This machine is tagged out for safety. It must be cleared before the booking can be approved.`;
    case "booking_quota_reached":
    case "quota_reached": return t`This makerspace has reached its booking allowance. Contact the space for help.`;
    case "machine_retired": return t`The machine behind this space is retired, so it can't be booked.`;
    case "arrival_recorded": return t`The booker has already checked in. Reverse the arrival first.`;
    case "arrival_window_closed": return t`Arrival can be recorded from 30 minutes before the start until the booking ends.`;
    case "arrival_not_reversible": return t`Only an active arrival on a confirmed or completed booking can be reversed.`;
    case "arrival_required_for_pass": return t`Record the booker's arrival before printing a staff pass.`;
    case "pass_status_ineligible": return t`Only a confirmed or completed booking has a printable pass.`;
    case "reschedule_cutoff_passed": return t`It is too late to move this booking: the reschedule cutoff has passed.`;
    case "reschedule_before_cutoff": return t`Choose a new time that starts after the reschedule cutoff.`;
    case "reschedule_owner_only": return t`Only the person who made this booking can move it.`;
    case "member_revoked": return t`This membership has been revoked, so bookings can't be changed. Contact the space.`;
    case "cancel_owner_only": return t`Only the person who made this booking can cancel it.`;
    case "cancel_cutoff_passed": return t`It is too late to cancel this booking: the cancellation cutoff has passed.`;
    case "departure_owner_only": return t`Only the person who made this booking can check out.`;
    case "departure_recorded": return t`A check-out is already recorded for this booking.`;
    case "departure_window_closed": return t`Check-out opens 30 minutes before the start of a confirmed booking.`;
    default: return undefined;
  }
}

/** The mapped sentence, else the error's own message, as an Error for `ErrorBlock`-style props. */
export function bookingRefusalError(error: unknown): Error | undefined {
  if (!error) return undefined;
  const mapped = bookingRefusalText(error);
  if (mapped) return new Error(mapped);
  return error instanceof Error ? error : new Error(String(error));
}
