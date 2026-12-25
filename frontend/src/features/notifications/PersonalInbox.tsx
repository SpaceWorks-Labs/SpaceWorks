import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ListLayout } from "../../components/layouts";
import { ErrorBlock, ListRow, RelativeTime, StatusPill, type Action, type IconName } from "../../components/ui";
import { RouteLink } from "../../components/ui/RouteLink";
import { memberRequest, staffRequest } from "../../lib/api";
import { blockingError, refreshFailedCallout } from "../../components/layouts/refreshFailure";
import { opsQueryState, useOpsTabs } from "../staff/opsPresentation";
import { inboxUnreadKey, personalRecipientKey } from "./personalQueryKeys";
import { useOptionalTenant } from "../../lib/tenant";
import { inboxRoute, isInboxLink } from "./inboxLinks";
import { notificationFamilyLabels, familyLabel } from "./notificationFamilies";
import { InboxRowActions } from "./InboxRowActions";
export { inboxUnreadKey } from "./personalQueryKeys";
export { isInboxLink } from "./inboxLinks";

export type InboxRow = {
  id: number; feature: string; event: string; title: string; summary: string; link: string;
  read_at: string | null; created_at: string;
};
export type Page<T> = { count: number; next: string | null; previous: string | null; results: T[] };

const familyIcons: Record<string, IconName> = { hardware_requests: "Wrench", printing: "Settings", events: "Calendar",
  bookings: "Calendar", maintenance: "Wrench", members: "User", payments: "Info", stock: "Wrench",
  certifications: "CheckCircle", devices: "Settings", api_access: "Settings" };

function dateGroup(value: string) {
  const date = new Date(value);
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  if (date >= today) return t`Today`;
  const yesterday = new Date(today);
  yesterday.setDate(yesterday.getDate() - 1);
  if (date >= yesterday) return t`Yesterday`;
  const week = new Date(today);
  week.setDate(week.getDate() - 7);
  return date >= week ? t`Earlier this week` : t`Older`;
}

/** The server decides the page size: a page with a `next` link is full, and the last page's size follows from the count. */
function serverPageSize(data: Page<unknown>, page: number) {
  const length = data.results.length;
  if (data.next || page === 1) return Math.max(1, length);
  return Math.max(1, Math.round((data.count - length) / (page - 1)));
}

export function PersonalInbox({ makerspaceId, makerspaceSlug, member = false, announcement, overflow, snooze = false }: {
  makerspaceId: number; makerspaceSlug?: string; member?: boolean; announcement?: Action; overflow?: Action[]; snooze?: boolean;
}) {
  const families = notificationFamilyLabels();
  const tenant = useOptionalTenant();
  const { slug } = useParams();
  const linkSlug = makerspaceSlug || slug || tenant?.slug || "";
  const client = useQueryClient();
  const send = member ? memberRequest : staffRequest;
  const mode = member ? "member" : "staff";
  const recipient = personalRecipientKey();
  const tabs = useOpsTabs("inbox", [{ key: "unread", label: t`Unread` }, { key: "all", label: t`All` },
    ...(snooze ? [{ key: "archived", label: t`Archived` }] : [])], "all");
  const unread = tabs.active === "unread";
  const archived = snooze && tabs.active === "archived";
  const [pageState, setPage] = useState({ page: 1, tab: tabs.active });
  const page = pageState.tab === tabs.active ? pageState.page : 1;
  useEffect(() => { setPage({ page: 1, tab: tabs.active }); }, [tabs.active]);
  const [feature, setFeature] = useState("");
  const [expanded, setExpanded] = useState<Record<number, boolean>>({});
  const path = `/notifications/inbox/${makerspaceId}`;
  const params = new URLSearchParams({ page: String(page), unread: String(unread) });
  if (feature) params.set("feature", feature);
  if (archived) params.set("archived", "true");
  const rows = useQuery({ queryKey: ["notifications-inbox", makerspaceId, mode, recipient, page, unread, feature, archived],
    queryFn: () => send<Page<InboxRow>>(`${path}?${params}`), refetchInterval: 60_000 });
  // NT1 (decision 248): only the families this person actually receives become filter chips.
  const present = useQuery({ queryKey: ["notifications-inbox-families", makerspaceId, mode, recipient], retry: false,
    queryFn: () => send<{ families: string[] }>(`${path}/families`) });
  const familyKeys = present.data?.families ?? (present.isError ? Object.keys(families) : []);
  const count = useQuery({ queryKey: inboxUnreadKey(makerspaceId, mode),
    queryFn: () => send<{ count: number }>(`${path}/unread-count`), refetchInterval: 60_000 });
  const refresh = () => {
    client.invalidateQueries({ queryKey: ["notifications-inbox", makerspaceId, mode, recipient] });
    client.invalidateQueries({ queryKey: inboxUnreadKey(makerspaceId, mode) });
  };
  const read = useMutation({ mutationFn: (id: number) => send(`${path}/${id}/read`, { method: "POST" }), onSuccess: refresh });
  const readAll = useMutation({ mutationFn: (family: string) => send(`${path}/read-all${family ? `?${new URLSearchParams({ feature: family })}` : ""}`, { method: "POST" }), onSuccess: refresh });
  const writesPending = read.isPending || readAll.isPending;
  const markRead = (id: number) => { if (!writesPending) read.mutate(id); };
  // Undefined while the count is unknown: no number is shown, and "Mark all read" stays usable (screens-08-r2 F3).
  const unreadCount = count.data?.count;
  // Only the list itself decides the page: a failed unread count or family list never hides rows that loaded.
  const state = opsQueryState({ isLoading: rows.isLoading, error: blockingError(rows),
    refetch: () => Promise.all([rows, count, present].filter(query => query.error).map(query => query.refetch())) }, "notifications");
  let previousGroup = "";
  return <section aria-label={t`Personal notifications`} onClickCapture={tabs.onClickCapture}>
    <ListLayout header={{ title: member ? t`Your inbox` : t`Notifications`, subtitle: t`Activity from your Space Works community.`,
      meta: unreadCount === undefined ? undefined : <span aria-live="polite">{plural(unreadCount, { one: "(# unread)", other: "(# unread)" })}</span>,
      primary: { label: feature ? t`Mark ${ph({ familyLabel: familyLabel(feature, families) })} read` : t`Mark all read`, onClick: () => readAll.mutate(feature), pending: readAll.isPending, pendingLabel: t`Marking read…`,
        disabled: unreadCount === 0 || writesPending, disabledReason: unreadCount === 0 ? t`You're all caught up.` : undefined }, secondary: announcement, overflow }}
      callout={refreshFailedCallout({ data: rows.data, error: rows.error ?? count.error,
        refetch: () => Promise.all([rows, count].filter(query => query.error).map(query => query.refetch())) })}
      tabs={tabs.tabs.map(tab => tab.key === "unread" ? { ...tab, count: unreadCount } : tab)} activeTab={tabs.active}
      filters={{ controls: familyKeys.length > 1 || feature ? <div role="group" aria-label={t`Family`} className="flex flex-wrap gap-2">
        {["", ...familyKeys].map(key => <button key={key || "all"} type="button" aria-pressed={feature === key}
          className={`min-h-11 rounded-full border px-4 text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus ${feature === key ? "border-outline bg-panel text-ink" : "border-line text-muted hover:text-ink"}`}
          onClick={() => { setFeature(key); setPage({ page: 1, tab: tabs.active }); }}>{key ? familyLabel(key, families) : t`All families`}</button>)}
      </div> : undefined }} state={state} isEmpty={rows.data?.results.length === 0}
      // "You're all caught up." is the blocked Mark-read action's visible reason; the empty list does not repeat it.
      empty={{ message: unread ? t`No unread notifications.` : t`No notifications yet. Activity from your space shows up here.` }}
      filtered={Boolean(feature)} filteredEmpty={{ message: t`No notifications in this family. Try another family.`, action: { label: t`Clear filters`, onClick: () => setFeature("") } }}
      body={{ kind: "rows", rows: rows.data?.results.map(row => {
        const link = inboxRoute(row.link, tenant?.mode ?? "central", linkSlug);
        const group = dateGroup(row.created_at);
        const showGroup = previousGroup !== group;
        previousGroup = group;
        return <div key={row.id} className="grid min-w-0 gap-3">{showGroup ? <h2 className="eyebrow mt-3">{group}</h2> : null}
          <div className={row.read_at ? "min-w-0" : "min-w-0 rounded-xl border-l-4 border-accent"}>
            <ListRow title={row.title} identity={{ kind: "icon", icon: familyIcons[row.feature] ?? "Info", tone: "neutral" }}
              onClick={!row.read_at && !writesPending ? () => markRead(row.id) : undefined}
              meta={<><span>{familyLabel(row.feature, families)} · <RelativeTime date={row.created_at} /></span>
                <span className="mt-1 block line-clamp-2 whitespace-pre-wrap [overflow-wrap:anywhere]">{row.summary}</span></>}
              right={<div className="flex flex-wrap items-center gap-2">{!row.read_at ? <StatusPill label={t`Unread`} tone="accent" /> : null}
                {isInboxLink(link) ? <RouteLink className="desk-button" href={link} onClick={() => { if (!row.read_at) markRead(row.id); }}>{t`Open`}</RouteLink> : null}
                {!row.read_at ? <button className="desk-button" disabled={writesPending} onClick={() => markRead(row.id)}>{t`Mark read`}</button> : null}
                {snooze ? <InboxRowActions path={path} id={row.id} member={member} archived={archived} onChanged={refresh} /> : null}</div>} />
            {row.summary ? <div className="mx-4 mb-4">
              <button className="desk-button-ghost" aria-expanded={Boolean(expanded[row.id])}
                onClick={() => { setExpanded(current => ({ ...current, [row.id]: !current[row.id] }));
                  if (!row.read_at) markRead(row.id); }}>
                {expanded[row.id] ? t`Show less` : t`Read message`}</button>
              {expanded[row.id] ? <p className="whitespace-pre-wrap text-sm [overflow-wrap:anywhere]">{row.summary}</p> : null}
            </div> : null}
          </div></div>;
      }) }} pagination={{ page, pageSize: rows.data ? serverPageSize(rows.data, page) : 24, count: rows.data?.count ?? 0, query: rows,
        onChange: next => setPage({ page: next, tab: tabs.active }) }}
      detail={read.error || readAll.error ? <ErrorBlock error={read.error ?? readAll.error} onRetry={writesPending ? undefined : () => {
        if (read.error && read.variables !== undefined) markRead(read.variables);
        else if (readAll.variables !== undefined) readAll.mutate(readAll.variables);
      }} /> : undefined} />
  </section>;
}
