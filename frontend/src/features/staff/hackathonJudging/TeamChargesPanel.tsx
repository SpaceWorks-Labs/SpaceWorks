import { ph, t } from "@lingui/core/macro";
import { ActionControl, ErrorBlock } from '../../../components/ui';
import { useMissingTeamCharges } from './hackmoneyApi';
import { personName, type NamedCharge } from './people';
import type { Scope } from './types';
import { formatMoney } from '../../../lib/money';

/** G15: confirmed teams whose team charge was never raised. Raising is idempotent and charges the leader once. */
export function TeamChargesPanel({ scope }: { scope: Scope }) {
  const { list, raise, close } = useMissingTeamCharges(scope, true);
  const rows: NamedCharge[] = list.data?.results ?? [];
  if (!list.isLoading && !rows.length && !list.error) return null;
  return <section className="grid gap-3" aria-label={t`Team charges to review`}>
    <h3 className="title-section">{t`Team charges to review`}</h3>
    <ErrorBlock error={list.error || raise.error || close.error} />
    <ul className="grid gap-2">{rows.map(row => {
      const needsClosure = row.required_action === "close";
      const leader = personName(row.leader_name, row.leader_id); const amount = row.amount ? formatMoney(row.amount, row.currency) : '';
      return <li key={row.team_id} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line p-3">
      <span className="text-sm">{[row.team_name, t`Leader: ${ph({ leader })}`, ...(amount ? [amount] : [])].join(' · ')}</span>
      <ActionControl action={{ label: needsClosure ? t`Close charge` : t`Raise charge now`, disabled: raise.isPending || close.isPending,
        onClick: () => needsClosure ? close.mutate(row.team_id) : raise.mutate(row.team_id),
        confirm: needsClosure ? { title: t`Close this team's charge?`, message: t`${ph({ teamName: row.team_name })} no longer owes ${ph({ amount })}. A payment already made is not refunded by this.` }
          : { title: t`Raise this team's charge?`, message: t`${ph({ leader })} will owe ${ph({ amount })} for ${ph({ teamName: row.team_name })}.` } }} />
    </li>;
    })}</ul>
  </section>;
}
