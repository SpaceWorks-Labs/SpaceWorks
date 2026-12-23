import { ph, plural, t } from "@lingui/core/macro";
import { Gift } from 'lucide-react';
import { useId } from 'react';
import type { PublicPrizeRead } from '../../../generated/api';
import { kindLabel } from './api';
import { formatMoney } from '../../../lib/money';

/** Public prize list (hack-money G6). The page fetches with `usePublicPrizes` and adds this block only
 *  when rows came back: a 404 (the organiser keeps prizes private) yields none, so nothing renders. */
export function PublicPrizes({ rows }: { rows: PublicPrizeRead[] }) {
  const heading = useId();
  if (!rows.length) return null;
  // line-web-02-r4 F3: ARIA ignores a name on a generic <div>; a section named by its heading is a real region.
  return <section className="grid gap-3" aria-labelledby={heading}>
    <h3 id={heading} className="flex items-center gap-2 text-sm font-normal text-muted"><Gift className="text-accent-ink" aria-hidden="true" />{t`What the winners take home`}</h3>
    <ul className="grid gap-3 sm:grid-cols-2">
      {rows.map((row, index) => <li key={`${row.name}-${index}`} className="grid gap-1 rounded-xl border border-line bg-panel p-4">
        <p className="font-semibold">{row.name}</p>
        {row.track || row.sponsor ? <p className="text-sm text-muted">{[row.track, row.sponsor && t`Sponsored by ${ph({ sponsor: row.sponsor })}`].filter(Boolean).join(' · ')}</p> : null}
        <p className="text-sm">{row.kind === 'cash' && row.amount_per_winner
          ? t`${ph({ money: formatMoney(row.amount_per_winner, row.currency) })} per winner`
          : `${kindLabel(row.kind)}${row.value_text ? `: ${row.value_text}` : ''}`}
          {row.award_count > 1 ? <>{" · "}{plural(ph({ awardCount: row.award_count }), { one: "# winner", other: "# winners" })}</> : null}</p>
      </li>)}
    </ul>
  </section>;
}
