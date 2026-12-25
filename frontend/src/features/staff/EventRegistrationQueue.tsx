import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ConfirmDialog, ErrorBlock, ListRow, Pagination, SegmentedControl, StatusBadge } from "../../components/ui";
import { QueryContent } from "../../components/layouts/LayoutFrame";
import { staffRequest } from "../../lib/api";
import { consoleSessionHref } from "../../lib/api/sessionContext";
import { formatEventDateTime } from "../events/formatEventDateTime";
import type { Paginated } from "../../lib/usePaginatedQuery";
import { invalidateRegistrationViews, registrationQueueKey } from "./eventsRegistrationApi";
export { registrationQueueKey } from "./eventsRegistrationApi";
import { opsQueryState, opsStatusLabel } from "./opsPresentation";

export type QueueRow = {
  id: number; status: "pending_approval" | "waitlisted"; created_at: string; name: string;
  event: { id: number; title: string; starts_at: string; timezone_name?: string; capacity: number };
};
export type RegistrationQueueFilter = "all" | QueueRow["status"];
type Decision = "approve" | "promote" | "reject";



/**
 * Registrations waiting on staff across the upcoming events this person may manage registrations for
 * (or one event with `eventId`). Reusable outside the events page (the cross-domain Requests hub).
 */
export function useRegistrationQueue({ makerspaceId, filter = "all", page = 1, eventId }: {
  makerspaceId: number; filter?: RegistrationQueueFilter; page?: number; eventId?: number;
}) {
  const query = new URLSearchParams({ page: String(page), ...(filter === "all" ? {} : { status: filter }), ...(eventId ? { event: String(eventId) } : {}) });
  return useQuery({
    queryKey: [...registrationQueueKey(makerspaceId), filter, page, eventId ?? null],
    queryFn: () => staffRequest<Paginated<QueueRow>>(`/admin/makerspace/${makerspaceId}/event-registration-queue?${query}`),
  });
}

/** Stable link to one event's registrations in the staff console. */
export const eventRegistrationsHref = (eventId: number) => consoleSessionHref(`/admin/events?event=${eventId}&eventTab=registrations`);

/** Approve, give a place, or turn down; uses the same per-registration routes as the event roster. */
export function useRegistrationDecision(makerspaceId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ row, decision }: { row: QueueRow; decision: Decision }) =>
      staffRequest(`/admin/event-registrations/${row.id}/${decision}/`, { method: "POST", body: JSON.stringify({}) }),
    onSuccess: (_data, { row }) => invalidateRegistrationViews(client, makerspaceId, row.event.id),
  });
}

export function EventRegistrationQueue({ makerspaceId, onOpenEvent }: { makerspaceId: number; onOpenEvent: (eventId: number) => void }) {
  const [filter, setFilter] = useState<RegistrationQueueFilter>("all");
  const [page, setPage] = useState(1);
  const [rejecting, setRejecting] = useState<QueueRow | null>(null);
  const queue = useRegistrationQueue({ makerspaceId, filter, page });
  const action = useRegistrationDecision(makerspaceId);
  const data = queue.data;
  const rejectingName = rejecting?.name || t`This person`;
  return <section aria-labelledby="event-queue-title" className="grid gap-4">
    <div className="flex flex-wrap items-end justify-between gap-3">
      <div className="min-w-0">
        <h2 id="event-queue-title" className="title-panel">{t`Waiting on you`}{data ? <span className="tabular-nums"> ({data.count})</span> : null}</h2>
        <p className="mt-1 text-sm text-muted">{t`Registrations to approve and waitlisted places to fill, across your upcoming events. People are told either way.`}</p>
      </div>
      <SegmentedControl label={t`Waiting status`} value={filter} onChange={value => { setFilter(value as RegistrationQueueFilter); setPage(1); }}
        options={[{ value: "all", label: t`All` }, { value: "pending_approval", label: t`To approve` }, { value: "waitlisted", label: t`Waitlist` }]} />
    </div>
    {action.error ? <ErrorBlock error={action.error} /> : null}
    <QueryContent state={opsQueryState(queue, t`waiting registrations`)} isEmpty={data?.results.length === 0}
      empty={{ message: filter === "waitlisted" ? t`No one is on a waitlist.` : filter === "pending_approval"
        ? t`No registrations to approve.` : t`Nothing is waiting. New registrations that need you appear here.` }}>
      <ul className="grid gap-3">{data?.results.map(row => {
        const busy = action.isPending && action.variables?.row.id === row.id;
        const decision: Decision = row.status === "waitlisted" ? "promote" : "approve";
        const who = row.name || t`Unnamed registration`;
        return <li key={row.id}><ListRow title={row.name || t`Unnamed registration`} identity={{ kind: "date", date: row.event.starts_at, timeZone: row.event.timezone_name }}
          meta={<><span className="block font-medium text-ink">{row.event.title}</span>
            <span className="block">{t`Event ${ph({ when: formatEventDateTime(row.event.starts_at, row.event.timezone_name) })} · registered ${ph({ createdAt: formatEventDateTime(row.created_at, row.event.timezone_name) })}`}</span></>}
          right={<div className="flex flex-wrap items-center justify-end gap-2">
            <StatusBadge domain="event" status={row.status} label={opsStatusLabel(row.status)} />
            <button type="button" className="desk-button-brand min-h-11" disabled={busy}
              aria-label={busy ? undefined : decision === "promote" ? t`Give a place to ${who}` : t`Approve ${who}`} onClick={() => action.mutate({ row, decision })}>
              {decision === "promote" ? busy ? t`Giving a place…` : t`Give a place` : busy ? t`Approving…` : t`Approve`}</button>
            {row.status === "pending_approval" ? <button type="button" className="desk-button-ghost min-h-11" disabled={busy} aria-label={t`Turn down ${who}`} onClick={() => setRejecting(row)}>{t`Turn down`}</button> : null}
            <button type="button" className="desk-button-ghost min-h-11" aria-label={t`Open event ${ph({ title: row.event.title })}`} onClick={() => onOpenEvent(row.event.id)}>{t`Open event`}</button>
          </div>} /></li>;
      })}</ul>
      {data && data.count > 24 ? <Pagination page={page} pageSize={24} count={data.count} totalPages={Math.ceil(data.count / 24)} onChange={setPage} /> : null}
    </QueryContent>
    <ConfirmDialog open={rejecting !== null} tone="danger" title={t`Turn down registration`}
      message={rejecting ? t`${rejectingName} will be told their registration for ${ph({ title: rejecting.event.title })} was not approved.` : ""}
      confirmLabel={t`Turn down`} pending={action.isPending} onCancel={() => setRejecting(null)}
      onConfirm={() => { if (rejecting) action.mutate({ row: rejecting, decision: "reject" }, { onSettled: () => setRejecting(null) }); }} />
  </section>;
}
