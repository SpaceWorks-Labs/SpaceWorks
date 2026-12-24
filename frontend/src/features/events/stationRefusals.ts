import { ph, plural, t } from "@lingui/core/macro";
import { StructuredApiError } from "../../lib/api/errors";
import { UnsentCheckInsError } from "../staff/eventCheckInOfflineStore";

/** The door station shows its own sentences only, never the server's text (journeys-leads-2 F6 and L2). */
export type StationStep = "unlock" | "download" | "send" | "save";

export const isSignedOut = (failure: unknown) => failure instanceof StructuredApiError && [401, 403, 404].includes(failure.status);

export function stationRefusal(failure: unknown, step: StationStep): string {
  if (failure instanceof UnsentCheckInsError) return failure.message;
  if (step === "save") return t`This device could not save the check-in. Try again, or write the name down and tell an organiser.`;
  if (failure instanceof TypeError) return t`Can't reach the server. Check the connection and try again.`;
  const status = failure instanceof StructuredApiError ? failure.status : 0;
  if (status === 429) return t`Too many attempts. Wait a minute and try again.`;
  if (status === 423) return t`This space is being moved, so check-in is paused. Try again later or ask an organiser.`;
  if (status >= 500) return t`The station is temporarily unavailable. Try again in a moment.`;
  if (step === "unlock") {
    if (status === 400) return t`Enter the 8-digit station PIN.`;
    // The server hides on purpose whether PIN, link or time was wrong.
    if (isSignedOut(failure)) return t`That PIN did not unlock this station. Check it with an organiser. A station also opens only around its event's check-in times.`;
    return t`Couldn’t unlock the station. Try again.`;
  }
  if (step === "download") {
    if (isSignedOut(failure) || status === 409) return t`The attendee list can be downloaded only around the event's check-in times. Ask an organiser to check them.`;
    if (status === 413) return t`The attendee list is too long for this station. Ask an organiser to check guests in from the event page.`;
    return t`Couldn't download the attendee list. Try again.`;
  }
  if (isSignedOut(failure)) return t`The station was unlocked again after these check-ins, so the server does not take them. Check those guests in again, then remove the records here.`;
  if (status === 410) return t`The time to send these check-ins is over. Tell an organiser, then remove the records here.`;
  if (status === 409) return t`The event's check-in times were changed, so the server does not take these check-ins. Check those guests in again, then remove the records here.`;
  return t`The server did not take these check-ins. They are still on this device. Try again.`;
}

/** Why the PIN is asked for again. Sent check-ins are safe; unsent ones stay here, but only their own sign-in could send them. */
export function signedOutText(unsent: number) {
  if (!unsent) return t`This station was signed out. Enter the PIN to unlock it again. Every check-in that was sent is kept.`;
  return plural(ph({ unsentCheckIns: unsent }), {
    one: "This station was signed out. Enter the PIN to unlock it again. # check-in on this device was not sent and can no longer be sent. It stays here until you remove it; check that guest in again.",
    other: "This station was signed out. Enter the PIN to unlock it again. # check-ins on this device were not sent and can no longer be sent. They stay here until you remove them; check those guests in again.",
  });
}
