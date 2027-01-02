import { ph, t } from "@lingui/core/macro";
import { notificationEventLabel } from "../notifications/notificationEventLabels";
import { formatNumber } from "../../lib/format";

export type MoneyNoticeOptions = Record<string, { offsets?: number[]; digest?: boolean }>;
const reminders: Record<string, number[]> = {
  "reimbursement.award_reminder": [-86400], "reimbursement.claim_reminder": [-604800, -86400],
  "event_payout.details_reminder": [86400, 604800],
};
const queues = ["reimbursement.queue", "reimbursement.claim_submitted", "reimbursement.claim_appealed", "event_payout.payee_review_required"];

export function MoneyNoticeTiming({ value, onChange, allowed }: { value: MoneyNoticeOptions; onChange: (next: MoneyNoticeOptions) => void; allowed?: string[] }) {
  return <fieldset className="grid gap-3 @lg:col-span-3">
    <legend>{t`Reimbursement reminders and review queues`}</legend>
    <p className="text-sm text-muted">{t`Choose up to four reminders, from one hour to thirty days. Deadline reminders run before the deadline; payee-details reminders run after the payout is created. Empty choices turn off that reminder.`}</p>
    {Object.entries(reminders).filter(([key]) => !allowed || allowed.includes(key)).map(([event, defaults]) => {
      const offsets = value[event]?.offsets ?? defaults;
      const sign = event === "event_payout.details_reminder" ? 1 : -1;
      const hours = [...new Set([1, 12, 24, 72, 168, 336, 720, ...offsets.map(offset => Math.abs(offset) / 3600)])].sort((a, b) => a - b);
      return <fieldset key={event} className="rounded-lg border border-line p-3">
        <legend className="text-sm">{notificationEventLabel(event)}</legend>
        <div className="flex flex-wrap gap-3">{hours.map(hour => <label key={hour} className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" checked={offsets.includes(Math.round(sign * hour * 3600))}
            disabled={offsets.length >= 4 && !offsets.includes(Math.round(sign * hour * 3600))} onChange={change => onChange({ ...value,
              [event]: { offsets: change.target.checked ? [...offsets, Math.round(sign * hour * 3600)]
                : offsets.filter(offset => offset !== Math.round(sign * hour * 3600)) } })} />{t`${ph({ hour: formatNumber(hour) })} hours`}
        </label>)}</div>
      </fieldset>;
    })}
    <p className="text-sm text-muted">{t`Queue digests need the digest feature and an email-only personal channel selection. Other selections receive immediate notices.`}</p>
    {queues.filter(key => !allowed || allowed.includes(key)).map(event => <label key={event} className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" checked={value[event]?.digest ?? false} onChange={change => onChange({ ...value,
        [event]: { digest: change.target.checked } })} />{notificationEventLabel(event)}
    </label>)}
  </fieldset>;
}
