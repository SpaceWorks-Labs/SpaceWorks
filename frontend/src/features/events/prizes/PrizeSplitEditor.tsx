import { LogoLoader } from "../../../components/LogoLoader";
import { NumberTextInput, numberTextProblem } from "../../../components/ui/NumberTextInput";
import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { ConfirmDialog, ErrorBlock, Field } from '../../../components/ui';
import { useLeaderTeam } from './api';
import { formatMoney, milliToMoney, moneyToMilli } from '../../../lib/money';
import { isRetryable } from "../../../lib/api/errors";
import { anyFilled, useUnsavedWork } from "../../../lib/unsavedWork";

/** The leader proposes how a cash prize is shared (G3). Each member then confirms their own share. */
export function PrizeSplitEditor({ makerspaceId, eventId, actorId, pending, currency = '', awardTotal, onSubmit, onCancel }: {
  makerspaceId: number; eventId: number; actorId: number; pending: boolean; currency?: string;
  awardTotal?: string | null;
  onSubmit: (shares: { member_id: number; amount: string }[]) => void; onCancel: () => void;
}) {
  const team = useLeaderTeam(makerspaceId, eventId, actorId, true);
  const [amounts, setAmounts] = useState<Record<number, string>>({});
  useUnsavedWork(anyFilled(amounts));
  const [confirm, setConfirm] = useState(false);
  if (team.isLoading) return <LogoLoader label={t`Loading your team…`} />;
  if (team.error) return <ErrorBlock error={team.error} onRetry={isRetryable(team.error) ? () => void team.refetch() : undefined} />;
  const members = team.data?.members ?? [];
  if (!members.length) return <p className="text-sm text-muted">{t`Your team roster is not available here.`}</p>;
  const rows = members.map(member => ({ member_id: member.member_id, amount: (amounts[member.member_id] ?? '').trim() }))
    .filter(row => (moneyToMilli(row.amount) ?? 0n) > 0n);
  // Exact thousandths: shares add up without float drift, and a share below 0.01 is fine where the currency allows it.
  const total = rows.reduce((sum, row) => sum + (moneyToMilli(row.amount) ?? 0n), 0n);
  const maximum = moneyToMilli(awardTotal ?? '');
  const remaining = maximum === null ? null : maximum - total;
  const invalid = !rows.length || Object.values(amounts).some(amount => numberTextProblem(amount, { money: true, currency }) !== null)
    || (remaining !== null && remaining < 0n);
  const formatted = (amount: bigint) => formatMoney(milliToMoney(amount), currency);
  return <form className="grid gap-3 rounded-xl border border-line p-4" aria-label={t`Prize split`}
    onSubmit={event => {
      event.preventDefault();
      if (!invalid && !pending) {
        if (remaining !== null && remaining > 0n) setConfirm(true);
        else onSubmit(rows);
      }
    }}>
    <fieldset className="grid gap-3" disabled={pending}>
      <legend className="font-semibold">{t`Split the prize`}</legend>
      <p className="text-sm text-muted">{t`Enter each member's share. Leave a member empty to give them none. Your own share is confirmed now; the others confirm theirs.`}</p>
      {members.map((member, index) => <Field key={member.member_id}
        label={member.profile?.display_name || (member.member_id === actorId ? t`You` : t`Teammate ${ph({ ordinal: index + 1 })}`)}>
        <NumberTextInput money currency={currency} className="desk-input min-h-11" value={amounts[member.member_id] ?? ''}
          onChange={text => setAmounts(value => ({ ...value, [member.member_id]: text }))} />
      </Field>)}
      <p className="text-sm" role="status">{maximum === null ? t`Total ${ph({ total: formatted(total) })}`
        : t`Total ${ph({ total: formatted(total) })} of ${ph({ maximum: formatted(maximum) })}`}</p>
      {remaining !== null && remaining > 0n ? <p className="text-sm text-warn-ink">{t`${ph({ remaining: formatted(remaining) })} unallocated. This amount will stay with the space.`}</p> : null}
      {remaining !== null && remaining < 0n ? <p className="text-sm text-danger">{t`The proposed shares exceed the prize amount.`}</p> : null}
      <div className="flex flex-wrap gap-2">
        <button type="submit" className="desk-button-primary min-h-11" disabled={invalid}>{t`Propose split`}</button>
        <button type="button" className="desk-button min-h-11" onClick={onCancel}>{t`Cancel`}</button>
      </div>
    </fieldset>
    <ConfirmDialog open={confirm} title={t`Leave part of the prize unallocated?`}
      message={t`Only the amounts entered will be proposed for payment.`} confirmLabel={t`Propose split`}
      onCancel={() => setConfirm(false)} onConfirm={() => { setConfirm(false); if (!invalid && !pending) onSubmit(rows); }} />
  </form>;
}
