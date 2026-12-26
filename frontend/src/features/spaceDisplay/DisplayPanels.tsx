import { ph, plural, t } from "@lingui/core/macro";
import { formatLocale, knownZone } from "../../lib/format";
import type { DisplayCalendar, DisplayEvent, HereNow, MachinesNow } from "./api";
import { machineStatusLabel } from "./MachinesNowSection";
import { othersLabel, PersonCard } from "./PersonCard";

/** Rows a panel starts with; the canvas passes fewer when they would run off the screen. */
export const TV_ROWS = 6;
const MAX_TV_CARDS = 6;
const MAX_TV_LIVE = 3;
// Three cards to a row on a TV. Free machines first: that is what people across the room look for.
const PER_ROW = 3;
const MACHINE_ORDER = { free: 0, in_use: 1, out_of_service: 2 } as const;
const more = "text-3xl font-semibold text-ink";

/** An event starts on its own clock (decision 2236). The zone is named when it is not the space's, which the screen's own
 *  clock shows: the people in front of it read that one, whatever zone the TV's computer is set to (screens-01a-r6 F2). */
const when = (event: DisplayEvent, spaceZone: string) => {
  const zone = knownZone(event.timezone_name);
  return new Intl.DateTimeFormat(formatLocale(), { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit",
    timeZone: zone ?? spaceZone, timeZoneName: zone && zone !== spaceZone ? "short" : undefined }).format(new Date(event.starts_at));
};

const heading = "mb-6 text-4xl font-semibold text-ink";

export function HereNowPanel({ data, rows = TV_ROWS }: { data: HereNow; rows?: number }) {
  const shown = data.people.slice(0, Math.min(MAX_TV_CARDS, rows * PER_ROW));
  const others = data.total - shown.length;
  return <section aria-labelledby="tv-here" className="grid gap-6">
    <h2 id="tv-here" className={heading}>{t`Here now`}</h2>
    {data.total === 0 ? <p className="text-3xl text-muted">{t`No one is checked in right now.`}</p> : <>
      {shown.length ? <ul className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{shown.map((card) => <li key={`${card.handle ?? card.display_name}-${card.since}`}><PersonCard card={card} tv /></li>)}</ul> : null}
      {others > 0 ? <p className={more}>{othersLabel(others, shown.length > 0)}</p> : null}
    </>}
  </section>;
}

export function MachinesPanel({ data, rows = TV_ROWS }: { data: MachinesNow; rows?: number }) {
  const shown = [...data.items].sort((a, b) => MACHINE_ORDER[a.status] - MACHINE_ORDER[b.status]).slice(0, rows * PER_ROW);
  const hidden = data.free + data.in_use + data.out_of_service - shown.length;
  return <section aria-labelledby="tv-machines" className="grid gap-6">
    <h2 id="tv-machines" className={heading}>{t`Machines now`}</h2>
    <p className="text-3xl text-ink">{t`${ph({ free: data.free })} free · ${ph({ inUse: data.in_use })} in use · ${ph({ outOfService: data.out_of_service })} out of service`}</p>
    <ul className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{shown.map((item) =>
      <li key={`${item.name}-${item.type}`} className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-line bg-panel p-5">
        <span className="min-w-0"><span className="block break-words text-4xl font-semibold text-ink">{item.name}</span><span className="block text-2xl text-muted">{item.type}</span></span>
        <span className={`rounded-full border px-4 py-1 text-3xl font-semibold ${item.status === "free" ? "border-success text-success-ink" : item.status === "in_use" ? "border-warn text-warn-ink" : "border-danger bg-danger text-on-danger"}`}>{machineStatusLabel(item.status)}</span>
      </li>)}</ul>
    {hidden > 0 ? <p className={more}>{plural(ph({ hidden }), { one: "and # more machine", other: "and # more machines" })}</p> : null}
  </section>;
}

/** Live-now card plus the next events: the calendar at room-reading distance. */
export function CalendarPanel({ data, timeZone, now, rows = TV_ROWS }: { data: DisplayCalendar; timeZone: string; now: number; rows?: number }) {
  const coming = data.events.filter((event) => new Date(event.ends_at).getTime() >= now && !event.live);
  const live = data.live.slice(0, Math.min(MAX_TV_LIVE, rows));
  const upcoming = coming.slice(0, rows);
  const moreLive = data.live.length - live.length;
  const moreComing = coming.length - upcoming.length;
  const month = new Date(`${data.month}-01T12:00:00Z`).toLocaleDateString(formatLocale(), { month: "long", year: "numeric", timeZone: "UTC" });
  return <section aria-labelledby="tv-calendar" className="grid gap-6">
    <h2 id="tv-calendar" className={heading}>{t`Events calendar`} <span className="text-2xl font-normal text-muted">{month}</span></h2>
    {live.map((event) => <div key={event.token} className="rounded-xl border border-success bg-success-soft p-6">
      <p className="text-lg font-semibold uppercase text-success-ink">{t`Live now`}</p>
      <p className="break-words text-4xl font-semibold text-ink">{event.title}</p>
      {event.location ? <p className="text-xl text-muted">{event.location}</p> : null}
    </div>)}
    {moreLive > 0 ? <p className={more}>{plural(ph({ moreLive }), { one: "and # more live now", other: "and # more live now" })}</p> : null}
    {upcoming.length === 0 && data.live.length === 0 ? <p className="text-3xl text-muted">{t`No events coming up.`}</p> : null}
    <ul className="grid gap-3">{upcoming.map((event) => <li key={event.token} className="flex flex-wrap items-baseline justify-between gap-3 rounded-xl border border-line bg-panel p-5">
      <span className="break-words text-2xl font-semibold text-ink">{event.title}</span>
      <span className="text-xl text-muted">{when(event, timeZone)}</span>
    </li>)}</ul>
    {moreComing > 0 ? <p className={more}>{plural(ph({ moreComing }), { one: "and # more event this month", other: "and # more events this month" })}</p> : null}
  </section>;
}

export function AnnouncementPanel({ text }: { text: string }) {
  return <section aria-labelledby="tv-note" className="grid gap-6">
    <h2 id="tv-note" className={heading}>{t`Announcement`}</h2>
    <p className="whitespace-pre-line break-words text-5xl leading-tight text-ink">{text}</p>
  </section>;
}
