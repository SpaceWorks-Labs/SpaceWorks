import { ph, t } from "@lingui/core/macro";
import { knownZone, localDateIn } from "../../../lib/format";
import { StaffListContext } from "../StaffListContext";
import { useContext, useState } from 'react';
import { ErrorBlock, Field } from '../../../components/ui';
import { NumberTextInput, numberTextProblem } from '../../../components/ui/NumberTextInput';
import { proposedTds, usePrizePool } from './hackmoneyApi';
import { formatMoney, paymentMethodLabel } from '../../../lib/money';
import { METHODS } from './PrizeAwardForms';
import { usePeoplesChoicePayouts } from './peoplesChoiceApi';
import type { Scope } from './types';
import { LiveStatus } from "../../../components/ui/LiveStatus";

/** Record a People's choice prize payout by hand, like a judged prize: one ledger expense of the GROSS prize, with the
 * space's tax proposal (#181, record only); reverse it under Prize payouts. */
export function PeoplesChoicePayouts({ scope }: { scope: Scope }) {
  const { winners, record } = usePeoplesChoicePayouts(scope);
  const rows = winners.data?.winners ?? [];
  const currency = usePrizePool(scope, true).data?.currency ?? '';
  const [standing, setStanding] = useState(0); const [amount, setAmount] = useState(''); const [method, setMethod] = useState('bank_transfer');
  const [tds, setTds] = useState<string | null>(null);
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [reference, setReference] = useState(''); const [paidOn, setPaidOn] = useState(() => localDateIn(spaceZone));
  const picked = rows.find(row => row.id === standing);
  const proposal = picked?.tax_proposal ?? rows[0]?.tax_proposal;
  const tax = tds ?? proposedTds(amount.trim() || picked?.amount_per_winner || '', proposal, currency);
  // Unreadable text is never paid out as something else (line-web-04b r6).
  const amountError = numberTextProblem(amount, { money: true, currency }), taxError = numberTextProblem(tax, { money: true, currency });
  return <section className="grid gap-3" aria-label={t`People's choice prize payout`}>
    <h4 className="font-semibold">{t`Prize payout`}</h4>
    <ErrorBlock error={winners.error} resource={t`People's choice winners`} onRetry={() => void winners.refetch()} />
    <ErrorBlock error={record.error} />
    {rows.length && rows.every(row => row.paid) ? <LiveStatus className="text-sm text-muted">{t`Every People’s choice winner has a recorded payout. See Prize payouts to reverse one.`}</LiveStatus> : null}
    {rows.some(row => !row.paid) ? <fieldset className="grid gap-3 rounded-xl border border-line p-4" disabled={record.isPending}>
      <legend className="px-1 font-semibold">{t`Record a payout`}</legend>
      <Field label={t`Winner`}><select className="desk-input min-h-11" value={standing} onChange={e => { setStanding(Number(e.target.value)); setTds(null); }}>
        <option value={0}>{t`Choose a winner`}</option>{rows.filter(row => !row.paid).map(row => <option key={row.id} value={row.id}>{row.prize_name} · {row.title}</option>)}</select></Field>
      <Field label={t`Gross amount paid`} hint={t`Leave empty to use the prize amount${ph({ amountPerWinner: picked?.amount_per_winner ? ` (${formatMoney(picked.amount_per_winner, currency)})` : '' })}.`} error={amountError ?? undefined}>
        <NumberTextInput money currency={currency} className="desk-input min-h-11" value={amount} onChange={text => { setAmount(text); setTds(null); }} /></Field>
      <Field label={t`Tax deducted (TDS)`} hint={proposal?.enabled
        ? t`Proposed at ${ph({ rate: proposal.rate })}% above ${ph({ threshold: formatMoney(proposal.threshold, currency) })}. You deduct and file it outside SpaceWorks; enter 0 for none.`
        : t`Leave empty unless you deducted tax.`} error={taxError ?? undefined}>
        <NumberTextInput money currency={currency} className="desk-input min-h-11" value={tax} onChange={setTds} /></Field>
      <Field label={t`Method`}><select className="desk-input min-h-11" value={method} onChange={e => setMethod(e.target.value)}>
        {METHODS.map(value => <option key={value} value={value}>{paymentMethodLabel(value)}</option>)}</select></Field>
      <Field label={t`Reference`} hint={t`The transfer, UPI or cheque reference. Required.`}><input className="desk-input min-h-11" required maxLength={64} value={reference} onChange={e => setReference(e.target.value)} /></Field>
      <Field label={t`Paid on`}><input className="desk-input min-h-11" type="date" value={paidOn} onChange={e => setPaidOn(e.target.value)} /></Field>
      <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={!standing || !paidOn || !reference.trim() || Boolean(amountError || taxError)}
        onClick={() => record.mutate({ standing_id: standing, method, reference: reference.trim(), paid_on: paidOn, ...(amount.trim() ? { amount: amount.trim() } : {}),
          ...(tax.trim() ? { tds_amount: tax.trim() } : {}) },
          { onSuccess: () => { setStanding(0); setAmount(''); setTds(null); setReference(''); } })}>{t`Record payout`}</button>
    </fieldset> : null}
  </section>;
}
