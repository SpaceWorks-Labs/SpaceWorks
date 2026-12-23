import { t } from "@lingui/core/macro";

/**
 * line-web-04 P6-F12: a reason the app itself writes is stored as one fixed value, never in the
 * locale of whoever pressed the button, so one cause reads the same in the booking, its audit trail
 * and the requester's email. Screens translate it when they show it.
 */
export const EVENT_CANCELLED_REASON = "The event was cancelled.";

export function bookingReasonText(reason: string) {
  return reason === EVENT_CANCELLED_REASON ? t`The event was cancelled.` : reason;
}
