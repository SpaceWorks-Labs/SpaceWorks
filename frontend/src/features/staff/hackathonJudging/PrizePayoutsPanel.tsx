import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { Banknote } from 'lucide-react';
import { ActionControl, EmptyState, ErrorBlock, Field, StatusPill } from '../../../components/ui';
import { usePrizePayouts } from './l21bApi';
import { usePrizePool } from './hackmoneyApi';
import { PrizeAwardCard } from './PrizeAwardCard';
import { personName, type NamedPayout, type PayableAward } from './people';
import type { Scope } from './types';
import { formatMoney, paymentMethodLabel } from '../../../lib/money';
import { LogoLoader } from "../../../components/LogoLoader";
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** Record prize payouts by hand (C-38). Each payout is a ledger expense of the GROSS prize; tax deducted
 * (#181) is recorded beside it. Mistakes are reversed, never edited. */
export function PrizePayoutsPanel({ scope, claims = false }: { scope: Scope; claims?: boolean }) {
  const { list, record, reverse } = usePrizePayouts(scope, true);
  const awards: PayableAward[] = list.data?.awards ?? [];
  const currency = usePrizePool(scope, true).data?.currency ?? '';
  return <section className="grid gap-4" aria-label={t`Prize payouts`}>
    <div className="flex items-start gap-3"><Banknote className="mt-1 text-accent-ink" aria-hidden="true" /><div>
      <h3 className="title-section">{t`Prize payouts`}</h3>
      <p className="text-sm text-muted">{t`Record what you paid or handed to each winner. Nothing is paid automatically; every cash payout is an expense in the finance ledger.`}</p></div></div>
    <ErrorBlock error={list.error} resource={t`Prize payouts`} onRetry={() => void list.refetch()} />
    <ErrorBlock error={record.error || reverse.error} />
    {list.isLoading ? <LogoLoader label={t`Loading payouts…`} size={48} className="min-h-16 py-3" /> : null}
    {awards.length ? <div className="grid gap-3">{awards.map(award =>
      <PrizeAwardCard key={award.id} scope={scope} award={award} claims={claims} recording={record.isPending} currency={currency}
        onRecord={fields => record.mutate(fields)} />)}</div>
      : list.data ? <LiveStatus className="text-sm text-muted">{t`Payouts open once results are published.`}</LiveStatus> : null}
    {list.data && !list.data.count ? <EmptyState title={t`No payouts recorded`} description={t`Recorded payouts and reversals appear here.`} /> : null}
    {list.data?.results.map(row => <PayoutRow key={row.id} row={row} busy={reverse.isPending}
      onReverse={reason => reverse.mutate({ id: row.id, reason })} />)}
  </section>;
}

/** `state` is newer than the rest of the row, so an older answer still falls back to what can be done with it. */
const payoutState = (row: NamedPayout) => row.kind === 'reversal' ? t`Reversal` : row.state === 'repaid' ? t`Paid back`
  : row.state === 'recovery_open' ? t`Owed back` : row.state === 'paid' || row.allowed_actions.includes('reverse') ? t`Paid` : t`Reversed`;

function PayoutRow({ row, busy, onReverse }: { row: NamedPayout; busy: boolean; onReverse: (reason: string) => void }) {
  const [reason, setReason] = useState('');
  const taxed = Number(row.tds_amount) > 0;
  return <article className="grid gap-2 rounded-xl border border-line bg-panel p-4">
    <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold">{row.prize_name}</p>
      <StatusPill label={payoutState(row)} /></div>
    <p className="text-sm">{taxed ? t`Gross ${ph({ amount: formatMoney(row.amount, row.currency) })} · tax deducted ${ph({ tdsAmount: formatMoney(row.tds_amount, row.currency) })} · net ${ph({ netAmount: formatMoney(row.net_amount, row.currency) })}` : formatMoney(row.amount, row.currency)}
      {` · ${paymentMethodLabel(row.method)} · ${row.paid_on}`}{row.reference ? ` · ${row.reference}` : ''}{row.recipient_id ? ` · ${personName(row.recipient_name, row.recipient_id)}` : ''}</p>
    {row.state === 'repaid' ? <p className="text-sm text-muted">{t`The winner paid this back, so it can no longer be reversed. If the team wins again, record a new payout.`}</p> : null}
    {row.replaces_paid_on ? <p className="text-sm text-muted">{t`Paid again: the payout of ${ph({ paidOn: row.replaces_paid_on })} was paid back.`}</p> : null}
    {row.allowed_actions.includes('reverse') ? <div className="flex flex-wrap items-end gap-2">
      <Field label={t`Reason for reversing`}><input className="desk-input min-h-11" maxLength={300} value={reason} onChange={e => setReason(e.target.value)} /></Field>
      <ActionControl action={{ label: t`Reverse payout`, tone: 'danger', disabled: busy || !reason.trim(), disabledReason: reason.trim() ? undefined : t`Write the reason first.`, onClick: () => onReverse(reason.trim()),
        confirm: { title: t`Reverse this payout?`, message: t`The ${ph({ amount: formatMoney(row.amount, row.currency) })} payout for ${ph({ prizeName: row.prize_name })} is taken out of the ledger and the prize counts as unpaid again. No money moves by itself.` } }} /></div> : null}
  </article>;
}
