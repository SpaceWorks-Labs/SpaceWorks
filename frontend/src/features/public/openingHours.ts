import { ph, t } from "@lingui/core/macro";
import { formatDate, formatLocale } from "../../lib/format";
import type { Interval, OpeningHours } from "../staff/makerspaceProfileForm";

const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;
type Weekday = (typeof WEEKDAYS)[number];

export type HoursSummary = {
  /** One line for today, in the makerspace's own time zone ("Open today 09:00–17:00", "Closed today"). */
  today: string;
  /** Today's row shows today's real hours, with `special` when they differ from the usual ones. */
  week: { day: string; hours: string; isToday: boolean; special?: boolean }[];
  /** Dated changes in the coming two weeks, today excluded: holidays and special hours. */
  upcoming: { day: string; hours: string }[];
};
const UPCOMING_DAYS = 14;

function ranges(intervals: Interval[] | undefined) {
  return intervals?.length ? intervals.map((slot) => `${slot.start}–${slot.end}`).join(", ") : t`Closed`;
}

function zoned(now: Date, timeZone: string | undefined) {
  try {
    const weekday = new Intl.DateTimeFormat("en-US", { weekday: "short", timeZone }).format(now).toLowerCase().slice(0, 3);
    const parts = new Intl.DateTimeFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit", timeZone }).formatToParts(now);
    const date = ["year", "month", "day"].map(type => parts.find(part => part.type === type)?.value).join("-");
    return { weekday: weekday as Weekday, date };
  } catch (error) {
    // An unknown zone string must not take the page down; fall back to the visitor's clock.
    if (timeZone === undefined) throw error;
    return zoned(now, undefined);
  }
}

/** Null when the space has published no weekly hours, so the header can omit the row entirely. */
export function summariseHours(hours: OpeningHours | undefined, timeZone?: string, now = new Date()): HoursSummary | null {
  const weekly = (hours && "weekly" in hours ? hours.weekly : {}) as Partial<Record<Weekday, Interval[]>>;
  if (!Object.keys(weekly).length) return null;
  const exceptions = (hours && "exceptions" in hours ? hours.exceptions : {}) ?? {};
  const { weekday, date } = zoned(now, timeZone);
  const todays = exceptions[date] ?? weekly[weekday];
  const last = new Date(Date.parse(`${date}T00:00:00Z`) + UPCOMING_DAYS * 86_400_000).toISOString().slice(0, 10);
  const weekdayNames = new Intl.DateTimeFormat(formatLocale(), { weekday: "long", timeZone: "UTC" });
  return {
    today: todays?.length ? t`Open today ${ph({ ranges: ranges(todays) })}` : t`Closed today`,
    week: WEEKDAYS.map((key, index) => ({
      // January 5, 2026 was a Monday. The fixed week only supplies weekday names.
      day: weekdayNames.format(Date.UTC(2026, 0, 5 + index)),
      hours: ranges(key === weekday ? todays : weekly[key]),
      isToday: key === weekday,
      special: key === weekday && date in exceptions,
    })),
    upcoming: Object.keys(exceptions).filter(day => day > date && day <= last).sort()
      .map(day => ({ day: formatDate(`${day}T00:00:00Z`, { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }), hours: ranges(exceptions[day]) })),
  };
}
