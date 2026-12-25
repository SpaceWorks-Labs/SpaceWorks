import { ph, t } from "@lingui/core/macro";
import { useContext, type ReactNode } from "react";

import { ListRow, StatusPill } from "../../../components/ui";
import { formatDate } from "../../../lib/format";
import { passLastDay } from "../../guestPasses/labels";
import { openLinks, RelatedLinks } from "../crossLinks/RelatedLinks";
import { useCrossLink } from "../crossLinks/staffHref";
import { useSubjectIncidents } from "../crossLinks/subjectIncidents";
import { opsStatusLabel } from "../opsPresentation";
import { StaffListContext } from "../StaffListContext";
import { useEventGuestPasses, useEventLoans } from "./eventLinksApi";
import { isRetryable } from "../../../lib/api/errors";

/**
 * EB9-EB11: an event's incidents, loans and guest passes from inside the event. Loans and passes
 * are read-only here (decision 242(g)); the equipment desk stays the place to issue and return,
 * so the loan list is shown only to someone who does not already see that desk.
 */
export function EventCrossLinks({ makerspaceId, eventId }: { makerspaceId: number; eventId: number }) {
  const link = useCrossLink();
  const { actions, isSuperadmin, makerspace } = useContext(StaffListContext);
  const modules = makerspace?.enabled_modules ?? [];
  const hasDesk = Boolean(isSuperadmin || actions?.includes("issue_request"));
  const incidents = useSubjectIncidents(makerspaceId, "event", eventId);
  const loans = useEventLoans(eventId, !hasDesk && modules.includes("request_workflow"));
  const passes = useEventGuestPasses(eventId, (makerspace?.enabled_features ?? []).includes("membership.guest_passes"));
  const links = openLinks([
    ...(!incidents.hidden ? [{ key: "incidents", label: t`Incidents`, helper: t`Reported at this event`, count: incidents.count, href: link("incidents", { event: eventId }) }] : []),
  ]);
  const showLoans = !hasDesk && !loans.hidden && loans.query.isFetched;
  const showPasses = !passes.hidden && passes.query.isFetched;
  if (!links.length && !showLoans && !showPasses) return null;
  return <div className="grid min-w-0 gap-6">
    {links.length ? <RelatedLinks links={links} /> : null}
    {showLoans ? <ReadOnlyList title={t`Loans for this event`} error={loans.query.error} onRetry={isRetryable(loans.query.error) ? () => { void loans.query.refetch(); } : undefined}
      empty={t`No loans are linked to this event.`} count={loans.count}>
      {loans.rows.map(row => <ListRow key={row.request_id} title={row.items.map(item => {
        const quantity = row.status === "accepted" ? item.accepted
          : ["issued", "partially_returned"].includes(row.status) ? item.outstanding : undefined;
        return quantity === undefined ? item.product_name : t`${ph({ productName: item.product_name })} ×${quantity}`;
      }).join(", ") || t`Loan #${ph({ requestId: row.request_id })}`}
        meta={[row.holder, row.due_at ? t`Due ${ph({ dueAt: formatDate(row.due_at, { dateStyle: "medium", timeZone: makerspace?.timezone }) })}` : ""].filter(Boolean).join(" · ")}
        right={<StatusPill tone={["issued", "partially_returned"].includes(row.status) ? "accent" : "neutral"} label={opsStatusLabel(row.status)} />} />)}
    </ReadOnlyList> : null}
    {showPasses ? <ReadOnlyList title={t`Guest passes for this event`} error={passes.query.error} onRetry={isRetryable(passes.query.error) ? () => { void passes.query.refetch(); } : undefined}
      empty={t`No guest passes were issued for this event.`} count={passes.count}>
      {passes.rows.map(row => <ListRow key={row.id} title={row.holder || t`Guest`}
        meta={row.valid_until ? t`Until ${ph({ validUntil: passLastDay(row.valid_until, makerspace?.timezone) })}` : undefined}
        right={<StatusPill tone={row.status === "active" ? "success" : "neutral"} label={opsStatusLabel(row.status)} />} />)}
    </ReadOnlyList> : null}
  </div>;
}

function ReadOnlyList({ title, count, empty, error, onRetry, children }: {
  title: string; count: number; empty: string; error: Error | null; onRetry?: () => void; children: ReactNode;
}) {
  return <section className="grid min-w-0 gap-2" aria-label={title}>
    <h3 className="title-section">{title} <span className="tabular-nums text-muted">({count})</span></h3>
    {error ? <div role="alert" className="flex flex-wrap items-center gap-3 text-sm text-danger"><p>{onRetry ? t`Couldn't load this list.` : error.message}</p>
      {onRetry ? <button type="button" className="desk-button" onClick={onRetry}>{t`Retry`}</button> : null}</div>
      : count ? <div className="grid gap-2">{children}</div> : <p className="text-sm text-muted">{empty}</p>}
  </section>;
}
