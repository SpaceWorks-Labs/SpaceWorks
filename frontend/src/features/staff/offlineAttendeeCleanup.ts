import { t } from "@lingui/core/macro";
import { toast, toastStore } from "../../components/ui/toastStore";
import { offlineSessionPrefix, type SessionContext } from "../../lib/api/sessionContext";
import { wipeOfflineScopes } from "./eventCheckInOfflineStore";

export const namesStillHere = () =>
  t`Attendee names from offline check-in are still on this device because they could not be removed. Sign in and sign out again before someone else uses it.`;

let told: number | undefined;

/**
 * A session ended: take the attendee names of its offline rosters off this device. A failure never blocks the
 * sign-out, but it is said on screen, once, because the next person at this device could read them (screens-01b-r3 F2).
 */
export async function clearOfflineAttendees(context: SessionContext) {
  try { await wipeOfflineScopes(offlineSessionPrefix(context)); }
  catch {
    if (toastStore.snapshot().some(row => row.id === told)) return;
    told = toast(namesStillHere(), { tone: "error" });
  }
}
