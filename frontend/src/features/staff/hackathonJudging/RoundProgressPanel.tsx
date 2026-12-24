import { formatDateTime } from "../../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { ErrorBlock, Field } from '../../../components/ui';
import { useRoundProgress } from './l21bApi';
import { judgeName } from './judges';
import { projectName, projectNames } from './projectNames';
import type { Round, Scope } from './types';
import { LogoLoader } from '../../../components/LogoLoader';
import { isRetryable } from "../../../lib/api/errors";
import { ScrollRegion } from "../../../components/ui/ScrollRegion";

const outlierText = (rule: 'two_sd' | 'spread_25', row: { project: string; judge: string; score: string | number; mean: string | number }) => rule === 'two_sd'
  ? t`${ph({ project: row.project })}: ${ph({ judge: row.judge })} scored ${ph({ score: row.score })} (mean ${ph({ mean: row.mean })}), more than two standard deviations from the project's mean`
  : t`${ph({ project: row.project })}: ${ph({ judge: row.judge })} scored ${ph({ score: row.score })} (mean ${ph({ mean: row.mean })}), more than 25 points from another judge`;

/** Live judging progress for one round: below-target projects, judge completion, outliers, stale drafts. */
export function RoundProgressPanel({ scope, rounds }: { scope: Scope; rounds: Round[] }) {
  const live = rounds.filter(round => round.state !== 'draft');
  const [chosen, setChosen] = useState(0);
  // Derived, never copied: the rounds arrive after the first render, and the chosen one can leave the list.
  const roundId = (live.find(round => round.id === chosen) ?? live[0])?.id ?? 0;
  const query = useRoundProgress(scope, roundId);
  const data = query.data;
  const projects = projectNames(rounds);
  const judges = new Map((data?.judges ?? []).map(row => [row.judge_role_assignment_id, row.name] as const));
  return <section className="grid gap-4" aria-label={t`Judging progress`}>
    <h3 className="title-section">{t`Judging progress`}</h3>
    {!live.length ? <p className="text-sm text-muted">{t`Progress appears once a round is open.`}</p> : <Field label={t`Round`}>
      <select className="desk-input min-h-11" value={roundId} onChange={e => setChosen(Number(e.target.value))}>
        {live.map(round => <option key={round.id} value={round.id}>{round.key}</option>)}</select></Field>}
    {query.isLoading ? <LogoLoader label={t`Loading progress…`} size={48} className="min-h-16 py-3" /> : null}
    <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />
    {data ? <div className="grid gap-5">
      <div><h4 className="font-semibold">{t`Below the review target (${ph({ target: data.target })})`}</h4>
        {data.below_target.length ? <ul className="grid gap-1 text-sm">{data.below_target.map(row =>
          <li key={row.snapshot_id}>{t`${ph({ title: row.title })}: ${ph({ reviews: row.reviews })} of ${ph({ target: row.target })} reviews`}</li>)}</ul>
          : <p className="text-sm text-muted">{t`Every project has reached the target.`}</p>}</div>
      <ScrollRegion label={t`Per-judge completion`}><table className="w-full text-left text-sm"><caption className="sr-only">{t`Per-judge completion`}</caption>
        <thead><tr><th scope="col">{t`Judge`}</th><th scope="col">{t`Submitted`}</th><th scope="col">{t`Assigned`}</th><th scope="col">{t`Recused or skipped`}</th><th scope="col">{t`Done`}</th></tr></thead>
        <tbody>{data.judges.map(row => <tr key={row.judge_role_assignment_id}><th scope="row">{judgeName(judges, row.judge_role_assignment_id)}</th>
          <td>{row.submitted}</td><td>{row.assigned}</td><td>{row.withdrawn}</td><td>{row.completion}%</td></tr>)}</tbody></table></ScrollRegion>
      <div><h4 className="font-semibold">{t`Scores to check`}</h4>
        {data.outliers.length ? <ul className="grid gap-1 text-sm">{data.outliers.map((row, index) =>
          <li key={index}>{outlierText(row.rule, { project: projectName(projects, row.snapshot_id), judge: judgeName(judges, row.judge_role_assignment_id), score: row.score, mean: row.project_mean })}</li>)}</ul>
          : <p className="text-sm text-muted">{t`No outlier scores.`}</p>}</div>
      <div><h4 className="font-semibold">{t`Drafts saved but not submitted for over a day`}</h4>
        {data.stale_drafts.length ? <ul className="grid gap-1 text-sm">{data.stale_drafts.map(row =>
          <li key={row.assignment_id}>{t`${ph({ judge: judgeName(judges, row.judge_role_assignment_id) })}: ${ph({ project: projectName(projects, row.snapshot_id) })}, saved ${ph({ savedAt: formatDateTime(row.saved_at) })}`}</li>)}</ul>
          : <p className="text-sm text-muted">{t`No stale drafts.`}</p>}</div>
    </div> : null}
  </section>;
}
