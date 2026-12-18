import { t } from "@lingui/core/macro";
import { useState } from "react";
import { Link } from "react-router-dom";

import { LogoLoader } from "../../../components/LogoLoader";
import { EmptyState, ErrorText } from "../../../components/ui";
import { Pagination } from "../../../components/ui/Pagination";
import { isRetryable } from "../../../lib/api/errors";
import { formatDateTime } from "../../../lib/format";
import { groupingErrorText, useActivity, type ActivityFilters } from "./groupingsApi";

const PAGE_SIZE = 24;
const NO_FILTERS: ActivityFilters = { actor: "", area: "", member: "", start: "", end: "" };

/**
 * The space's activity feed (decision 960): who did what, newest first, 24 per page. The server limits it to
 * the viewer's audit areas and, for a unit- or grouping-scoped lead, to entries about members in their scope.
 * A row about a member links to that member's page (`?member=<account id>`).
 */
export function ActivityPage({ makerspaceId }: { makerspaceId: number }) {
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<ActivityFilters>(NO_FILTERS);
  const feed = useActivity(makerspaceId, page, filters);
  const set = (key: keyof ActivityFilters, value: string) => { setPage(1); setFilters(current => ({ ...current, [key]: value })); };
  const field = (key: keyof ActivityFilters, label: string, type: "text" | "date" | "number") =>
    <label className="grid min-w-0 gap-1 text-sm">{label}
      <input className="desk-input w-full min-w-0" type={type} inputMode={type === "number" ? "numeric" : undefined} value={filters[key]}
        onChange={event => set(key, event.target.value)} /></label>;
  return <section aria-label={t`Activity`} className="grid gap-4">
    <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <label className="grid min-w-0 gap-1 text-sm">{t`Category`}
        <select className="desk-input max-w-full" value={filters.area} onChange={event => set("area", event.target.value)}>
          <option value="">{t`Any category`}</option>
          <option value="inventory">{t`Inventory`}</option><option value="events">{t`Events`}</option>
          <option value="machines">{t`Machines`}</option><option value="bookings">{t`Bookings`}</option>
          <option value="membership">{t`Membership`}</option><option value="payments">{t`Payments`}</option>
        </select></label>
      {field("actor", t`Person (account id)`, "number")}
      {field("member", t`Member (membership id)`, "number")}
      {field("start", t`From`, "date")}
      {field("end", t`Until (exclusive)`, "date")}
    </div>
    {feed.isPending ? <LogoLoader label={t`Loading activity…`} size={48} className="min-h-16 py-3" /> : null}
    {feed.isError ? <ErrorText message={groupingErrorText(feed.error)} onRetry={isRetryable(feed.error) ? () => void feed.refetch() : undefined} /> : null}
    {feed.data && !feed.data.results.length ? <EmptyState title={t`No activity to show`}
      description={t`Nothing matches these filters, or nothing you are allowed to see has happened yet.`} /> : null}
    {feed.data?.results.length ? <ul className="grid gap-2" aria-label={t`Activity entries`}>
      {feed.data.results.map(row => <li key={row.id} className="rounded-lg border border-line p-3 text-sm">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <span className="font-semibold text-ink">{row.action_label}</span>
          <time dateTime={row.created_at} className="text-muted">{formatDateTime(row.created_at)}</time>
        </div>
        <div className="mt-1 flex flex-wrap gap-x-4 text-muted">
          <span>{row.actor_display ?? t`The system`}</span>
          {row.member_user_id ? <Link className="underline" to={`?member=${row.member_user_id}`}>{t`Open member`}</Link> : null}
          {row.target_link ? <Link className="underline" to={row.target_link.path}>{row.target_link.label}</Link> : null}
        </div>
      </li>)}
    </ul> : null}
    {feed.data ? <Pagination page={page} totalPages={Math.max(1, Math.ceil(feed.data.count / PAGE_SIZE))} onChange={setPage}
      count={feed.data.count} pageSize={PAGE_SIZE} disabled={feed.isFetching} /> : null}
  </section>;
}
