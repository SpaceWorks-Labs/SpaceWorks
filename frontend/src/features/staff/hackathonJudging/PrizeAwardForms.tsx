import { ph, t } from "@lingui/core/macro";
import { useContext, useState } from 'react';
import { knownZone } from '../../../lib/format';
import { StaffListContext } from '../StaffListContext';
import { ActionControl, Field } from '../../../components/ui';
import { NumberTextInput, numberTextProblem } from '../../../components/ui/NumberTextInput';
import { personName, type NamedShare, type PayableAward, type TeamPerson } from './people';
import { proposedTds, today, type FulfilInput, type ShareInput } from './hackmoneyApi';
import { formatMoney, moneyToMilli, paymentMethodLabel } from '../../../lib/money';

/** Payment methods a payout may be recorded with; labels come from `paymentMethodLabel` so they translate. */
export const METHODS = ['bank_transfer', 'upi', 'cash', 'cheque', 'card', 'online', 'other'] as const;

/** A cash payout: to the leader by default, or to one confirmed share; TDS is proposed by the space (#181, record only). */
export function PayoutForm({ award, recipients, busy, currency, onSubmit }: { award: PayableAward; recipients: NamedShare[]; busy: boolean;
  currency: string; onSubmit: (fields: Record<string, unknown>) => void }) {
  const [chosen, setChosen] = useState(0);
  // Derived from the shares still waiting: a paid winner leaves the list, and the next one is then really chosen.
  const share = recipients.find(row => row.member_id === chosen) ?? recipients[0];
  const recipient = share?.member_id ?? 0;
  const [amount, setAmount] = useState(''); const [tds, setTds] = useState<string | null>(null);
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [method, setMethod] = useState('bank_transfer'); const [reference, setReference] = useState(''); const [paidOn, setPaidOn] = useState(() => today(spaceZone));
  const gross = amount.trim() || share?.amount || award.amount_per_winner || '';
  const tax = tds ?? proposedTds(gross, award.tax_proposal, currency);
  const money = (value: string) => formatMoney(value, currency);
  const needsRecipient = award.shares.length > 0;
  // Unreadable text is never paid out as something else (line-web-04b r6).
  const amountError = numberTextProblem(amount, { money: true, currency }), taxError = numberTextProblem(tax, { money: true, currency });
  const submit = () => onSubmit({ method, reference: reference.trim(), paid_on: paidOn, ...(needsRecipient ? { recipient_id: recipient } : {}),
    ...(amount.trim() ? { amount: amount.trim() } : {}), ...(tax.trim() ? { tds_amount: tax.trim() } : {}) });
  return <fieldset className="grid gap-3 rounded-xl border border-line p-3" disabled={busy}>
    <legend className="px-1 font-semibold">{t`Record a payout`}</legend>
    {needsRecipient ? <Field label={t`Winner`} hint={recipients.length ? undefined : t`No confirmed share is waiting to be paid.`}>
      <select className="desk-input min-h-11" value={recipient} onChange={e => { setChosen(Number(e.target.value)); setTds(null); }}>
        {recipients.map(row => <option key={row.id} value={row.member_id ?? 0}>{personName(row.member_name, row.member_id)} · {money(row.amount)}</option>)}</select></Field> : null}
    <Field label={t`Gross amount paid`} hint={share ? (gross ? t`Leave empty to use the share (${ph({ gross: money(gross) })}).` : t`Leave empty to use the share.`) : (gross ? t`Leave empty to use the prize amount (${ph({ gross: money(gross) })}).` : t`Leave empty to use the prize amount.`)} error={amountError ?? undefined}>
      <NumberTextInput money currency={currency} className="desk-input min-h-11" value={amount} onChange={text => { setAmount(text); setTds(null); }} /></Field>
    <Field label={t`Tax deducted (TDS)`} hint={award.tax_proposal.enabled
      ? t`Proposed at ${ph({ rate: award.tax_proposal.rate })}% above ${ph({ threshold: money(award.tax_proposal.threshold) })}. You deduct and file it outside SpaceWorks; enter 0 for none.`
      : t`Leave empty unless you deducted tax.`} error={taxError ?? undefined}>
      <NumberTextInput money currency={currency} className="desk-input min-h-11" value={tax} onChange={setTds} /></Field>
    <Field label={t`Method`}><select className="desk-input min-h-11" value={method} onChange={e => setMethod(e.target.value)}>
      {METHODS.map(value => <option key={value} value={value}>{paymentMethodLabel(value)}</option>)}</select></Field>
    <Field label={t`Reference`} hint={t`The transfer, UPI or cheque reference. Required.`}><input className="desk-input min-h-11" required maxLength={64} value={reference} onChange={e => setReference(e.target.value)} /></Field>
    <Field label={t`Paid on`}><input className="desk-input min-h-11" type="date" value={paidOn} onChange={e => setPaidOn(e.target.value)} /></Field>
    <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={!paidOn || !reference.trim() || (needsRecipient && !recipient) || Boolean(amountError || taxError)} onClick={submit}>{t`Record payout`}</button>
  </fieldset>;
}

/** A non-cash prize handed over or shipped, or a prize the sponsor paid directly. Never a ledger entry. */
export function FulfilForm({ sponsor, busy, onSubmit }: { sponsor: boolean; busy: boolean; onSubmit: (fields: FulfilInput) => void }) {
  const spaceZone = knownZone(useContext(StaffListContext).makerspace?.timezone);
  const [method, setMethod] = useState<FulfilInput['method']>(sponsor ? 'sponsor_paid' : 'handed_over');
  const [reference, setReference] = useState(''); const [note, setNote] = useState(''); const [on, setOn] = useState(() => today(spaceZone));
  return <fieldset className="grid gap-3 rounded-xl border border-line p-3" disabled={busy}>
    <legend className="px-1 font-semibold">{sponsor ? t`Record that the sponsor paid` : t`Record handed over`}</legend>
    <Field label={t`How`}><select className="desk-input min-h-11" value={method} onChange={e => setMethod(e.target.value as FulfilInput['method'])}>
      <option value="handed_over">{t`Handed over`}</option><option value="shipped">{t`Shipped`}</option>
      <option value="sponsor_paid">{t`Paid by the sponsor`}</option><option value="other">{t`Other`}</option></select></Field>
    <Field label={t`Tracking number or sponsor reference (optional)`}><input className="desk-input min-h-11" maxLength={64} value={reference} onChange={e => setReference(e.target.value)} /></Field>
    <Field label={t`Note (optional)`}><input className="desk-input min-h-11" maxLength={300} value={note} onChange={e => setNote(e.target.value)} /></Field>
    <Field label={t`Date`}><input className="desk-input min-h-11" type="date" value={on} onChange={e => setOn(e.target.value)} /></Field>
    <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={!on}
      onClick={() => onSubmit({ method, reference, note, happened_on: on })}>{sponsor ? t`Record sponsor paid` : t`Record handed over`}</button>
  </fieldset>;
}

/** After the claim window: forfeit the whole prize or one unpaid share. The server refuses while the window is open. */
export function ForfeitForm({ shares, busy, onSubmit }: { shares: NamedShare[]; busy: boolean; onSubmit: (note: string, shareId?: number) => void }) {
  const [note, setNote] = useState(''); const [share, setShare] = useState(0);
  const chosen = shares.find(row => row.id === share);
  return <details className="rounded-xl border border-line p-3"><summary className="min-h-11 cursor-pointer font-semibold">{t`Forfeit an unclaimed prize`}</summary>
    <fieldset className="mt-2 grid gap-3" disabled={busy}>
      <p className="text-sm text-muted">{t`Only after the claim window closes. Nothing was paid, so nothing reaches the ledger.`}</p>
      {shares.length ? <Field label={t`What to forfeit`}><select className="desk-input min-h-11" value={share} onChange={e => setShare(Number(e.target.value))}>
        <option value={0}>{t`The whole prize`}</option>{shares.map(row => <option key={row.id} value={row.id}>{t`Share of ${ph({ member: personName(row.member_name, row.member_id) })}`}</option>)}</select></Field> : null}
      <Field label={t`Reason`}><input className="desk-input min-h-11" maxLength={300} value={note} onChange={e => setNote(e.target.value)} /></Field>
      <div><ActionControl action={{ label: t`Forfeit`, tone: 'danger', disabled: !note.trim(), disabledReason: t`Write the reason first.`, onClick: () => onSubmit(note.trim(), share || undefined),
        confirm: { title: share ? t`Forfeit this share?` : t`Forfeit the whole prize?`, message: share ? t`${ph({ member: personName(chosen?.member_name, chosen?.member_id) })} can no longer claim or be paid this share. This cannot be undone.`
          : t`Nobody on the winning team can claim or be paid this prize any more. This cannot be undone.`, confirmLabel: t`Forfeit` } }} /></div>
    </fieldset></details>;
}

type Row = { member: string; amount: string };

/** Staff record a split the team agreed in person: every share is confirmed at once (G3). */
export function SplitEditor({ total, members, busy, currency, onSubmit }: { total: string | null; members: TeamPerson[]; busy: boolean; currency: string; onSubmit: (shares: ShareInput[]) => void }) {
  const [rows, setRows] = useState<Row[]>([{ member: '', amount: '' }]);
  const set = (index: number, patch: Partial<Row>) => setRows(value => value.map((row, at) => (at === index ? { ...row, ...patch } : row)));
  const shares = rows.map(row => ({ member_id: Number(row.member), amount: row.amount.trim() }));
  // Exact thousandths (BigInt): a share below 0.01 is valid where the currency allows it, and no float drift.
  const milli = shares.map(row => moneyToMilli(row.amount));
  const valid = shares.every((row, at) => Number.isInteger(row.member_id) && row.member_id > 0 && (milli[at] ?? 0n) > 0n && !numberTextProblem(row.amount, { money: true, currency }));
  const sum = milli.reduce<bigint>((acc, value) => acc + (value ?? 0n), 0n);
  const ceiling = total === null ? null : moneyToMilli(total);
  const over = ceiling !== null && sum > ceiling;
  return <details className="rounded-xl border border-line p-3"><summary className="min-h-11 cursor-pointer font-semibold">{t`Record a split the team agreed`}</summary>
    <fieldset className="mt-2 grid gap-3" disabled={busy}>
      {rows.map((row, index) => <div key={index} className="flex flex-wrap items-end gap-2">
        <Field label={t`Team member ${ph({ number: index + 1 })}`}><select className="desk-input min-h-11" value={row.member} onChange={e => set(index, { member: e.target.value })}>
          <option value="">{t`Choose a person`}</option>{members.filter(person => String(person.member_id) === row.member || !rows.some(other => other.member === String(person.member_id)))
            .map(person => <option key={person.member_id} value={person.member_id}>{personName(person.member_name, person.member_id)}</option>)}</select></Field>
        <Field label={t`Amount ${ph({ number: index + 1 })}`} error={numberTextProblem(row.amount, { money: true, currency }) ?? undefined}><NumberTextInput money currency={currency} className="desk-input min-h-11" value={row.amount} onChange={text => set(index, { amount: text })} /></Field>
        {rows.length > 1 ? <button type="button" className="desk-button min-h-11" onClick={() => setRows(value => value.filter((_, at) => at !== index))}>{t`Remove`}</button> : null}
      </div>)}
      {over ? <p className="text-sm text-danger" role="alert">{t`The shares add up to more than the prize (${ph({ total: formatMoney(total ?? '0', currency) })}).`}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button min-h-11" disabled={rows.length >= members.length} onClick={() => setRows(value => [...value, { member: '', amount: '' }])}>{t`Add member`}</button>
        <button type="button" className="desk-button-primary min-h-11" disabled={!valid || over} onClick={() => onSubmit(shares)}>{t`Save split`}</button></div>
    </fieldset></details>;
}
