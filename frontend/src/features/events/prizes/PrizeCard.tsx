import { formatCalendarDate } from "../../../lib/format";
import { formatEventDateTime } from "../formatEventDateTime";
import { t, ph } from "@lingui/core/macro";
import { formatMoney, paymentMethodLabel } from "../../../lib/money";
import { useState } from 'react';
import { ActionControl, StatusPill } from '../../../components/ui';
import { kindLabel, payoutRow, shareLabel, statusLabel, statusTone, type MyPrize, type PrizeCommand } from './api';
import { PrizeClaimForm } from './PrizeClaimForm';
import { PrizeSplitEditor } from './PrizeSplitEditor';

type Mode = 'idle' | 'split' | 'claim';


/** One award in "My prizes": status, my share, my payout (gross, tax, net) and my masked claim. */
export function PrizeCard({ prize, makerspaceId, actorId, pending, send }: {
  prize: MyPrize; makerspaceId: number; actorId: number; pending: boolean;
  send: (command: PrizeCommand, done?: () => void) => void;
}) {
  const [mode, setMode] = useState<Mode>('idle');
  const can = (action: string) => prize.allowed_actions.includes(action);
  const share = prize.my_share; const claim = prize.claim; const payout = payoutRow(prize.my_payout);
  const run = (suffix: string, version: number, fields?: Record<string, unknown>) =>
    send({ eventId: prize.event_id, suffix, version, fields }, () => setMode('idle'));
  const deadline = prize.claim_deadline ? new Date(prize.claim_deadline) : null;
  const closed = deadline !== null && deadline <= new Date();  // the server refuses a late claim too
  // line-web-02-r3 F4: the deadline in the event's zone; `paid_on` is a calendar day and never shifts.
  const when = (value: string | null) => value ? formatEventDateTime(value, prize.timezone_name) : '';
  return <article className="grid gap-3 rounded-xl border border-line bg-panel p-4" aria-label={`${prize.prize_name}, ${prize.event_title}`}>
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div><p className="font-semibold">{t`${ph({ prizeName: prize.prize_name })} · rank ${ph({ rank: prize.rank })}`}</p>
        <p className="text-sm text-muted">{prize.event_title} · {kindLabel(prize.kind)}{prize.value_text ? ` · ${prize.value_text}` : ''}</p></div>
      <StatusPill label={statusLabel(prize.status)} tone={statusTone(prize.status)} />
    </div>
    {share ? <p className="text-sm">{t`Your share:`}{" "}<strong>{formatMoney(share.amount, prize.currency ?? '')}</strong> · {shareLabel(share.state)}</p> : null}
    {payout ? <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm sm:grid-cols-4" aria-label={t`Your payout`}>
      <div><dt className="text-muted">{t`Prize (gross)`}</dt><dd>{formatMoney(payout.gross, payout.currency)}</dd></div>
      <div><dt className="text-muted">{t`Tax deducted`}</dt><dd>{formatMoney(payout.tds, payout.currency)}</dd></div>
      <div><dt className="text-muted">{t`Paid to you`}</dt><dd>{formatMoney(payout.net, payout.currency)}</dd></div>
      <div><dt className="text-muted">{t`Paid on`}</dt><dd>{payout.paidOn ? formatCalendarDate(payout.paidOn) : ''}</dd></div>
    </dl> : null}
    {claim && claim.state !== 'not_given' ? <p className="text-sm">{(claim.masked_details ? t`Payee details: ${ph({ country: claim.country })} · ${ph({ paymentMethodLabel: paymentMethodLabel(claim.method) })} · ${ph({ maskedDetails: claim.masked_details })}` : t`Payee details: ${ph({ country: claim.country })} · ${ph({ paymentMethodLabel: paymentMethodLabel(claim.method) })}`)}{claim.pan_masked ? <>{" · "}{t`PAN ${ph({ pan: claim.pan_masked })}`}</> : null}
      {' · '}{claim.verified ? t`verified by finance` : t`waiting for finance to check`}</p> : null}
    {prize.paid_before && can('claim') && !closed && (!claim || claim.state === 'not_given')
      ? <p className="text-sm text-warn-ink">{t`Your earlier payment did not stand. Give your payee details again.`}</p> : null}
    {deadline && !payout ? <p className="text-sm text-muted">{deadline > new Date() ? t`Claim by ${ph({ when: when(prize.claim_deadline) })}.`
      : t`The claim window closed on ${ph({ when: when(prize.claim_deadline) })}.`}</p> : null}
    {mode === 'split' ? <PrizeSplitEditor makerspaceId={makerspaceId} eventId={prize.event_id} actorId={actorId} pending={pending} currency={prize.currency ?? ''} awardTotal={prize.total}
      onCancel={() => setMode('idle')} onSubmit={shares => run(`prize-awards/${prize.award_id}/split/`, 0, { shares })} /> : null}
    {mode === 'claim' ? <PrizeClaimForm templates={prize.payee_templates} askPan={prize.tax_id_requested} pending={pending} kept={prize.kept_payee}
      onCancel={() => setMode('idle')} onSubmit={fields => run(`prize-awards/${prize.award_id}/claim/`, 0, fields)} /> : null}
    {mode === 'idle' ? <div className="flex flex-wrap gap-2">
      {can('confirm_share') && share ? <button type="button" className="desk-button-primary min-h-11" disabled={pending}
        onClick={() => run(`prize-shares/${share.id}/confirm/`, share.version)}>{t`Confirm my share`}</button> : null}
      {can('decline_share') && share ? <ActionControl action={{ label: t`Decline my share`, disabled: pending,
        confirm: { title: t`Decline your prize share?`, message: t`Your share goes back to the team leader to split again.` },
        onClick: () => run(`prize-shares/${share.id}/decline/`, share.version) }} /> : null}
      {can('propose_split') && !closed ? <button type="button" className="desk-button min-h-11" disabled={pending}
        onClick={() => setMode('split')}>{t`Split with my team`}</button> : null}
      {can('claim') && !closed ? <button type="button" className="desk-button-primary min-h-11" disabled={pending}
        onClick={() => setMode('claim')}>{claim && claim.state !== 'not_given' ? t`Change payee details` : t`Claim this prize`}</button> : null}
      {can('remove_claim') ? <ActionControl action={{ label: t`Remove my payee details`, disabled: pending,
        confirm: { title: t`Remove your payee details?`, message: t`Your bank and tax details for this claim will be cleared.` },
        onClick: () => run(`prize-awards/${prize.award_id}/claim/remove/`, 0) }} /> : null}
    </div> : null}
  </article>;
}
