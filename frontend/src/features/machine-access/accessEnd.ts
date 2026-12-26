import { wallTimeToIso } from "../../lib/format";

/** UX-B 1.0.0: an "Access ends" date picked in a date input means through the end of that day on the local
 *  clock. `new Date("2026-12-01")` is UTC midnight, which ends access a day early anywhere west of UTC. */
export function accessEndIso(date: string, timeZone?: string): string {
  // `null` is "no end" to the server, so text that is no date is sent as typed and refused (space-clock-r6 F1).
  return wallTimeToIso(`${date}T23:59`, timeZone) ?? date;
}
