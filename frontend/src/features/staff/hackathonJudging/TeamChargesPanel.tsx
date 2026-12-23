import { ph, t } from "@lingui/core/macro";
import { ErrorBlock } from '../../../components/ui';
import { useMissingTeamCharges } from './hackmoneyApi';
import type { Scope } from './types';
import { formatMoney } from '../../../lib/money';

/** G15: confirmed teams whose team charge was never raised. Raising is idempotent and charges the leader once. */
export function TeamChargesPanel({ scope }: { scope: Scope }) {
  const { list, raise, close } = useMissingTeamCharges(scope, true);
  const rows = list.data?.results ?? [];
  if (!list.isLoading && !rows.length && !list.error) return null;
  return <section className="grid gap-3" aria-label={t`Team charges to review`}>
    <h3 className="title-section">{t`Team charges to review`}</h3>
    <ErrorBlock error={list.error || raise.error || close.error} />
    <ul className="grid gap-2">{rows.map(row => {
      const needsClosure = row.required_action === "close";
      return <li key={row.team_id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
      <span className="text-sm">{t`${ph({ teamName: row.team_name })} · leader #${ph({ leaderId: row.leader_id })}${ph({ amount: row.amount ? ` · ${formatMoney(row.amount, row.currency)}` : '' })}`}</span>
      <button type="button" className="desk-button min-h-11" disabled={raise.isPending || close.isPending}
        onClick={() => needsClosure ? close.mutate(row.team_id) : raise.mutate(row.team_id)}>
        {needsClosure ? t`Close charge` : t`Raise charge now`}
      </button>
    </li>;
    })}</ul>
  </section>;
}
