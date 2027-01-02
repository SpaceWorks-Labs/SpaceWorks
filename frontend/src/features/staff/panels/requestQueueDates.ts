// Date helpers for the request queue (split out of RequestQueues.tsx for the 300-line ceiling).
import { isoToWallTime, knownZone } from "../../../lib/format";

export function defaultDueDate(days: number) {
  const date = new Date();
  date.setDate(date.getDate() + days);
  return date;
}
/** A due time as a `datetime-local` value on the space's clock (decision 2306); without a zone, the browser's. */
export function localDateTimeValue(value: string, timeZone?: string) {
  return isoToWallTime(value, knownZone(timeZone));
}
