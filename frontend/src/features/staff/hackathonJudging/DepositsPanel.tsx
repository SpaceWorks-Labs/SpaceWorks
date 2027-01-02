import { LogoLoader } from "../../../components/LogoLoader";
import { useEventDateTime } from '../../events/EventTimeInput';
import { ph, t } from "@lingui/core/macro";
import { ConfirmDialog, ErrorBlock, StatusPill } from '../../../components/ui';
import { useState } from 'react';
import { paymentStatusLabel } from '../paymentsApi';
import type { DepositRow } from '../../../generated/api';
import { useDeposits } from './hackmoneyApi';
import { useProgrammeOptions } from './l21bApi';
import { personName, type NamedDeposit } from './people';
import type { Scope } from './types';
import { formatMoney } from '../../../lib/money';
import { isRetryable } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";

const OUTCOMES = (): Record<DepositRow['outcome'], [string, 'success' | 'warn' | 'neutral']> => ({
  return: [t`Refund case`, 'success'], void: [t`Not owed`, 'neutral'], keep: [t`Kept (no-show)`, 'warn'], none: [t`Already decided`, 'neutral'],
});

/** G10: preview and approve the one deposit settlement batch. Money still moves only through the refund-case queue. */
export function DepositsPanel({ scope }: { scope: Scope }) {
  const { summary, settle } = useDeposits(scope, true);
  // Approving settles the whole batch once; it is confirmed first (brief E: an irreversible step says so).
  const dateTime = useEventDateTime();
  const [confirming, setConfirming] = useState(false);
  const options = useProgrammeOptions(scope).query.data;
  if (summary.isLoading) return <LogoLoader label={t`Loading deposits…`} />;
  if (!summary.data) return <ErrorBlock error={summary.error} onRetry={isRetryable(summary.error) ? () => void summary.refetch() : undefined} />;
  const data = summary.data;
  const count = (kind: DepositRow['outcome']) => data.rows.filter(row => row.outcome === kind).length;
  const retryCount = data.retry_count ?? 0;
  const retrying = Boolean(data.settled_at) && retryCount > 0;
  const blocked = !data.event_ended || (Boolean(data.settled_at) && !retrying) || !options || !data.amount;
  const confirmLabel = retrying ? t`Retry unfinished deposits` : t`Approve settlement`;
  return <section className="grid gap-4" aria-label={t`Deposits`}>
    <h3 className="title-section">{t`Refundable deposits`}</h3>
    <ErrorBlock error={confirming ? null : settle.error} />
    <p className="text-sm text-muted">{data.settled_at
      ? t`Settled on ${ph({ settledAt: dateTime(data.settled_at) })}. Returned deposits are refund cases in the refunds queue, where staff approve each one.`
      : data.requires_submission ? t`People who checked in and submitted a project get a refund case; no-shows keep the charge. Approving opens the refund cases only — each refund is still approved in the refunds queue.` : t`People who checked in get a refund case; no-shows keep the charge. Approving opens the refund cases only — each refund is still approved in the refunds queue.`}</p>
    <p className="text-sm">{t`${ph({ count: count('return') })} to return · ${ph({ voidCount: count('void') })} not owed · ${ph({ keepCount: count('keep') })} kept · ${ph({ noneCount: count('none') })} already decided`}</p>
    {data.rows.length ? <ul className="grid gap-2" aria-label={t`Deposits to settle`}>{data.rows.map(row =>
      <li key={row.payment_id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3 text-sm">
        <span>{[personName((row as NamedDeposit).member_name, row.member_id), formatMoney(row.amount, row.currency), paymentStatusLabel(row.payment_status)].join(' · ')}</span>
        <StatusPill label={OUTCOMES()[row.outcome][0]} tone={OUTCOMES()[row.outcome][1]} /></li>)}</ul>
      : <p className="text-sm text-muted">{t`No deposits were charged.`}</p>}
    {!data.event_ended && !data.settled_at ? <LiveStatus className="text-sm text-muted">{t`Settle deposits after the event ends.`}</LiveStatus> : null}
    {retrying ? <LiveStatus className="text-sm text-danger">{t`Some deposits still need to be closed.`}</LiveStatus> : null}
    <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={blocked || settle.isPending}
      onClick={() => setConfirming(true)}>{settle.isPending ? t`Processing…` : confirmLabel}</button>
    <ConfirmDialog open={confirming} pending={settle.isPending}
      title={retrying ? t`Retry the unfinished deposit closures?` : t`Approve the deposit settlement?`}
      confirmLabel={confirmLabel}
      message={retrying ? t`This retries the approved closures that are still pending. Staff approve any refund in the refunds queue.`
        : t`This opens a refund case for every deposit to return and keeps the no-shows' charges. It runs once for this event and cannot be undone; each refund is still approved in the refunds queue.`}
      error={settle.error} onCancel={() => { setConfirming(false); settle.reset(); }} onConfirm={() => { if (options) settle.mutate(options.version, { onSuccess: () => setConfirming(false) }); }} />
  </section>;
}
