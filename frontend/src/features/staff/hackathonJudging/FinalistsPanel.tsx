import { ph, plural, t } from "@lingui/core/macro";
import { useState } from 'react';
import { Trophy } from 'lucide-react';
import { ConfirmDialog, EmptyState, ErrorBlock, Field, StatusPill } from '../../../components/ui';
import { useFinalists, type FinalistAdvance, type FinalistPreview, type FinalistSelection } from './l21bApi';
import { projectName, projectNames } from './projectNames';
import type { Round, Scope } from './types';
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { NumberInput } from "../../../components/ui/NumberInput";
import { useBlankNumberCheck } from "../../../components/ui/BlankNumberCheck";

/** Advance finalists from a finalized round into a draft round, then publish them separately. */
export function FinalistsPanel({ scope, rounds }: { scope: Scope; rounds: Round[] }) {
  const { list, preview, apply, publish } = useFinalists(scope, true); const blank = useBlankNumberCheck();
  const finalized = rounds.filter(round => round.state === 'finalized');
  const drafts = rounds.filter(round => round.state === 'draft');
  const [source, setSource] = useState(0); const [target, setTarget] = useState(0);
  const [mode, setMode] = useState<'top_n' | 'manual'>('top_n'); const [topN, setTopN] = useState(5);
  const [picked, setPicked] = useState<number[]>([]); const [plan, setPlan] = useState<FinalistPreview | null>(null);
  const selection = (): FinalistSelection => ({ source_round_id: source, target_round_id: target, selection: mode,
    ...(mode === 'top_n' ? { top_n: topN } : { snapshot_ids: picked }) });
  const [confirm, setConfirm] = useState<'advance' | { publish: FinalistAdvance } | null>(null);
  const names = projectNames(rounds);
  const candidates = finalized.find(round => round.id === source)?.rows ?? [];
  const publishing = confirm && confirm !== 'advance' ? confirm.publish : null;
  const close = () => { setConfirm(null); apply.reset(); publish.reset(); };
  const run = () => {
    if (publishing) publish.mutate({ advance: publishing.id, version: rounds.find(round => round.id === publishing.target_round_id)?.version ?? 0 }, { onSuccess: close });
    else if (plan && targetRound) apply.mutate({ selection: selection(), fingerprint: plan.fingerprint, version: targetRound.version }, { onSuccess: () => { setPlan(null); close(); } });
  };
  const targetRound = drafts.find(round => round.id === target);
  const busy = preview.isPending || apply.isPending || publish.isPending;
  return <section className="grid gap-4" aria-label={t`Finalists`}>
    <div className="flex items-start gap-3"><Trophy className="mt-1 text-accent-ink" aria-hidden="true" /><div>
      <h3 className="title-section">{t`Finalists`}</h3>
      <p className="text-sm text-muted">{t`Advance the top projects of a finished round into the next one. Disqualified and withdrawn projects never advance. Results and prizes come from the final round.`}</p></div></div>
    <ErrorBlock error={list.error || preview.error || (confirm ? null : apply.error || publish.error)} />
    {!finalized.length || !drafts.length ? <LiveStatus className="text-sm text-muted">{t`Finalize a round and create a draft round for the finalists first.`}</LiveStatus> : <fieldset className="grid gap-3 rounded-xl border border-line p-4" disabled={busy}>
      <legend className="px-1 font-semibold">{t`Choose finalists`}</legend>
      <Field label={t`From finalized round`}><select className="desk-input min-h-11" value={source} onChange={e => { setSource(Number(e.target.value)); setPicked([]); setPlan(null); }}>
        <option value={0}>{t`Choose a round`}</option>{finalized.map(round => <option key={round.id} value={round.id}>{round.key}</option>)}</select></Field>
      <Field label={t`Into draft round`}><select className="desk-input min-h-11" value={target} onChange={e => { setTarget(Number(e.target.value)); setPlan(null); }}>
        <option value={0}>{t`Choose a round`}</option>{drafts.filter(round => round.id !== source).map(round => <option key={round.id} value={round.id}>{round.key}</option>)}</select></Field>
      <Field label={t`How to choose`}><select className="desk-input min-h-11" value={mode} onChange={e => { setMode(e.target.value as 'top_n' | 'manual'); setPlan(null); }}>
        <option value="top_n">{t`Top projects by rank`}</option><option value="manual">{t`Hand-picked projects`}</option></select></Field>
      {mode === 'top_n' ? <Field label={t`How many advance`} hint={t`Projects tied at the cutoff all advance.`}><NumberInput className="desk-input min-h-11" min={1} max={500} value={topN} onChange={next => { setTopN(next); setPlan(null); }} /></Field>
        : <fieldset className="grid gap-1"><legend className="text-sm font-semibold">{t`Projects to advance`}</legend>
          {!candidates.length ? <p className="text-sm text-muted">{t`Choose the finalized round first.`}</p> : null}
          {candidates.map(row => <label key={row.snapshot_id} className="flex min-h-11 items-center gap-3 text-sm"><input type="checkbox" checked={picked.includes(row.snapshot_id)}
            onChange={e => { setPicked(e.target.checked ? [...picked, row.snapshot_id] : picked.filter(id => id !== row.snapshot_id)); setPlan(null); }} />
            <span className="break-words">{row.n ? `#${row.rank} · ` : ''}{projectName(names, row.snapshot_id)}</span></label>)}</fieldset>}
      {blank.note}
      <div className="flex flex-wrap gap-2">
        <button type="button" className="desk-button min-h-11" disabled={!source || !target || (mode === 'manual' && !picked.length)} aria-describedby={blank.describedBy}
          onClick={event => { if (blank.ready(mode === 'top_n' && Number.isNaN(topN), event)) preview.mutate(selection(), { onSuccess: setPlan }); }}>{t`Preview finalists`}</button>
        <button type="button" className="desk-button-primary min-h-11" disabled={!plan || !targetRound || !plan.finalists.length}
          onClick={() => { apply.reset(); setConfirm('advance'); }}>{t`Advance these finalists`}</button>
      </div>
      {plan ? <LiveStatus as="div" className="grid gap-2"><p className="text-sm">{plural(ph({ finalistsCount: plan.finalists.length }), { one: '# project advances.', other: '# projects advance.' })}{plan.tied_at_cutoff ? t` Projects tied at the cutoff are all included.` : ''}</p>
        <ol className="grid gap-1 text-sm">{plan.finalists.map(row => <li key={row.snapshot_id}>{row.source_rank ? `#${row.source_rank} · ` : ''}{row.title}</li>)}</ol></LiveStatus> : null}
    </fieldset>}
    {!list.isLoading && !list.error && !list.data?.count ? <EmptyState title={t`No finalists yet`} description={t`Advanced finalists appear here, ready to publish.`} /> : null}
    {list.data?.results.map(row => <article key={row.id} className="grid gap-2 rounded-xl border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold">{plural(ph({ finalistsCount: row.finalists.length }), { one: '# finalist', other: '# finalists' })}</p>
        <StatusPill label={row.published_at ? t`Published` : row.current ? t`Current` : t`Replaced`} /></div>
      <ol className="grid gap-1 text-sm">{row.finalists.map(item => <li key={item.snapshot_id}>{item.title}</li>)}</ol>
      {row.allowed_actions.includes('publish') ? <button type="button" className="desk-button-primary min-h-11 justify-self-start" disabled={busy}
        onClick={() => { publish.reset(); setConfirm({ publish: row }); }}>{t`Publish finalists`}</button> : null}
    </article>)}
    <ConfirmDialog open={confirm !== null} pending={busy} error={apply.error || publish.error} onCancel={close} onConfirm={run}
      title={publishing ? t`Publish these finalists?` : t`Advance these finalists?`} confirmLabel={publishing ? t`Publish finalists` : t`Advance these finalists`}
      message={publishing ? t`The finalists become public, and every team is told if the finalists email is on. This cannot be taken back.`
        : t`${ph({ roundKey: targetRound?.key ?? '' })} will judge only these projects.`}>
      <ul className="grid gap-1 text-sm">{(publishing ?? plan)?.finalists.map(row => <li key={row.snapshot_id}>{row.title}</li>)}</ul>
    </ConfirmDialog>
  </section>;
}
