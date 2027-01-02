import { ph, t } from "@lingui/core/macro";
import { consoleSessionHref } from "../../../lib/api/sessionContext";
import type { ReactNode } from "react";
import { ListRow, RelativeTime, ErrorBlock, type Action } from "../../../components/ui";
import type { DashboardLayoutProps } from "../../../components/layouts/DashboardLayout";
import { usePaginatedQuery, type Paginated } from "../../../lib/usePaginatedQuery";
import { staffTabPath } from "../staffTabs";
import { useStaffGet, type Makerspace } from "./shared";
import type { HardwareRequest } from "./Queues";
import type { AuditLog, AuditTargetLink } from "../../../generated/api";
import { RouteLink } from "../../../components/ui/RouteLink";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

/** Mirrors `UNRECOGNIZED_LABEL` in backend/apps/audit/presentation_catalog.py. */
const UNRECOGNIZED_AUDIT_LABEL = "Unrecognized audit action";

type Routing = { makerspace: Makerspace; guestOnly: boolean; singleTenantLocked: boolean };
type AuditEntry = { id: number; actor_display: string | null; action_label: string; created_at: string; target_link: AuditTargetLink | null } & Pick<AuditLog, "actor_not_carried">;

// Callbacks fill layout slots while mounting each privileged query only after its gate passes.
export function DashboardActivity({ makerspace, guestOnly, singleTenantLocked, children }: Routing & {
  children: (rail?: DashboardLayoutProps["rail"], sections?: DashboardLayoutProps["main"]) => ReactNode;
}) {
  const query = `makerspace=${makerspace.id}`;
  const activity = useStaffGet<Paginated<AuditEntry>>(["audit", query], `/admin/audit-logs?${query}`);
  const all: Action = { label: t`See all activity →`, href: consoleSessionHref(staffTabPath("audit", guestOnly, makerspace.slug, singleTenantLocked)) };
  // The backend withholds actions its presentation catalogue does not describe; a dashboard rail
  // full of "Unrecognized audit action" says nothing, so only described activity is shown here
  // (the Audit log page still lists every row).
  const readable = (activity.data?.results ?? []).filter(row => row.action_label !== UNRECOGNIZED_AUDIT_LABEL);
  if (activity.isLoading || activity.error || !readable.length) return children(undefined, [{
    title: t`Recent activity`, action: all, isEmpty: activity.isSuccess && !readable.length,
    empty: { message: t`No activity yet. New handovers and updates will appear here.` },
    content: activity.error ? <ErrorBlock error={activity.error} resource={t`recent activity`} onRetry={isRetryable(activity.error) ? () => { void activity.refetch(); } : undefined} />
      : <LogoLoader label={t`Loading recent activity`} size={48} className="min-h-24 py-3" />,
  }]);
  return children({ title: t`Recent activity`, seeAll: all,
    items: readable.slice(0, 8).map(row => ({ key: String(row.id), actor: row.actor_display || (row.actor_not_carried ? t`Name not carried over by the move` : "Space Works"),
      date: row.created_at, children: row.target_link?.path.startsWith("/") && !row.target_link.path.startsWith("//")
        ? <RouteLink className="inline-flex min-h-11 items-center underline focus-visible:outline-2 focus-visible:outline-focus" href={row.target_link.path}>{row.action_label}</RouteLink>
        : row.action_label })),
  });
}

export function DashboardDueBack({ makerspace, guestOnly, singleTenantLocked, children }: Routing & {
  children: (sections: DashboardLayoutProps["main"]) => ReactNode;
}) {
  // screens-02a F6: each group is asked for on its own, so a page full of overdue loans cannot hide the ones due soon.
  const group = (filter: string) => ({ key: ["active", makerspace.id], page: 1, pageSize: 5, ordering: "return_due_at",
    path: `/admin/makerspace/${makerspace.id}/active-loans?${filter}` });
  const late = usePaginatedQuery<HardwareRequest>(group("overdue=true"));
  const today = usePaginatedQuery<HardwareRequest>(group("due=today"));
  const later = usePaginatedQuery<HardwareRequest>(group("due=soon"));
  const loans = [late, today, later];
  const overdue = late.results;
  const soon = [...today.results, ...later.results].slice(0, 5);
  const error = loans.find(query => query.error)?.error;
  const href = consoleSessionHref(`${staffTabPath("requests", guestOnly, makerspace.slug, singleTenantLocked)}?queue=active&ordering=return_due_at`);
  const rows = (items: HardwareRequest[]) => <div className="grid gap-3">{items.map(row => <ListRow key={row.id}
    title={row.requester_display || row.requester_username} identity={{ kind: "date", date: row.return_due_at! }}
    href={`${href}&id=${row.id}`} meta={`${t`Request #${ph({ id: row.id })}`} · ${row.items.map(item => `${item.product_name} × ${item.issued_quantity}`).join(", ")}`}
    right={<RelativeTime date={row.return_due_at!} />} />)}</div>;
  if (error || loans.some(query => query.isLoading)) return children([{ title: t`Due back`, empty: { message: t`Nothing is due in the next 3 days.` },
    content: error ? <ErrorBlock error={error} resource={t`due loans`} onRetry={isRetryable(error) ? () => { loans.forEach(query => { if (query.error) void query.refetch(); }); } : undefined} />
      : <LogoLoader label={t`Loading due loans`} size={48} className="min-h-24 py-3" /> }]);
  return children([
    ...(overdue.length ? [{ title: t`Overdue`, action: { label: t`See all →`, href }, content: rows(overdue), empty: { message: t`No overdue loans.` } }] : []),
    { title: t`Due within 3 days`, action: { label: t`See all →`, href }, content: rows(soon), isEmpty: !soon.length,
      empty: { message: t`Nothing is due in the next 3 days.` } },
  ]);
}
