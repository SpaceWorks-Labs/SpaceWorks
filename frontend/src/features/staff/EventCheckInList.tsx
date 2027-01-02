import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { EmptyState, ErrorBlock, ListRow, Pagination, RelativeTime } from "../../components/ui";
import { useEventCheckIns, type EventCheckInRow } from "./eventPartnersApi";
import { LogoLoader } from "../../components/LogoLoader";
import { isRetryable } from "../../lib/api/errors";
import { useStepBackPage } from "../../lib/useStepBackPage";

const sourceLabel = (): Record<EventCheckInRow["source"], string> => ({
  qr: t`QR scan`, manual: t`Manual`, offline: t`Offline sync`, station: t`Venue station`, legacy: t`Earlier record`,
});
const PAGE_SIZE = 24;

/** Who has checked in, newest first. Refreshes after every scan and on an interval for other doors. */
export function EventCheckInList({ eventId, visible = true }: { eventId: number; visible?: boolean }) {
  const [page, setPage] = useState(1);
  const rows = useEventCheckIns(eventId, page, visible);
  useStepBackPage(rows, page, setPage);
  if (!visible) return null;
  return <section aria-labelledby="event-checked-in-title" className="grid min-w-0 content-start gap-3">
    <h4 id="event-checked-in-title" className="title-section mt-3">{t`Checked in${ph({ checkedInCount: rows.data ? ` (${rows.data.count})` : "" })}`}</h4>
    {rows.isLoading ? <LogoLoader size={48} className="min-h-20 py-3" /> : null}
    {rows.error ? <ErrorBlock error={rows.error} resource={t`the check-in list`} onRetry={isRetryable(rows.error) ? () => void rows.refetch() : undefined} /> : null}
    {rows.data && !rows.data.count ? <EmptyState message={t`No one has checked in yet. Scanned attendees appear here.`} /> : null}
    {rows.data?.results.length ? <ul className="grid gap-2" aria-label={t`Checked-in attendees`}>
      {rows.data.results.map((row) => <li key={row.registration_id}>
        <ListRow title={row.attendee_name} identity={{ kind: "avatar", name: row.attendee_name, seed: String(row.registration_id) }}
          meta={[row.ticket_type, sourceLabel()[row.source], row.checked_in_by ? t`by ${ph({ checkedInBy: row.checked_in_by })}` : null].filter(Boolean).join(" · ")}
          right={row.attended_at ? <span className="text-sm text-muted"><RelativeTime date={row.attended_at} exact /></span> : null} />
      </li>)}
    </ul> : null}
    {rows.data ? <Pagination page={page} totalPages={Math.ceil(rows.data.count / PAGE_SIZE)} count={rows.data.count} pageSize={PAGE_SIZE} onChange={setPage} /> : null}
  </section>;
}
