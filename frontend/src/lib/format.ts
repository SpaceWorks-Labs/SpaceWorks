// Central date, time, number, percent and currency formatting (phase 8 i18n).
//
// Every formatter reads the active app locale; none passes `undefined` to Intl. The
// formatting locale keeps the browser's regional variant when it is the same language
// (an en-GB browser in the English app still sees day-first dates), so routing formatting
// through here changes nothing for today's English-only deployments.
// Machine-readable values (CSV, API timestamps, ISO strings) never go through this module.
import { activeLocale } from "./i18n";

export function formatLocale(): string {
  const active = activeLocale();
  const preferred = typeof navigator === "undefined" ? [] : navigator.languages ?? [navigator.language];
  return preferred.find((tag) => tag && tag.toLowerCase().split("-")[0] === active.split("-")[0]) ?? active;
}

type DateInput = Date | string | number;
const asDate = (value: DateInput) => (value instanceof Date ? value : new Date(value));
const CALENDAR_DATE = /^\d{4}-\d{2}-\d{2}$/;
// One guard for every formatter (line-web-04a-r3 F3): a zone this browser does not know (the server's zone data can be
// newer) makes Intl throw RangeError and would take down a whole list. It falls back to the reader's zone instead.
const safeZone = (options: Intl.DateTimeFormatOptions): Intl.DateTimeFormatOptions =>
  options.timeZone && !knownZone(options.timeZone) ? { ...options, timeZone: undefined, timeZoneName: undefined } : options;

export function formatDate(value: DateInput, options: Intl.DateTimeFormatOptions = { dateStyle: "medium" }): string {
  // Date-only strings carry a calendar day. Parse and format them in the same zone.
  const calendarDate = typeof value === "string" && CALENDAR_DATE.test(value);
  return asDate(value).toLocaleDateString(formatLocale(), calendarDate ? { ...options, timeZone: "UTC" } : safeZone(options));
}

export function formatTime(value: DateInput, options: Intl.DateTimeFormatOptions = { timeStyle: "short" }): string {
  return asDate(value).toLocaleTimeString(formatLocale(), safeZone(options));
}

export function formatDateTime(
  value: DateInput,
  options: Intl.DateTimeFormatOptions = { dateStyle: "medium", timeStyle: "short" },
): string {
  return asDate(value).toLocaleString(formatLocale(), safeZone(options));
}

export function formatNumber(value: number, options?: Intl.NumberFormatOptions): string {
  return new Intl.NumberFormat(formatLocale(), options).format(value);
}

/** "a, b and c" in the reader's language (Intl.ListFormat), never an English `join(", ")`. */
export function formatList(items: readonly string[], type: Intl.ListFormatType = "conjunction"): string {
  return new Intl.ListFormat(formatLocale(), { type, style: "long" }).format(items);
}

export function formatPercent(value: number, options?: Intl.NumberFormatOptions): string {
  return new Intl.NumberFormat(formatLocale(), { style: "percent", ...options }).format(value);
}

/** Use this name at call sites that render a calendar day. */
export const formatCalendarDate = formatDate;

/** A known IANA zone, or undefined (the viewer's zone) when the row has none or the name is invalid. */
export function knownZone(timeZone?: string | null): string | undefined {
  if (!timeZone) return undefined;
  try { new Intl.DateTimeFormat("en", { timeZone }); return timeZone; } catch { return undefined; }
}

/** True when `timeZone` is set and is not the reader's own, so a time shown in it must name the zone (decision 2236). */
export function otherZone(timeZone?: string): boolean {
  return Boolean(timeZone) && timeZone !== new Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/** A moment on the clock of `timeZone` (a space's or an event's), naming the zone when it is not the reader's
 *  (decision 2236). Components, not dateStyle/timeStyle: those cannot be combined with timeZoneName. A zone this
 *  browser does not know falls back to the reader's clock and names it, so nobody takes it for the space's
 *  (space-clock-r2 F8). */
export function formatZonedDateTime(value: DateInput, timeZone?: string | null): string {
  const zone = knownZone(timeZone);
  return formatDateTime(value, { year: "numeric", month: "short", day: "numeric", hour: "numeric", minute: "2-digit",
    timeZone: zone, timeZoneName: otherZone(zone) || (timeZone && !zone) ? "short" : undefined });
}

/** Today as YYYY-MM-DD on the clock of `timeZone` (the space's zone), not the browser's or UTC. */
export function localDateIn(timeZone?: string, now: Date = new Date()): string {
  try {
    return new Intl.DateTimeFormat("en-CA", { timeZone, year: "numeric", month: "2-digit", day: "2-digit" }).format(now);
  } catch {
    return now.toISOString().slice(0, 10);
  }
}

/** The reverse of `wallTimeToIso`: an instant as a `datetime-local` value on the clock of `timeZone`. */
export function isoToWallTime(iso: string | null | undefined, timeZone?: string): string {
  const at = iso ? new Date(iso) : null;
  if (!at || Number.isNaN(at.getTime())) return "";
  const parts = (zone?: string) => new Intl.DateTimeFormat("en-US", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(at);
  let found: Intl.DateTimeFormatPart[];
  try { found = parts(timeZone); } catch { found = parts(); }
  const get = (type: string) => found.find((part) => part.type === type)?.value ?? "";
  return `${get("year").padStart(4, "0")}-${get("month")}-${get("day")}T${get("hour")}:${get("minute")}`;
}

/**
 * A `datetime-local` value ("2026-12-01T09:30") read as wall-clock time in `timeZone` (the space's
 * zone), as a UTC ISO string. Without a zone, or with an unknown one, the browser's zone is used.
 * Decision 627: a member booking from another zone picks the space's 09:30, not their own.
 * The clock-change night follows the server (`makerspaces/local_time.py` `_wall_bound`, decision 2339): a time that
 * comes twice means the first, and a time that does not exist moves forward by the length of the gap, so 02:30 in a
 * one-hour spring gap is 03:30 (decision 2346).
 */
export function wallTimeToIso(value: string, timeZone?: string): string | undefined {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  if (!match) return undefined;
  const [, y, mo, d, h, mi] = match.map(Number);
  const local = new Date(y, mo - 1, d, h, mi);
  if (!timeZone) return Number.isNaN(local.getTime()) ? undefined : local.toISOString();
  const offsetAt = (instant: number) => {
    const parts = new Intl.DateTimeFormat("en-US", { timeZone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit" }).formatToParts(new Date(instant));
    const get = (type: string) => Number(parts.find((part) => part.type === type)?.value);
    return Date.UTC(get("year"), get("month") - 1, get("day"), get("hour"), get("minute"), get("second")) - instant;
  };
  try {
    const wall = Date.UTC(y, mo - 1, d, h, mi);
    const day = 86_400_000;
    // The offsets in force a day either side catch both sides of any change near the typed time.
    const candidates = [...new Set([wall - day, wall, wall + day].map(offsetAt))].map(offset => wall - offset);
    const readBack = (instant: number) => instant + offsetAt(instant);
    const valid = candidates.filter(instant => readBack(instant) === wall);
    const instant = valid.length ? Math.min(...valid) : Math.min(...candidates.filter(instant => readBack(instant) > wall));
    return Number.isFinite(instant) ? new Date(instant).toISOString() : undefined;
  } catch {
    return local.toISOString();
  }
}

/** True when a date box holds text that is no date, such as the year 20266 (browsers take up to six digits). Empty is
 *  not a problem: that is "none", chosen by the person. */
export function unreadableDate(value: string): boolean {
  return value !== "" && (!/^\d{4}-\d{2}-\d{2}(T|$)/.test(value) || Number.isNaN(Date.parse(value)));
}

/** A typed `datetime-local` value as the moment to send: null only when the box is empty. Text that is no moment is
 *  returned as typed, so the server refuses it; it never turns into "no end" (space-clock-r6 F1). */
export function typedInstant(value: string, timeZone?: string): string | null {
  return value ? wallTimeToIso(value, timeZone) ?? value : null;
}

/** The last minute of a picked day in `timeZone`: one minute before the next day starts there. Reading 23:59 of the day
 *  itself is wrong on the nights the clocks change at midnight, when 23:59 comes twice (space-clock-r6 F3). Text that is
 *  no date is returned as typed, for the server to refuse. */
export function dayEndIso(date: string, timeZone?: string): string {
  if (unreadableDate(date)) return date;
  const [year, month, day] = date.split("-").map(Number);
  const next = wallTimeToIso(`${new Date(Date.UTC(year, month - 1, day + 1)).toISOString().slice(0, 10)}T00:00`, timeZone);
  return next ? new Date(Date.parse(next) - 60_000).toISOString() : date;
}

/** An instant in ISO form, or the text itself when it is no moment, for the server to refuse. Never throws. */
export function instantOrText(value: string): string {
  const at = new Date(value);
  return Number.isNaN(at.getTime()) ? value : at.toISOString();
}
