import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useSearchParams } from "react-router-dom";

import { LogoLoader } from "../../../components/LogoLoader";
import { EmptyState, ErrorText } from "../../../components/ui";
import { Pagination } from "../../../components/ui/Pagination";
import { isRetryable } from "../../../lib/api/errors";
import { staffRequest } from "../../../lib/api";
import { formatDateTime } from "../../../lib/format";
import { AsyncSearchPicker, type PickerOption } from "../AsyncSearchPicker";
import { groupingErrorText, useActivity, type ActivityFilters } from "./groupingsApi";
import { useStepBackPage } from "../../../lib/useStepBackPage";

const PAGE_SIZE = 24;
const NO_FILTERS: ActivityFilters = { actor: "", area: "", member: "", start: "", end: "" };

type MemberRow = { id: number; user: { id: number; username: string; display_name: string } };
type Found = { id: number; username: string; name: string };

/** Who did something this reader's own feed shows: staff who are no members are found too, each person once. */
const findActors = async (makerspaceId: number, q: string): Promise<Found[]> =>
  (await staffRequest<{ results: Found[] }>(`/admin/makerspace/${makerspaceId}/activity/people?${new URLSearchParams({ q })}`)).results;
const findMembers = async (makerspaceId: number, q: string): Promise<Found[]> =>
  (await staffRequest<{ results: MemberRow[] }>(`/admin/memberships?${new URLSearchParams({ makerspace_id: String(makerspaceId), q })}`)).results
    .map(row => ({ id: row.id, username: row.user.username, name: row.user.display_name || row.user.username }));

/** Finds one person by name, so nobody needs to know an account or membership number. */
function PersonFilter({ makerspaceId, label, by, value, onChange }: { makerspaceId: number; label: string; by: "actor" | "member";
  value: PickerOption | null; onChange: (next: PickerOption | null) => void }) {
  const [term, setTerm] = useState("");
  const people = useQuery({ queryKey: ["activity-person-search", makerspaceId, by, term], enabled: term.length >= 2,
    queryFn: () => (by === "actor" ? findActors : findMembers)(makerspaceId, term) });
  const options = (people.data ?? []).map(row => ({ id: row.id, label: row.name, detail: `@${row.username}` }));
  return <AsyncSearchPicker label={label} placeholder={t`Search by name`} selected={value ? [value] : []} options={term.length >= 2 ? options : []}
    loading={people.isFetching} onSearch={setTerm} error={people.error?.message}
    emptyText={term.length < 2 ? t`Type at least two letters.` : by === "actor" ? t`No one in this activity matches.` : t`No one on the roster matches.`}
    onChange={next => onChange(next.length ? next[next.length - 1] : null)} />;
}

/**
 * The space's activity feed (decision 960): who did what, newest first, 24 per page. The server limits it to
 * the viewer's audit areas and, for a unit- or grouping-scoped lead, to entries about members in their scope.
 * A row about a member links to that member's page (`?member=<account id>`), keeping the rest of the address so
 * closing it comes back to this feed and its filters.
 * With `membershipId` it is one member's history, shown inside that member's page.
 */
export function ActivityPage({ makerspaceId, membershipId }: { makerspaceId: number; membershipId?: number }) {
  const [page, setPage] = useState(1);
  const [filters, setFilters] = useState<ActivityFilters>(membershipId ? { ...NO_FILTERS, member: String(membershipId) } : NO_FILTERS);
  const [actor, setActor] = useState<PickerOption | null>(null);
  const [member, setMember] = useState<PickerOption | null>(null);
  const [params] = useSearchParams();
  const memberHref = (id: number) => { const next = new URLSearchParams(params); next.set("member", String(id)); return `?${next}`; };
  const feed = useActivity(makerspaceId, page, filters);
  useStepBackPage(feed, page, setPage);
  const set = (key: keyof ActivityFilters, value: string) => { setPage(1); setFilters(current => ({ ...current, [key]: value })); };
  const day = (key: "start" | "end", label: string) =>
    <label className="grid min-w-0 content-start gap-1 text-sm">{label}
      <input className="desk-input w-full min-w-0" type="date" value={filters[key]} onChange={event => set(key, event.target.value)} /></label>;
  return <section aria-label={membershipId ? t`History` : t`Activity`} className="grid gap-4">
    <div className="grid min-w-0 gap-3 sm:grid-cols-2 lg:grid-cols-5">
      <label className="grid min-w-0 content-start gap-1 text-sm">{t`Category`}
        <select className="desk-input max-w-full" value={filters.area} onChange={event => set("area", event.target.value)}>
          <option value="">{t`Any category`}</option>
          <option value="inventory">{t`Inventory`}</option><option value="events">{t`Events`}</option>
          <option value="machines">{t`Machines`}</option><option value="bookings">{t`Bookings`}</option>
          <option value="membership">{t`Membership`}</option><option value="payments">{t`Payments`}</option>
        </select></label>
      <PersonFilter makerspaceId={makerspaceId} label={t`Done by`} by="actor" value={actor}
        onChange={next => { setActor(next); set("actor", next ? String(next.id) : ""); }} />
      {membershipId ? null : <PersonFilter makerspaceId={makerspaceId} label={t`About member`} by="member" value={member}
        onChange={next => { setMember(next); set("member", next ? String(next.id) : ""); }} />}
      {day("start", t`From`)}
      {day("end", t`Up to and including`)}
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
          <span>{row.actor_display ?? (row.actor_not_carried ? t`Name not carried over by the move` : t`The system`)}</span>
          {row.member_user_id && !membershipId ? <Link className="underline" to={memberHref(row.member_user_id)}>{t`Open member`}</Link> : null}
          {row.target_link ? <Link className="underline" to={row.target_link.path}>{row.target_link.label}</Link> : null}
        </div>
      </li>)}
    </ul> : null}
    {feed.data ? <Pagination page={page} totalPages={Math.max(1, Math.ceil(feed.data.count / PAGE_SIZE))} onChange={setPage}
      count={feed.data.count} pageSize={PAGE_SIZE} disabled={feed.isFetching} /> : null}
  </section>;
}
