import { LogoLoader } from "../../components/LogoLoader";
import { formatLocale } from "../../lib/format";
import { t } from "@lingui/core/macro";
import { EmptyState } from "../../components/ui/EmptyState";
import { useLayoutMedia } from "../../components/layouts/useLayoutMedia";
import { MonthCalendar, type CalendarEntry } from "../discovery/MonthCalendar";
import { monthWindow } from "../discovery/useDiscoveryState";
import { dayStart } from "../discovery/calendarDates";
import { usePublicAvailability, type PublicBookableSpace } from "./publicBookingsApi";
import { isRetryable } from "../../lib/api/errors";

/** Phones get the month as a day-grouped list: a seven-column grid there is either squeezed to
 * ~45px cells or scrolled sideways, and both hide the booked times people came to read. */
function DayAgenda({ entries, label, timeZone }: { entries: CalendarEntry[]; label: string; timeZone: string }) {
  const day = new Intl.DateTimeFormat(formatLocale(), { dateStyle: "full", timeZone });
  const groups = new Map<string, CalendarEntry[]>();
  for (const entry of [...entries].sort((a, b) => Date.parse(a.startsAt) - Date.parse(b.startsAt))) {
    const key = day.format(new Date(entry.startsAt));
    groups.set(key, [...(groups.get(key) ?? []), entry]);
  }
  return <section aria-label={label} className="mb-5 grid gap-4">{[...groups.entries()].map(([date, items]) => <div key={date} className="grid gap-2">
    <p className="eyebrow">{date}</p>
    <ul className="grid gap-2">{items.map(item => <li key={item.id} className="break-words rounded-lg border border-line bg-panel px-3 py-2 text-sm text-ink">{item.label}</li>)}</ul>
  </div>)}</section>;
}

export function SpaceDiscoveryCalendar({ slug, space, month, timeZone = "UTC" }: { slug: string; space: PublicBookableSpace; month: string; timeZone?: string }) {
  const monthGrid = useLayoutMedia("(min-width: 768px)");
  const { start, end } = monthWindow(month, timeZone);
  // The API caps each window at exactly 31 days. A local 31-day month with a
  // daylight-saving fallback is longer, so split only that case and deduplicate
  // bookings that overlap the boundary. Both windows must succeed before display.
  const split = end.getTime() - start.getTime() > 31 * 24 * 60 * 60 * 1000;
  const [year, number] = month.split("-").map(Number);
  const midpoint = dayStart(year, number, 16, timeZone);
  const future = end.getTime() > Date.now();
  const enabled = space.show_public_availability && future;
  const availability = usePublicAvailability(slug, space.public_token, start.toISOString(), (split ? midpoint : end).toISOString(), enabled);
  const remainder = usePublicAvailability(slug, space.public_token, midpoint.toISOString(), end.toISOString(), enabled && split);
  if (!space.show_public_availability || availability.data?.availability === null || (split && remainder.data?.availability === null)) return <p className="mt-4 text-sm text-muted">{t`Availability is not published. Submit a time for the makerspace to check.`}</p>;
  if (!future) return <p className="mt-4 text-sm text-muted">{t`Choose the current month or a later month to check upcoming availability.`}</p>;
  if (availability.isLoading || (split && remainder.isLoading)) return <LogoLoader label={t`Loading published bookings...`} />;
  const error = availability.error ?? (split ? remainder.error : null);
  if (error) return <div role="alert" className="mt-4"><p className="text-sm text-danger">{t`Availability could not be checked. This does not mean the space is free.`}</p>{[availability.error, split ? remainder.error : null].filter(Boolean).some(isRetryable) ? <button type="button" className="desk-button" onClick={() => { void availability.refetch(); if (split) void remainder.refetch(); }}>{t`Retry availability`}</button> : null}</div>;
  if (!availability.data || (split && !remainder.data)) return null;
  const intervals = [...(availability.data.availability ?? [])];
  if (split && remainder.data?.availability) {
    // A booking seen in both windows is one row: by its `booking_id` (decision 2093), or, from a server
    // that predates it, by its times, name and kind, matched once each so same-time bookings both stay.
    const identity = (interval: (typeof intervals)[number]) => interval.booking_id
      ?? JSON.stringify([interval.starts_at, interval.ends_at, interval.booker_name, Boolean(interval.tentative)]);
    const overlap = new Map<string, number>();
    for (const interval of intervals) {
      if (Date.parse(interval.ends_at) <= midpoint.getTime()) continue;
      const key = identity(interval);
      overlap.set(key, (overlap.get(key) ?? 0) + 1);
    }
    for (const interval of remainder.data.availability) {
      const key = identity(interval);
      const count = Date.parse(interval.starts_at) < midpoint.getTime() ? (overlap.get(key) ?? 0) : 0;
      if (count) overlap.set(key, count - 1);
      else intervals.push(interval);
    }
  }
  const name = space.name;
  const label = t`${name} published bookings`;
  const time = (at: string) => new Date(at).toLocaleTimeString(formatLocale(), { hour: "2-digit", minute: "2-digit", timeZone });
  const entries = intervals.map((interval, index) => {
    // A pending event hold is labelled "Tentative" and never carries a name (its booker_name is null).
    const start = time(interval.starts_at);
    const end = time(interval.ends_at);
    const booker = space.show_public_booker_names ? interval.booker_name : null;
    const entryLabel = interval.tentative ? t`Tentative ${start}–${end}` : booker ? t`Booked ${start}–${end} · ${booker}` : t`Booked ${start}–${end}`;
    return { id: interval.booking_id ?? `${interval.starts_at}-${index}`, startsAt: interval.starts_at, endsAt: interval.ends_at, label: entryLabel };
  });
  return <div className="mt-5">
    <p className="mb-3 text-sm text-muted">{t`Confirmed bookings only. Empty dates do not guarantee a bookable time; rules are checked when you submit.`}</p>
    {!intervals.length ? <EmptyState message={t`No confirmed bookings are published in this month.`} /> : null}
    {monthGrid ? <MonthCalendar month={month} timeZone={timeZone} label={label} entries={entries} />
      : entries.length ? <DayAgenda entries={entries} label={label} timeZone={timeZone} /> : null}
  </div>;
}
