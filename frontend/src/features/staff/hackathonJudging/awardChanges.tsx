import { ph, t } from "@lingui/core/macro";
import { Callout } from '../../../components/ui';
import { projectName, type ProjectNames } from './projectNames';
import type { ResultState } from './types';

export type Award = { prize_id: number; snapshot_id: number; rank: number; public_requested: boolean; tie_reason: string };
export type CurrentAward = Award & { prize_name: string; title: string; paid: boolean | null; eligible?: boolean };

/** The awards of the latest result, which every correction starts from. */
export function currentAwards(result: ResultState | undefined): CurrentAward[] {
  return result?.current_awards ?? (result?.aggregates.awards ?? []).map(row => ({ ...row, tie_reason: '', prize_name: '', title: '', paid: false }));
}
export const editable = ({ prize_id, snapshot_id, rank, public_requested, tie_reason }: Award): Award => ({ prize_id, snapshot_id, rank, public_requested, tie_reason });

const same = (a: Award, b: Award) => a.prize_id === b.prize_id && a.snapshot_id === b.snapshot_id;
export function awardChanges(before: CurrentAward[], after: Award[]) {
  return { removed: before.filter(row => !after.some(next => same(row, next))),
    added: after.filter(row => !before.some(old => same(row, old))),
    changed: after.filter(row => before.some(old => same(row, old) && (old.rank !== row.rank || old.public_requested !== row.public_requested))) };
}

/** What a correction does to the announced winners, read before it is saved. */
export function AwardChanges({ before, after, names, prizeName }: { before: CurrentAward[]; after: Award[]; names: ProjectNames; prizeName: (id: number) => string }) {
  const { removed, added, changed } = awardChanges(before, after);
  const line = (row: Award) => t`${ph({ project: projectName(names, row.snapshot_id) })}: ${ph({ prize: prizeName(row.prize_id) })}, rank ${ph({ rank: row.rank })}`;
  const group = (title: string, rows: Award[]) => rows.length ? <div><p className="font-semibold">{title}</p>
    <ul className="grid gap-1 text-muted">{rows.map(row => <li key={`${row.prize_id}:${row.snapshot_id}`}>{line(row)}</li>)}</ul></div> : null;
  const paid = removed.filter(row => row.paid);
  const unknown = removed.some(row => row.paid === null);
  return <div className="mt-3 grid gap-3 text-sm text-ink">
    {!removed.length && !added.length && !changed.length ? <p>{t`The winners stay the same.`}</p> : null}
    {group(t`Awards taken away`, removed)}{group(t`Awards added`, added)}{group(t`Awards changed`, changed)}
    {paid.length ? <Callout size="inline" tone="warn" lead={t`Some of these teams were already paid.`}
      body={t`Announcing this correction opens a recovery for that money. No money moves by itself.`} /> : null}
    {unknown ? <p role="note" className="text-muted">{t({ id: "events.results.paidOutsideUnit", message: "Some of these teams are outside your unit, so you can't see whether they were paid. If they were, announcing this correction opens a recovery for that money." })}</p> : null}
    {group(t`Already paid`, paid)}
  </div>;
}
