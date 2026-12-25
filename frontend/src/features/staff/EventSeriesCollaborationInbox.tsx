import { isRetryable } from "../../lib/api/errors";
import { QueryErrors } from "../../components/ui/QueryErrors";
import { ActionControl } from "../../components/ui";
import { formatEventDateTime } from "../events/formatEventDateTime";
import { ph, t } from "@lingui/core/macro";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { staffRequest } from "../../lib/api";
import { eventErrorText } from "./eventUi";
import { organizedEventKeys } from "./organizedEventsApi";

type SeriesInvitation = {
  id: number;
  series_id: number;
  series_title: string;
  host_name: string;
  host_slug: string;
  status: "invited" | "accepted" | "declined";
  next_occurrence_at: string | null;
  /** That occurrence's own zone (screens-01a-r4 F2). */
  timezone_name?: string | null;
};

const FOCUS = "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus";
const inboxKey = (makerspaceId: number) => [
  "events", makerspaceId, "series-collaboration-inbox",
] as const;

export function useSeriesCollaborationInbox(makerspaceId: number) {
  return useQuery({
    queryKey: inboxKey(makerspaceId),
    queryFn: () => staffRequest<SeriesInvitation[]>(
      `/admin/makerspaces/${makerspaceId}/event-series-collaborations/`,
    ),
  });
}

export function EventSeriesCollaborationInbox({ makerspaceId }: { makerspaceId: number }) {
  const client = useQueryClient();
  const inbox = useSeriesCollaborationInbox(makerspaceId);
  const respond = useMutation({
    mutationFn: ({ id, accept }: { id: number; accept: boolean }) =>
      staffRequest(`/admin/event-series-collaborations/${id}/respond/`, {
        method: "POST", body: JSON.stringify({ accept }),
      }),
    onSuccess: () => Promise.all([
      client.invalidateQueries({ queryKey: inboxKey(makerspaceId) }),
      client.invalidateQueries({ queryKey: organizedEventKeys.all }),
      client.invalidateQueries({ queryKey: ["member"] }),
    ]),
  });
  const rows = inbox.data ?? [];
  if (inbox.error && isRetryable(inbox.error)) return <QueryErrors queries={[inbox]} />;
  if (!rows.length) return null;

  return <section className="mb-5 rounded-xl border border-line bg-bg p-4" aria-labelledby="series-collaboration-inbox-title">
    <h3 id="series-collaboration-inbox-title" className="mb-1 font-semibold text-ink">{t`Recurring-series invitations`}</h3>
    <p className="mb-3 text-sm text-muted">{t`Accept once to make every current and future occurrence available to your members.`}</p>
    <ul className="space-y-3 text-sm">{rows.map((row) => <li key={row.id} className="flex flex-wrap items-center justify-between gap-2">
      <span><span className="font-medium text-ink">{row.series_title}</span><span className="block text-muted">{t`Hosted by ${ph({ hostName: row.host_name })}`}{row.next_occurrence_at ? t` · Next ${ph({ nextOccurrenceAt: formatEventDateTime(row.next_occurrence_at, row.timezone_name || undefined) })}` : ""}</span></span>
      {row.status === "invited" ? <span className="flex flex-wrap gap-2"><button type="button" className={`desk-button-primary ${FOCUS}`} disabled={respond.isPending} aria-label={t`Accept ${ph({ eventTitle: row.series_title })}`} onClick={() => respond.mutate({ id: row.id, accept: true })}>{t`Accept`}</button><button type="button" className={`desk-button ${FOCUS}`} disabled={respond.isPending} aria-label={t`Decline ${ph({ eventTitle: row.series_title })}`} onClick={() => respond.mutate({ id: row.id, accept: false })}>{t`Decline`}</button></span> : row.status === "accepted" ? <span className="flex flex-wrap items-center gap-2">
        <span className="text-muted">{t`Accepted`}</span>
        {/* r2 F7: a series partner can leave as well as join; the host's event managers are told. */}
        <ActionControl action={{ label: t`Stop collaborating`, tone: "danger", disabled: respond.isPending,
          confirm: { title: t`Stop co-hosting ${ph({ seriesTitle: row.series_title })}?`,
            message: t`Your members can no longer register for this series through the partnership. ${ph({ hostName: row.host_name })} is told. Registrations already made stay with the host.`,
            confirmLabel: t`Stop collaborating` },
          onClick: () => respond.mutate({ id: row.id, accept: false }) }} />
      </span> : <span className="text-muted">{t`Declined`}</span>}
    </li>)}</ul>
    {respond.error ? <p className="mt-2 text-sm text-danger" role="alert">{eventErrorText(respond.error)}</p> : null}
  </section>;
}
