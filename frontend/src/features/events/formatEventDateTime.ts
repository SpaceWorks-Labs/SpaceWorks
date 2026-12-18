import { formatDateTime } from "../../lib/format";

/** Event schedules display the venue's wall-clock time. */
export function formatEventDateTime(value: string, timeZone?: string) {
  return formatDateTime(value, timeZone ? { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    timeZone, timeZoneName: "short" } : undefined);
}
