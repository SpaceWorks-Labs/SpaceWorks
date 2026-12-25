import { formatEventDateTime } from "../../events/formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { guestCounts } from "../guestCounts";
import { ListLayout } from "../../../components/layouts";
import { ListRow, StatusBadge } from "../../../components/ui";
import { ScopedEventDrawer } from "../ScopedEventDrawer";
import { OrganizedAttendanceTable } from "./OrganizedAttendanceTable";
import { useEveryOrganizedEvent, useOrganizedEvents, type EventAdmin } from "../organizedEventsApi";
import { opsQueryState, useOpsTabs, opsStatusLabel } from "../opsPresentation";

const PAGE_SIZE = 50;
// The generated type gains makerspace_slug at the next OpenAPI regeneration (open items A20).
type SelectedEvent = Pick<EventAdmin, "id" | "makerspace_id"> & { makerspace_slug?: string };

export function OrganizedEventsPanel() {
  const [selected, setSelected] = useState<SelectedEvent | null>(null);
  const tabs = useOpsTabs("organizedView", [{ key: "all", label: t`All events` }, { key: "upcoming", label: t`Upcoming` }, { key: "past", label: t`Past` }, { key: "attendance", label: t`Attendance` }], "all");
  const [pageState, setPageState] = useState({ page: 1, tab: tabs.active });
  // A page number belongs to the tab it was chosen on; switching tabs starts again at page 1.
  const asked = pageState.tab === tabs.active ? pageState.page : 1;
  const setPage = (next: number) => setPageState({ page: next, tab: tabs.active });
  const dated = tabs.active === "upcoming" || tabs.active === "past";
  const paged = useOrganizedEvents(asked, PAGE_SIZE);
  const every = useEveryOrganizedEvent(dated);
  const events = dated ? every : paged;
  // Upcoming and Past are filtered across every page, then paged here, so no event hides on another page.
  const now = new Date();
  const matching = dated ? (every.data?.results ?? []).filter(row => (new Date(row.ends_at) < now) === (tabs.active === "past")) : [];
  if (tabs.active === "past") matching.reverse();
  const count = dated ? matching.length : paged.data?.count ?? 0;
  // These two tabs are paged here, so the last page is never past the rows that are left.
  const page = dated ? Math.min(asked, Math.max(1, Math.ceil(count / PAGE_SIZE))) : asked;
  const rows = dated ? matching.slice((page - 1) * PAGE_SIZE, page * PAGE_SIZE) : paged.data?.results ?? [];
  // A20: the drawer carries the event space's switches, so its feature-gated sections are not lost.
  if (selected) return <ScopedEventDrawer key={selected.id} eventId={selected.id} makerspaceId={selected.makerspace_id} slug={selected.makerspace_slug ?? ""} onClose={() => setSelected(null)} />;
  // A25: counts-only attendance across every venue, fetched only while its tab is open.
  if (tabs.active === "attendance") return <div onClickCapture={tabs.onClickCapture}><OrganizedAttendanceTable tabs={tabs.tabs} activeTab={tabs.active} /></div>;
  return <div onClickCapture={tabs.onClickCapture}><ListLayout header={{ title: t`Organized events`, subtitle: t`Events you run with your organization, across spaces.` }}
    state={opsQueryState(events, "organized events")} tabs={tabs.tabs} activeTab={tabs.active} isEmpty={events.isSuccess && !count}
    empty={{ message: dated ? (tabs.active === "past" ? t`No past organized events.` : t`No upcoming organized events.`) : t`No organized events. Events your organization runs will appear here.` }}
    body={{ kind: "rows", rows: rows.map(row => <ListRow key={row.id} title={row.title} identity={{ kind: "date", date: row.starts_at, timeZone: row.timezone_name || undefined }} draft={row.status === "draft"}
      onClick={() => setSelected({ id: row.id, makerspace_id: row.makerspace_id, makerspace_slug: (row as SelectedEvent).makerspace_slug })}
      meta={<><span>{formatEventDateTime(row.starts_at, row.timezone_name)} · {formatEventDateTime(row.ends_at, row.timezone_name)} · {row.location || t`Location to be confirmed`}</span><span className="block">{row.organizers.map(organizer => <span className="block" key={organizer.slug}><span>{organizer.name}</span> <span>({organizer.slug})</span></span>)}</span></>}
      right={<div className="grid justify-items-end gap-2"><StatusBadge domain="event" status={row.status} label={opsStatusLabel(row.status)} /><RegistrationTotals event={row} />{row.capacity ? <progress className="h-1 w-28 accent-accent" value={guestCounts(row).going} max={row.capacity} aria-label={t`${ph({ title: row.title })} places filled`} /> : null}</div>} />) }}
    pagination={{ page, pageSize: PAGE_SIZE, count, onChange: setPage, query: dated ? null : paged }} /></div>;
}

function RegistrationTotals({ event }: { event: EventAdmin }) {
  const counts = event.registration_counts;
  // Numbers of guests leave crew places out (decisions 2254 and 2299).
  const { going, checkedIn } = guestCounts(event);
  const awaiting = going - checkedIn;
  const pending = counts.pending_approval ?? 0;
  const rejected = counts.rejected ?? 0;
  const total = going + counts.waitlisted + counts.cancelled + pending + rejected;
  return <div className="text-right text-xs tabular-nums text-muted">
    <span className="block text-sm text-ink">{event.capacity ? t`${ph({ registered: going })} / ${ph({ capacity: event.capacity })} going` : t`${ph({ registered: going })} / unlimited going`}</span>
    <span className="block">{t`${total} total`}</span><span className="block">{t`${ph({ registered: awaiting })} registered · ${ph({ attended: checkedIn })} attended`}</span>
    <span className="block">{t`${ph({ waitlisted: counts.waitlisted })} waitlisted · ${ph({ cancelled: counts.cancelled })} cancelled`}</span><span className="block">{t`${pending} pending · ${rejected} rejected`}</span>
  </div>;
}
