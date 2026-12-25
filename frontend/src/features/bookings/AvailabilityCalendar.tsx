import { formatLocale, knownZone, localDateIn, wallTimeToIso } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { EmptyState } from "../../components/ui/EmptyState";
import { useEffect, useMemo, useState } from "react";

import { usePublicAvailability } from "./publicBookingsApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";

const WINDOW_DAYS = 14;

/** 14 of the space's days from its own midnight (space-clock-r2 F5); without a known zone, the browser's. */
function windowDates(offset: number, timeZone?: string) {
  const [year, month, day] = localDateIn(timeZone).split("-").map(Number);
  const midnight = (shift: number) => wallTimeToIso(`${new Date(Date.UTC(year, month - 1, day + shift)).toISOString().slice(0, 10)}T00:00`, timeZone) ?? "";
  return { startsAt: midnight(offset * WINDOW_DAYS), endsAt: midnight((offset + 1) * WINDOW_DAYS) };
}

function rangeLabel(startsAt: string, endsAt: string, timeZone?: string) {
  const format = new Intl.DateTimeFormat(formatLocale(), { dateStyle: "medium", timeZone });
  const inclusiveEnd = new Date(new Date(endsAt).getTime() - 1);
  return `${format.format(new Date(startsAt))} – ${format.format(inclusiveEnd)}`;
}

function intervalLabel(startsAt: string, endsAt: string, timeZone?: string) {
  const format = new Intl.DateTimeFormat(formatLocale(), { dateStyle: "medium", timeStyle: "short", timeZone });
  return `${format.format(new Date(startsAt))} – ${format.format(new Date(endsAt))}`;
}

export function AvailabilityCalendar({ makerspaceSlug, publicToken }: {
  makerspaceSlug: string;
  publicToken: string;
}) {
  const [offset, setOffset] = useState(0);
  // The answer names the space's zone; once known it is kept, and the window moves to the space's days.
  const [zone, setZone] = useState<string>();
  const window = useMemo(() => windowDates(offset, zone), [offset, zone]);
  const availability = usePublicAvailability(makerspaceSlug, publicToken, window.startsAt, window.endsAt);
  const served = knownZone(availability.data?.timezone);
  useEffect(() => { if (served && served !== zone) setZone(served); }, [served, zone]);

  return (
    <section className="rounded-lg border border-brand bg-brand-soft p-4" aria-labelledby={"availability-" + publicToken}>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h3 id={"availability-" + publicToken} className="title-section">{t`Published availability`}</h3>
          <p className="eyebrow mt-1">{rangeLabel(window.startsAt, window.endsAt, zone)}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button className="desk-button-ghost" type="button" disabled={offset === 0} onClick={() => setOffset((value) => Math.max(0, value - 1))}>{t`Previous 14 days`}</button>
          <button className="desk-button-ghost" type="button" onClick={() => setOffset((value) => value + 1)}>{t`Next 14 days`}</button>
        </div>
      </div>
      {availability.isLoading ? <LogoLoader label={t`Checking confirmed bookings...`} size={48} className="min-h-16 py-3" /> : null}
      {availability.error ? (
        <div className="mt-3" role="alert">
          <p className="text-sm text-danger">{isRetryable(availability.error) ? t`Availability could not be checked. This does not mean the space is free.` : t`This content is no longer available for your access.`}</p>
          {isRetryable(availability.error) ? <button className="desk-button-ghost mt-2" type="button" onClick={() => availability.refetch()}>{t`Retry`}</button> : null}
        </div>
      ) : null}
      {availability.data?.opening_intervals ? <div className="mt-3 text-sm text-muted">
        <p className="font-semibold">{t`Opening times (${ph({ timezone: availability.data.timezone })})`}</p>
        {availability.data.opening_intervals.length === 0 ? <p>{t`The makerspace is closed in this window.`}</p> : <ul>{availability.data.opening_intervals.map((interval) => <li key={interval.starts_at}>{intervalLabel(interval.starts_at, interval.ends_at, availability.data.timezone)}</li>)}</ul>}
      </div> : null}
      {/* Closed time is already the gaps in the opening times above; list only the other blocks,
          and only where the room publishes its availability (decision 219c; the server enforces it). */}
      {availability.data?.availability != null && availability.data.unavailable?.some((block) => block.kind === "unavailable") ? (
        <ul className="mt-3 grid gap-2" aria-label={t`Unavailable times`}>
          {(availability.data.unavailable ?? []).filter((block) => block.kind === "unavailable").map((block) => (
            <li className="break-words rounded-lg border border-warn bg-warn-soft px-3 py-2 text-sm text-ink" key={"unavailable" + block.starts_at + block.ends_at}>
              <span className="mr-2 font-semibold">{t`Unavailable`}</span>
              <time className="tabular-nums" dateTime={block.starts_at}>{intervalLabel(block.starts_at, block.ends_at, availability.data?.timezone)}</time>
            </li>
          ))}
        </ul>
      ) : null}
      {availability.data?.availability === null ? (
        <p className="mt-3 text-sm text-muted">{t`Availability is not published. You may still submit your selected time for the makerspace to check.`}</p>
      ) : null}
      {availability.data?.availability?.length === 0 ? (
        <EmptyState message={t`No confirmed bookings are published in this window.`} />
      ) : null}
      {availability.data?.availability?.length ? (
        <ul className="mt-3 grid gap-2">
          {/* A pending event hold reads like an unavailable block, labelled, and never names anyone. */}
          {availability.data.availability.map((interval) => interval.tentative ? (
            <li className="break-words rounded-lg border border-warn bg-warn-soft px-3 py-2 text-sm text-ink" key={interval.starts_at + interval.ends_at}>
              <span className="mr-2 font-semibold">{t`Tentative`}</span>
              <time className="tabular-nums" dateTime={interval.starts_at}>{intervalLabel(interval.starts_at, interval.ends_at, availability.data?.timezone)}</time>
            </li>
          ) : (
            <li className="break-words rounded-lg border border-line bg-panel px-3 py-2 text-sm text-ink" key={interval.starts_at + interval.ends_at}>
              <span className="mr-2 font-semibold">{t`Booked`}</span>
              <time className="tabular-nums" dateTime={interval.starts_at}>{intervalLabel(interval.starts_at, interval.ends_at, availability.data?.timezone)}</time>
              {interval.booker_name !== null ? <span className="ml-2">{interval.booker_name}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
    </section>
  );
}
