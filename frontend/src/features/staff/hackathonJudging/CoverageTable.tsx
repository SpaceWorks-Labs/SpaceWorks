import { ph, plural, t } from "@lingui/core/macro";
import { StatusPill } from '../../../components/ui';
import type { ResultRow } from './types';
import { ScrollRegion } from "../../../components/ui/ScrollRegion";

const judgingWarningLabel = (code: string) => ({ low_judge_n: t`Few judges`, zero_judge_variance: t`Judges gave identical scores`,
  insufficient_reviews: t`Not enough reviews yet`, unequal_exposure: t`Uneven number of reviews`, low_confidence: t`Low confidence` } as Record<string, string>)[code]
  ?? code.replace(/_/g, ' ');

/** Pairwise rounds show valid comparisons, the CrowdBT mean as the score and its uncertainty. */
export function CoverageTable({ rows, pairwise = false }: { rows: ResultRow[]; pairwise?: boolean }) {
  const headers = pairwise ? [t`Project snapshot`, t`Comparisons`, t`Score (mean)`, t`Uncertainty`, t`Rank`, t`Coverage`]
    : [t`Project snapshot`, t`Views`, t`Score`, t`Rank`, t`Coverage`];
  return <ScrollRegion label={pairwise ? t`Valid comparisons and live standings (organisers only)` : t`Submitted nonconflicted views and results`} className="rounded-xl border border-line"><table className="w-full text-left text-sm">
    <caption className="p-3 text-left font-semibold">{pairwise ? t`Valid comparisons and live standings (organisers only)` : t`Submitted nonconflicted views and results`}</caption>
    <thead><tr className="border-b border-line">{headers.map(label => <th key={label} scope="col" className="p-3">{label}</th>)}</tr></thead>
    <tbody>{rows.map(row => <tr key={row.snapshot_id} className="border-b border-line last:border-0">
      <th scope="row" className="p-3 font-medium">{t`Project ${ph({ snapshotId: row.snapshot_id })}`}</th><td className="p-3">{row.n}</td>
      <td className="p-3 tabular-nums">{row.score ?? (pairwise ? t`Not compared yet` : t`No submitted score`)}</td>
      {pairwise ? <td className="p-3 tabular-nums">± {row.sigma ?? '—'}</td> : null}<td className="p-3">{row.n ? row.rank : '—'}</td>
      <td className="p-3"><StatusPill label={row.coverage_complete ? t`Complete` : t`Needs review`} tone={row.coverage_complete ? 'success' : 'warn'} />
        {row.warnings.length ? <p className="mt-2 text-muted">{row.warnings.map(judgingWarningLabel).join(', ')}</p> : null}
        {row.distribution ? <details className="mt-2"><summary className="min-h-11 cursor-pointer py-3">{t`Score distribution`}</summary>
          <ul>{Object.entries(row.distribution).map(([score, count]) => <li key={score}>{plural(count, { one: `${score}: # submitted view`, other: `${score}: # submitted views` })}</li>)}</ul></details> : null}
      </td></tr>)}</tbody>
  </table></ScrollRegion>;
}
