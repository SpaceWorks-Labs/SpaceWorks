import { ph, t } from "@lingui/core/macro";
import { EmptyState, ListRow, PagePager, StatusBadge } from "../../components/ui";
import type { Paginated } from "../../lib/usePaginatedQuery";
import type { EventHistory, EventHistoryPage, HistoryEvent, HistoryList } from "./eventHistoryApi";
import { formatEventDateTime } from "./formatEventDateTime";

function statusLabel(status: string) {
  switch (status) {
    case "registered": return t`Registered`;
    case "attended": return t`Attended`;
    case "waitlisted": return t`Waitlisted`;
    case "pending_approval": return t`Pending approval`;
    case "rejected": return t`Rejected`;
    case "cancelled": return t`Cancelled`;
    default: return t`Status unknown`;
  }
}
// line-web-02-r3 F4: in the event's own zone (shown with the time), not the viewer's.
const when = (event: HistoryEvent) => {
  const start = formatEventDateTime(event.starts_at, event.timezone_name), place = event.location;
  return place ? t`${start} · ${place}` : start;
};
const rowsOf = <T,>(list: T[] | Paginated<T> | undefined): T[] => Array.isArray(list) ? list : Array.isArray(list?.results) ? list.results : [];
const pageOf = <T,>(list: T[] | Paginated<T> | undefined) => Array.isArray(list) || !list ? null : list;

/** Counts plus the registrations and talks behind them; shared by the member area and the staff member drawer.
 *  Given a paged body (F3) and `onPage`, each list gets its own pager. */
export function EventHistoryLists({ history, emptyMessage, compact = false, pages, onPage, paging = false, ticketHref }: {
  history: EventHistory | EventHistoryPage; emptyMessage: string; compact?: boolean;
  pages?: Record<HistoryList, number>; onPage?: (list: HistoryList, page: number) => void; paging?: boolean;
  /** The member's own page links each live registration to its ticket; the staff drawer passes nothing. */
  ticketHref?: (registrationId: number) => string;
}) {
  // Tolerate a partial body rather than crash the drawer or page that hosts this block.
  const registrations = rowsOf<EventHistory["registrations"][number]>(history.registrations);
  const speaking = rowsOf<EventHistory["speaking"][number]>(history.speaking);
  const counts = history.counts ?? { registered: 0, attended: 0, cancelled: 0, speaking: 0 };
  if (!registrations.length && !speaking.length) return <EmptyState message={emptyMessage} />;
  const stats = [[t`Registered`, counts.registered], [t`Attended`, counts.attended], [t`Cancelled`, counts.cancelled], [t`Speaking`, counts.speaking]] as const;
  const pager = (list: HistoryList, page: Paginated<unknown> | null) => page && onPage
    ? <PagePager page={pages?.[list] ?? 1} setPage={(next) => onPage(list, next)} count={page.count} next={page.next} disabled={paging} /> : null;
  const shown = compact ? 5 : registrations.length;
  return <div className="grid gap-5">
    <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">{stats.map(([label, value]) => <div key={label} className="min-w-0 rounded-xl border border-line bg-panel p-3">
      <dt className="text-sm text-muted">{label}</dt><dd className="mt-1 text-xl font-semibold tabular-nums text-ink">{value}</dd></div>)}</dl>
    {speaking.length ? <section className="grid gap-3" aria-label={t`Spoke at`}>
      <h3 className="title-section">{t`Spoke at`}</h3>
      {speaking.slice(0, compact ? 5 : undefined).map((row) => <ListRow key={row.speaker_id} title={row.event.title}
        identity={{ kind: "date", date: row.event.starts_at, timeZone: row.event.timezone_name || undefined }} meta={when(row.event)} right={<StatusBadge status="speaker" label={t`Speaker`} />} />)}
      {pager("speaking", pageOf(history.speaking))}
    </section> : null}
    {registrations.length ? <section className="grid gap-3" aria-label={t`Registrations`}>
      <h3 className="title-section">{compact ? t`Recent registrations` : t`Registrations`}</h3>
      {registrations.slice(0, shown).map((row) => <ListRow key={row.registration_id} title={row.event.title}
        identity={{ kind: "date", date: row.event.starts_at, timeZone: row.event.timezone_name || undefined }} meta={when(row.event)}
        href={ticketHref && !["cancelled", "rejected"].includes(row.status) ? ticketHref(row.registration_id) : undefined}
        right={<StatusBadge status={row.status} label={statusLabel(row.status)} />} />)}
      {compact && registrations.length > shown ? <p className="text-sm text-muted">{t`Showing the ${shown} most recent of ${ph({ length: registrations.length })}.`}</p> : null}
      {pager("registrations", pageOf(history.registrations))}
    </section> : null}
  </div>;
}
