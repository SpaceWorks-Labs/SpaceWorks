import { ph, t } from "@lingui/core/macro";
import { useContext, useEffect, useState } from "react";

import { staffRequest } from "../../lib/api";
import { EventTimeZone } from "../events/EventTimeInput";
import { formatEventDateTime } from "../events/formatEventDateTime";
import { formatZonedDateTime, knownZone } from "../../lib/format";
import { LogoLoader } from "../../components/LogoLoader";
import { LiveStatus } from "../../components/ui/LiveStatus";

type Label = { kind: "booking" | "event" | "reserved"; event_id?: number; title?: string; event_status?: string };
/** `tentative`: a pending booking that holds its slot because it is an event's venue (decision 223 (m)). */
type Span = { booking_id: number; starts_at: string; ends_at: string; label: Label; tentative?: boolean };
/** Decision 216: the room's calendar from the Bookings owner, read-only. Submit re-verifies. */
export type StaffAvailability = {
  space_id: number; timezone: string; range_starts_at: string; range_ends_at: string;
  opening_intervals: { starts_at: string; ends_at: string }[];
  busy: Span[]; pending: Span[];
  requested: { within_rules: boolean; rule_detail: string; conflict: boolean; holds_room_on_create: boolean };
};

/** An ISO instant as a `datetime-local` value in the browser's zone. */
export function toLocalInput(iso?: string | null) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Date(date.getTime() - date.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function iso(value: string) {
  const date = new Date(value);
  return value && !Number.isNaN(date.getTime()) ? date.toISOString() : null;
}

function windowText(row: { starts_at: string; ends_at: string }, eventZone?: string, spaceZone?: string) {
  // An event's screens name the event's clock; from Bookings the space's clock, named when it is not the reader's.
  const at = (value: string) => eventZone ? formatEventDateTime(value, eventZone) : formatZonedDateTime(value, spaceZone);
  return `${at(row.starts_at)} – ${at(row.ends_at)}`;
}

function labelText(label: Label) {
  if (label.kind === "event") {
    return label.event_status === "cancelled" ? t`Event (cancelled): ${ph({ labelTitle: label.title ?? "" })}` : t`Event: ${ph({ labelTitle: label.title ?? "" })}`;
  }
  return label.kind === "reserved" ? t`Reserved` : t`Booked`;
}

function verdict(requested: StaffAvailability["requested"]) {
  if (requested.conflict) {
    return requested.holds_room_on_create
      ? t`This time overlaps a confirmed booking. The booking will be refused.`
      : t`This time overlaps a confirmed booking. Approval will be refused while it does.`;
  }
  return requested.within_rules ? t`The room is free at this time.` : "";
}

/** Free/busy for the chosen room over the local day(s) of the chosen window. */
export function StaffBookingAvailability({ spaceId, start, end, refresh = 0 }: {
  spaceId: number; start: string; end: string;
  /** Change it after a booking is made: the calendar shown before it is out of date (screens-01b F19). */
  refresh?: number;
}) {
  // Inside an event's screens the calendar uses the event's clock, like the fields above it.
  const eventZone = useContext(EventTimeZone);
  const span = (row: { starts_at: string; ends_at: string }) => windowText(row, eventZone, result?.data?.timezone);
  const startsAt = iso(start);
  const endsAt = iso(end);
  const path = startsAt && endsAt && endsAt > startsAt
    ? `/admin/spaces/${spaceId}/bookings/availability/?${new URLSearchParams({ starts_at: startsAt, ends_at: endsAt })}` : null;
  // A plain effect, not a query: the staff booking form renders outside any QueryClient.
  const [result, setResult] = useState<{ path: string; refresh: number; data: StaffAvailability | null } | null>(null);
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    staffRequest<StaffAvailability>(path, { signal: controller.signal })
      .then(data => setResult({ path, refresh, data }))
      .catch(() => { if (!controller.signal.aborted) setResult({ path, refresh, data: null }); });
    return () => controller.abort();
  }, [path, refresh]);
  if (path === null) return null;
  if (result?.path !== path || result.refresh !== refresh) return <LogoLoader label={t`Checking room availability…`} size={48} className="min-h-16 py-3" />;
  const data = result.data;
  if (!data) return <p className="text-sm text-muted">{t`Room availability is unavailable. The booking is still checked when you submit.`}</p>;
  const message = verdict(data.requested);
  return <section className="grid gap-2 rounded-md border border-line p-2 text-sm sm:col-span-2" aria-label={t`Room availability`}>
    <p className="text-xs text-muted">{eventZone ? t`Room calendar in event time (${ph({ eventZone })}). Confirmed bookings hold the room, and so does a pending booking that is an event's venue.` : knownZone(data.timezone) ? t`Room calendar in the space's time (${ph({ timezone: data.timezone })}). Confirmed bookings hold the room, and so does a pending booking that is an event's venue.`
      // A zone this browser does not know: the times fall back to the reader's clock, so say so (space-clock-r2 F8).
      : t`Room calendar in your own time (${ph({ readerZone: new Intl.DateTimeFormat().resolvedOptions().timeZone })}): this browser does not know the space's time zone. Confirmed bookings hold the room, and so does a pending booking that is an event's venue.`}</p>
    {message ? data.requested.conflict ? <p role="alert">{message}</p> : <LiveStatus>{message}</LiveStatus> : null}
    {!data.requested.within_rules && data.requested.rule_detail ? <p role="alert">{data.requested.rule_detail}</p> : null}
    <div><strong>{t`Open`}</strong>
      {data.opening_intervals.length ? <ul>{data.opening_intervals.map(row => <li key={row.starts_at}>{span(row)}</li>)}</ul>
        : <p>{t`Closed for these days.`}</p>}</div>
    <div><strong>{t`Booked`}</strong>
      {data.busy.length ? <ul aria-label={t`Booked times`}>{data.busy.map(row => <li key={row.booking_id}>{span(row)} · {labelText(row.label)}{row.tentative ? ` · ${t`held tentatively, awaiting approval`}` : ""}</li>)}</ul>
        : <p>{t`No confirmed bookings on these days.`}</p>}</div>
    {data.pending.length ? <div><strong>{t`Awaiting approval (does not hold the room)`}</strong>
      <ul aria-label={t`Pending bookings`}>{data.pending.map(row => <li key={row.booking_id}>{span(row)} · {labelText(row.label)}</li>)}</ul></div> : null}
  </section>;
}
