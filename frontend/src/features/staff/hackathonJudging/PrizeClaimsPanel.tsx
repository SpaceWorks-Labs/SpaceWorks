import { ph, t } from "@lingui/core/macro";
import { useEffect, useRef, useState } from 'react';
import { sentenceCase } from '../../../lib/sentenceCase';
import { ShieldCheck } from 'lucide-react';
import { EmptyState, ErrorBlock, Field, StatusPill } from '../../../components/ui';
import type { RevealRead } from '../../../generated/api';
import { personName, type NamedClaim } from './people';
import { usePrizeClaims, usePrizePool, type RevealReason } from './hackmoneyApi';
import { shareStateLabel } from './prizeLabels';
import { formatMoney, paymentMethodLabel } from '../../../lib/money';
import { formatEventDateTime } from '../../events/formatEventDateTime';
import type { Scope } from './types';

const reasons = (): [RevealReason, string][] => [['pay_winner', t`To pay the winner`], ['verify_details', t`To verify the details`], ['record_tax', t`To record tax deducted`]];
const methodLabel = (method: string) => paymentMethodLabel(method);
const detailLabel = (key: string) => ({ upi_id: t`UPI ID`, account_number: t`Account number`, account_holder: t`Account holder`, account_name: t`Account name`, ifsc: t`IFSC`, bank_name: t`Bank name`, iban: t`IBAN`, swift: t`SWIFT`, routing_number: t`Routing number`, phone: t`Phone`, email: t`Email`, address: t`Address` } as Record<string, string>)[key] ?? sentenceCase(key);

/** Winners' payee details and PANs (G4/G7): masked in the list; a reveal is audited and shown once, never cached. */
export function PrizeClaimsPanel({ scope }: { scope: Scope }) {
  const { list, verify, reveal } = usePrizeClaims(scope, true);
  const [shown, setShown] = useState<RevealRead | null>(null);
  const rows: NamedClaim[] = list.data?.results ?? [];
  const owner = rows.find(row => row.share_id === shown?.share_id);
  const currency = usePrizePool(scope, true).data?.currency ?? '';
  return <section className="grid gap-4" aria-label={t`Prize claims`}>
    <div className="flex items-start gap-3"><ShieldCheck className="mt-1 text-accent-ink" aria-hidden="true" /><div>
      <h3 className="title-section">{t`Prize claims`}</h3>
      <p className="text-sm text-muted">{t`Where each winner asked to be paid. Details stay masked; revealing them is recorded in the audit log with your reason.`}</p></div></div>
    <ErrorBlock error={list.error || verify.error || reveal.error} />
    {shown ? <RevealBlock key={shown.share_id} data={shown} name={personName(owner?.member_name, owner?.member_id)} onClose={() => { setShown(null); reveal.reset(); }} /> : null}
    {!list.isLoading && !list.error && !rows.length ? <EmptyState title={t`No claims yet`} description={t`Winners' shares and the details they give appear here.`} /> : null}
    {rows.map(row => <ClaimRow key={row.share_id ?? `${row.award_id}-${row.member_id}`} row={row} currency={currency} busy={verify.isPending || reveal.isPending}
      onVerify={() => row.share_id && verify.mutate({ shareId: row.share_id, version: row.version })}
      onReveal={reason => row.share_id && reveal.mutate({ shareId: row.share_id, version: row.version, reason }, { onSuccess: setShown })} />)}
  </section>;
}

function ClaimRow({ row, currency, busy, onVerify, onReveal }: { row: NamedClaim; currency: string; busy: boolean; onVerify: () => void; onReveal: (reason: RevealReason) => void }) {
  const [reason, setReason] = useState<RevealReason>('pay_winner');
  const given = row.state !== 'not_given';
  return <article className="grid gap-2 rounded-xl border border-line bg-panel p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <p className="font-semibold">{[personName(row.member_name, row.member_id), row.prize_name || t`Award ${ph({ awardId: row.award_id })}`, formatMoney(row.amount, currency)].join(' · ')}</p>
      <StatusPill label={row.verified ? t`Verified` : given ? t`Given` : row.paid_before ? t`Paid before` : t`Not given yet`} tone={row.verified ? 'success' : given || row.paid_before ? 'warn' : 'neutral'} /></div>
    <p className="text-sm text-muted">{t`Share ${ph({ shareStateLabel: shareStateLabel(row.share_state) })}${ph({ given: given ? ` · ${row.country} ${methodLabel(row.method)} · ${row.masked_details}` : '' })}`}
      {row.pan_masked ? t` · PAN ${ph({ panMasked: row.pan_masked })}` : ''}</p>
    {!given && row.paid_before ? <p className="text-sm text-warn-ink">{row.claim_deadline
      ? t`Paid before; ask the winner for payee details again. They can give them until ${ph({ deadline: formatEventDateTime(row.claim_deadline, row.timezone_name) })}.`
      : t`Paid before; ask the winner for payee details again.`}</p> : null}
    {given ? <div className="flex flex-wrap items-end gap-2">
      {!row.verified ? <button type="button" className="desk-button min-h-11" disabled={busy} onClick={onVerify}>{t`Mark details verified`}</button> : null}
      <Field label={t`Why reveal`}><select className="desk-input min-h-11" value={reason} onChange={e => setReason(e.target.value as RevealReason)}>
        {reasons().map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
      <button type="button" className="desk-button min-h-11" disabled={busy} onClick={() => onReveal(reason)}>{t`Reveal to pay`}</button>
    </div> : null}
  </article>;
}

function RevealBlock({ data, name, onClose }: { data: RevealRead; name: string; onClose: () => void }) {
  const block = useRef<HTMLDivElement>(null);
  // It opens above a long list, so it takes the focus: on a phone the press would otherwise seem to do nothing.
  useEffect(() => { block.current?.focus(); }, []);
  return <div ref={block} tabIndex={-1} className="grid gap-2 rounded-xl border border-accent p-4 outline-none" role="region" aria-label={t`Revealed payee details`}>
    <div className="flex items-center justify-between gap-2"><p className="font-semibold">{[name, data.country, methodLabel(data.method)].join(' · ')}</p>
      <button type="button" className="desk-button min-h-11" onClick={onClose}>{t`Hide details`}</button></div>
    <dl className="grid gap-1 text-sm">{Object.entries(data.details).map(([key, value]) =>
      <div key={key} className="flex gap-2"><dt className="font-semibold">{detailLabel(key)}</dt><dd>{value}</dd></div>)}
      {data.pan ? <div className="flex gap-2"><dt className="font-semibold">{t`PAN`}</dt><dd>{data.pan}</dd></div> : null}</dl>
  </div>;
}
