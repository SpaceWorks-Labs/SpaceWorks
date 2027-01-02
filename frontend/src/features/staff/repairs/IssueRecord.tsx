import { formatCalendarDate, formatDateTime } from "../../../lib/format";
import { formatMoney } from "../../../lib/money";
import { ph, t } from "@lingui/core/macro";
import { KeyValueCard, StatusPill } from "../../../components/ui";
import { CHANNEL_LABELS, type Channel } from "../technicians/techniciansApi";
import { useCrossLink } from "../crossLinks/staffHref";
import type { IssueDetail } from "./repairsApi";

const when = (iso: string | null) => iso ? formatDateTime(iso) : "";
// A function so each render reads the active locale; a module-level `t` keeps the first one (UX-B P2).
const eventLabels = (): Record<string, string> => ({
  reported: t`Reported`, triaged: t`Triaged`, rejected: t`Rejected`, assigned: t`Assigned`, unassigned: t`Assignee removed`,
  dispatched: t`Sent to technician`, visit: t`Visit`, started: t`Work started`, remark: t`Remark`, parts_used: t`Part used`,
  parts_needed: t`Part needed`, quote: t`Quote`, quote_approved: t`Quote approved`, quote_declined: t`Quote declined`,
  payout: t`Payout recorded`, fixed: t`Fixed`, closed: t`Closed`, service_state: t`Service state`,
});

/** The moment the repair ended, and who heard of it. */
function toldAt(issue: IssueDetail, at: string) {
  if (!issue.reporter_notified_at) return when(at);
  return issue.told_on_close === "borrower" ? t`${ph({ when: when(at) })} · borrower told` : t`${ph({ when: when(at) })} · reporter told`;
}

const STUCK_MS = 3_600_000;

/** What staff should do about a message that is not settled (decision 2257). */
function sendAdvice(row: IssueDetail["dispatches"][number]) {
  if (row.status === "sending" || row.failure_code === "email_pending") {
    return t({ id: "staff.repairs.send.unconfirmed_advice", message: "The message may have arrived. Ask the technician before you send it again." });
  }
  if (row.status === "queued" && Date.now() - Date.parse(row.sent_at) > STUCK_MS) {
    return row.channel === "email"
      ? t({ id: "staff.repairs.send.stuck_email", message: "This has waited for more than an hour. The email log shows what holds it back." })
      : t({ id: "staff.repairs.send.stuck", message: "This has waited for more than an hour. Nothing has left yet." });
  }
  if (row.failure_code === "not_sent") return t({ id: "staff.repairs.send.not_sent", message: "It never left. You can send it again." });
  return "";
}

/** Why a message failed (`apps/maintenance/repairs/channels.py`, `dispatch.py`); "" when the code says nothing useful. */
function failureReason(code: string) {
  if (/^(telegram|whatsapp|sms)_off$/.test(code)) return t`this channel is switched off for the space`;
  if (/^(telegram|whatsapp|sms)_unconfigured$/.test(code)) return t`this channel is not set up`;
  switch (code) {
    case "whatsapp_template_missing": return t`no WhatsApp template is chosen for this message`;
    case "template_rejected": case "invalid_template_parameters": return t`WhatsApp refused the message template`;
    case "email_not_sent": return t`the email could not be sent`;
    case "connection_failed": return t`the message service could not be reached`;
    case "issue_not_open": return t`the repair was no longer open`;
    case "consent_withdrawn": return t`the technician can no longer be reached this way`;
    case "sender_not_allowed": return t`the sender no longer manages this repair`;
    default: return "";
  }
}

/** Only a real failure is red: a message still on its way, or one with no answer yet, says so. */
function sendStatus(row: IssueDetail["dispatches"][number]) {
  if (row.status === "delivered") return { tone: "success" as const, label: t`Sent` };
  if (row.status === "queued" && sendAdvice(row)) return { tone: "warn" as const, label: t({ id: "staff.repairs.send.stuck_label", message: "Stuck" }) };
  if (row.status === "queued") return { tone: "warn" as const, label: t({ id: "staff.repairs.send.waiting", message: "Waiting to be sent" }) };
  // "email_pending" is on rows written before a waiting message had its own state.
  if (row.status === "sending" || row.failure_code === "email_pending") {
    return { tone: "warn" as const, label: t({ id: "staff.repairs.send.unconfirmed", message: "Not confirmed" }) };
  }
  const reason = failureReason(row.failure_code);
  return { tone: "danger" as const, label: reason ? t`Failed: ${reason}` : t`Failed` };
}

/** The issue's record: the report, photos, who works it, the quote, parts, sends and the full history. */
export function IssueRecord({ issue }: { issue: IssueDetail }) {
  // A18: the work order and the machine open in Machines when this person can open that tab.
  const link = useCrossLink();
  const orderHref = issue.work_order_id ? link("machines", { view: "work-orders", work_order: issue.work_order_id }) : undefined;
  const machineHref = issue.subject_type === "machine" ? link("machines", { machine: issue.subject_id }) : undefined;
  return <>
    <section className="grid gap-2" aria-label={t`Report`}>
      <p className="whitespace-pre-wrap break-words">{issue.description || t`No details given.`}</p>
      {issue.viewer_role === "manager" && issue.reporter_email
        ? <p className="text-sm text-muted">{t`Reporter's email: ${ph({ reporterEmail: issue.reporter_email })}`}</p> : null}
    </section>
    {issue.photos.length ? <section aria-label={t`Photos`} className="flex flex-wrap gap-3">
      {issue.photos.map(photo => photo.url ? <a key={photo.id} href={photo.url} target="_blank" rel="noreferrer">
        <img src={photo.url} alt={photo.stage === "reported" ? t`Photo taken with the report` : photo.stage === "fixed" ? t`Photo taken with the fix` : t`Photo taken during the work`}
          loading="lazy" className="h-24 w-24 rounded-xl border border-line object-cover" /></a> : null)}
    </section> : null}
    <KeyValueCard title={t`Record`} items={[
      { label: t`Working on it`, value: issue.assignees.map(row => row.name).join(", ") || t`Nobody yet` },
      ...(issue.quote_amount ? [{ label: t`Quote`, value: `${formatMoney(issue.quote_amount, issue.quote_currency)}${issue.quote_note ? ` · ${issue.quote_note}` : ""}` }] : []),
      ...(issue.payout_entry_id ? [{ label: t`Payout`, value: t`Ledger entry #${ph({ entryId: issue.payout_entry_id })}` }] : []),
      ...(issue.resolution ? [{ label: issue.state === "rejected" ? t`Reason` : t`Fix`, value: issue.resolution }] : []),
      ...(issue.state === "rejected" && issue.closed_at ? [{ label: t`Rejected`, value: toldAt(issue, issue.closed_at) }] : []),
      ...(machineHref ? [{ label: t`Machine`, value: <a className="text-accent-ink underline underline-offset-4" href={machineHref}>{issue.subject_label}</a> }] : []),
      ...(issue.work_order_id ? [{ label: t`Work order`, value: orderHref
        ? <a className="text-accent-ink underline underline-offset-4" href={orderHref}>{t`Open work order ${ph({ workOrderId: issue.work_order_id })}`}</a> : t`Work order ${ph({ workOrderId: issue.work_order_id })}` }] : []),
      { label: t`Reported`, value: when(issue.created_at) },
      ...(issue.fixed_at ? [{ label: t`Fixed`, value: toldAt(issue, issue.fixed_at) }] : []),
    ]} />
    {issue.parts.length ? <section aria-label={t`Parts`} className="grid gap-1">
      <h2 className="title-section">{t`Parts`}</h2>
      {issue.parts.map(part => <p key={part.id} className="text-sm">{part.quantity} × {part.name}
        <span className="text-muted"> · {part.kind === "used" ? t`used from stock` : part.to_buy_item_id ? t`on To-Buy` : t`needed`}</span></p>)}
    </section> : null}
    {issue.dispatches.length ? <section aria-label={t`Sent to technicians`} className="grid gap-2">
      <h2 className="title-section">{t`Sent to technicians`}</h2>
      {issue.dispatches.map(row => <p key={row.id} className="flex flex-wrap items-center gap-2 text-sm">
        <span>{row.contact_name} · {CHANNEL_LABELS()[row.channel as Channel] ?? row.channel} · {when(row.sent_at)}</span>
        <StatusPill {...sendStatus(row)} />
        {sendAdvice(row) ? <span className="basis-full text-muted">{sendAdvice(row)}</span> : null}
      </p>)}
    </section> : null}
    <section aria-label={t`History`} className="grid gap-2">
      <h2 className="title-section">{t`History`}</h2>
      <ol className="grid gap-2">
        {issue.events.map(event => <li key={event.id} className="rounded-xl border border-line bg-panel p-3 text-sm">
          <p className="font-semibold">{eventLabels()[event.kind] ?? event.kind}
            <span className="font-normal text-muted"> · {event.actor_name && event.contact_name ? t`${ph({ actorName: event.actor_name })} for ${ph({ contactName: event.contact_name })}` : event.actor_name || event.contact_name} · <time dateTime={event.created_at}>{when(event.created_at)}</time></span></p>
          {event.occurred_on ? <p className="text-muted">{t`Visit on ${ph({ occurredOn: formatCalendarDate(event.occurred_on) })}`}</p> : null}
          {event.amount ? <p>{formatMoney(event.amount, event.currency)}</p> : null}
          {event.note ? <p className="whitespace-pre-wrap break-words">{event.note}</p> : null}
        </li>)}
      </ol>
    </section>
  </>;
}
