import { ph, t } from "@lingui/core/macro";
import { useEffect, useState } from 'react';
import { ConfirmDialog, ErrorBlock, Field, StatusPill } from '../../../components/ui';
import { useAllRows, useJudging } from './api';
import { AwardChanges, currentAwards, editable, type Award } from './awardChanges';
import { CoverageTable } from './CoverageTable';
import { GalleryPublishPanel } from './GalleryPublishPanel';
import { IntegrityFlag } from './IntegrityFlag';
import { projectName, projectNames } from './projectNames';
import type { Prize, ResultRow, Round, Scope } from './types';
import { isRetryable } from "../../../lib/api/errors";
import { NumberInput, hasBlankNumber } from "../../../components/ui/NumberInput";
import { useBlankNumberCheck } from "../../../components/ui/BlankNumberCheck";
import { useUnsavedDraft, useUnsavedWork } from "../../../lib/unsavedWork";

type PreviewRound = { id: number; rows: ResultRow[] };

const resultStateLabel = (state: string | undefined) => state === 'published' ? t`Announced` : state === 'finalized' ? t`Finalized` : t`Draft`;
export function ResultsPanel({ scope, rounds, galleryEnabled = false }: { scope: Scope; rounds: Round[]; galleryEnabled?: boolean }) {
  const { result, mutate } = useJudging(scope, true, true); const prizes = useAllRows<Prize>(scope, 'prizes'); const blank = useBlankNumberCheck();
  const [selected, setSelected] = useState<number[]>([]); const [awards, setAwards] = useState<Award[]>([]);
  const [integrity, setIntegrity] = useState(false); const [reason, setReason] = useState('');
  const [preview, setPreview] = useState(''); const [previewRounds, setPreviewRounds] = useState<PreviewRound[]>([]); const [confirm, setConfirm] = useState<'finalize' | 'publish' | 'unpublish' | null>(null);
  // The result version this form was filled from: a correction starts from its winners and is refused if it moved on.
  const [loaded, setLoaded] = useState(0); const [touched, setTouched] = useState(false);
  useUnsavedDraft(touched, [selected, awards]); useUnsavedWork(Boolean(reason));
  const current = result.data; const before = currentAwards(current);
  const load = () => { setSelected((current?.aggregates.rounds ?? []).map(row => row.round_id)); setAwards(before.map(editable)); setLoaded(current?.version ?? 0); setTouched(false); };
  useEffect(() => { if (current?.version && current.version !== loaded && !touched) load(); }, [current, loaded, touched]); // eslint-disable-line react-hooks/exhaustive-deps
  const prizeName = (id: number) => prizes.data?.find(prize => prize.id === id)?.name ?? before.find(row => row.prize_id === id)?.prize_name ?? t`Prize ${id}`;
  const names = new Map([...before.filter(row => row.title).map(row => [row.snapshot_id, row.title] as const), ...projectNames(rounds)]);
  const roundName = (id: number) => rounds.find(round => round.id === id)?.key ?? t`Round ${id}`;
  const version = current?.version ?? 0;
  const snapshots = [...new Set(rounds.filter(row => selected.includes(row.id)).flatMap(row => row.rows.map(row => row.snapshot_id)))];
  // A published winner stays choosable even when its project left the calculation, so the row shows who it is.
  const choices = [...new Set([...snapshots, ...awards.map(row => row.snapshot_id).filter(Boolean)])];
  const change = (next: Award[]) => { setTouched(true); setAwards(next); };
  const update = (index: number, patch: Partial<Award>) => change(awards.map((row, i) => i === index ? { ...row, ...patch } : row));
  const saved = (action: string) => action === 'unpublish' ? t`Results withdrawn from the public page. Announce again when ready; nobody is emailed twice.`
    : action === 'publish' ? t`Results announced.` : t`Result saved.`;
  const submit = (action: 'finalize' | 'publish' | 'preview' | 'unpublish') => {
    const suffix = action === 'finalize' && version ? 'correct' : action;
    const fields = action === 'publish' ? { result_revision_id: current?.id } : action === 'preview' ? { round_ids: selected } : action === 'unpublish' ? {} : {
      round_ids: selected, awards: awards.map(row => row.tie_reason.trim() ? row : { prize_id: row.prize_id, snapshot_id: row.snapshot_id, rank: row.rank, public_requested: row.public_requested }),
      integrity_reviewed: integrity, ...(version && before.length && !awards.length ? { no_awards: true } : {}), ...(reason.trim() ? { reason: reason.trim() } : {}),
    };
    mutate.mutate({ suffix: `results/${suffix}/`, version: action === 'finalize' && version ? loaded : version, fields }, {
      onSuccess: response => {
        setConfirm(null); if (action === 'finalize') { setTouched(false); setReason(''); }
        // The preview answers each selected round's calculation; it is shown as the same table the rounds use.
        setPreviewRounds(action === 'preview' ? (response.rounds as PreviewRound[] | undefined) ?? [] : []);
        setPreview(action === 'preview' ? t`Calculations preview. Nothing is frozen until you finalize.` : saved(action));
      },
    });
  };
  const clearsAll = confirm === 'finalize' && version > 0 && before.length > 0 && !awards.length;
  if (result.isError) return <ErrorBlock error={result.error} onRetry={isRetryable(result.error) ? () => void result.refetch() : undefined} />;
  return <section className="grid gap-4 border-t border-line pt-6" aria-label={t`Result publication`}>
    <div className="flex flex-wrap items-center gap-3"><h3 className="title-section">{t`Finalize and announce results`}</h3>
      <StatusPill label={resultStateLabel(current?.state)} tone={current?.state === 'published' ? 'success' : 'neutral'} /></div>
    <p className="text-sm text-muted">{t`Finalizing freezes the calculations and awards. Announcing is a separate action. Corrections create a new revision.`}</p>
    {current?.sponsor_proposals?.length ? <div className="grid gap-2 rounded-xl border border-line p-3"><h4 className="font-semibold">{t`Sponsor winner proposals`}</h4>
      <p className="text-sm text-muted">{t`These are suggestions. The full event manager selects the final awards.`}</p>
      <ul>{current.sponsor_proposals.map(proposal => <li key={proposal.id} className="text-sm">{t`${ph({ prizeName: prizeName(proposal.prize_id) })} · ${ph({ project: projectName(names, proposal.submission_snapshot_id) })}`}</li>)}</ul>
    </div> : null}
    <fieldset className="grid gap-2" disabled={mutate.isPending}><legend className="mb-2 text-sm font-semibold">{t`Rounds to include`}</legend>
      {rounds.filter(row => row.state === 'finalized').map(row => <label key={row.id} className="flex min-h-11 items-center gap-3">
        <input type="checkbox" checked={selected.includes(row.id)} onChange={e => { setTouched(true); setSelected(e.target.checked ? [...selected, row.id] : selected.filter(id => id !== row.id)); }} />{row.key}</label>)}
    </fieldset>
    {version && loaded !== version ? <p className="text-sm text-warn-ink">{t`The result changed since you started this correction.`}{' '}
      <button type="button" className="desk-button min-h-11" onClick={load}>{t`Start again from the current winners`}</button></p> : null}
    {awards.map((row, index) => <fieldset key={index} className="grid gap-3 rounded-xl border border-line p-4" disabled={mutate.isPending}>
      <legend className="px-1 font-semibold">{t`Award ${ph({ number: index + 1 })}`}</legend>
      <Field label={t`Prize`}><select className="desk-input min-h-11" value={row.prize_id} onChange={e => update(index, { prize_id: Number(e.target.value) })}>
        <option value={0}>{t`Choose a prize`}</option>{prizes.data?.map(prize => <option key={prize.id} value={prize.id}>{prize.name}</option>)}</select></Field>
      <Field label={t`Winning frozen project`}><select className="desk-input min-h-11" value={row.snapshot_id} onChange={e => update(index, { snapshot_id: Number(e.target.value) })}>
        <option value={0}>{t`Choose a project`}</option>{choices.map(id => <option key={id} value={id}>{projectName(names, id)}</option>)}</select></Field>
      {before.some(old => old.snapshot_id === row.snapshot_id && old.eligible === false)
        ? <p className="text-sm text-warn-ink">{t`This project can no longer win. Choose another or remove this award.`}</p> : null}
      <Field label={t`Prize rank`}><NumberInput className="desk-input min-h-11" min={1} max={100} value={row.rank} onChange={next => update(index, { rank: next })} /></Field>
      <Field label={t`Tie selection reason (when tied)`}><textarea className="desk-input min-h-24" maxLength={2000} value={row.tie_reason} onChange={e => update(index, { tie_reason: e.target.value })} /></Field>
      <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={row.public_requested} onChange={e => update(index, { public_requested: e.target.checked })} />{t`Include in the public award list when the team has opted in`}</label>
      <button className="desk-button min-h-11" type="button" onClick={() => change(awards.filter((_, i) => i !== index))}>{t`Remove award ${ph({ number: index + 1 })}`}</button>
    </fieldset>)}
    <button className="desk-button min-h-11" type="button" disabled={mutate.isPending} onClick={() => change([...awards, { prize_id: 0, snapshot_id: 0, rank: 1, public_requested: false, tie_reason: '' }])}>{t`Add award`}</button>
    <IntegrityFlag scope={scope} snapshotIds={snapshots} />
    <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={integrity} onChange={e => setIntegrity(e.target.checked)} />{t`I reviewed integrity flags and coverage exceptions`}</label>
    {version > 0 ? <Field label={t`Correction reason`}><textarea className="desk-input min-h-24" maxLength={2000} value={reason} onChange={e => setReason(e.target.value)} /></Field> : null}
    {blank.note}
    <div className="flex flex-wrap gap-2">
      <button type="button" className="desk-button min-h-11" disabled={mutate.isPending || !selected.length} aria-describedby={blank.describedBy} onClick={event => { if (blank.ready(hasBlankNumber(awards), event)) submit('preview'); }}>{t`Preview calculations`}</button>
      <button type="button" className="desk-button-primary min-h-11" disabled={mutate.isPending || !selected.length || !integrity || (version > 0 && !reason.trim())} aria-describedby={blank.describedBy} onClick={event => { if (!blank.ready(hasBlankNumber(awards), event)) return; mutate.reset(); setConfirm('finalize'); }}>{version ? t`Create result correction` : t`Finalize results`}</button>
      <button type="button" className="desk-button-primary min-h-11" disabled={mutate.isPending || !version || current?.state === 'published'} onClick={() => { mutate.reset(); setConfirm('publish'); }}>{t`Announce results`}</button>
      {current?.state === 'published' ? <button type="button" className="desk-button-danger-outline min-h-11" disabled={mutate.isPending}
        onClick={() => { mutate.reset(); setConfirm('unpublish'); }}>{t`Withdraw announcement`}</button> : null}
    </div>
    <ErrorBlock error={confirm ? null : mutate.error} /><p className="break-words text-sm text-muted" role="status">{preview}</p>
    {previewRounds.map(round => <section key={round.id} className="grid gap-2" aria-label={t`Preview for ${ph({ roundName: roundName(round.id) })}`}>
      <h4 className="font-semibold">{roundName(round.id)}</h4><CoverageTable rows={round.rows} pairwise={rounds.find(row => row.id === round.id)?.mode === 'pairwise'} /></section>)}
    {mutate.error ? <p className="text-sm text-muted">{t`Your selections are retained. Refresh the server revision before reapplying a stale change.`}</p> : null}
    {galleryEnabled ? <GalleryPublishPanel scope={scope} snapshots={[...new Set(rounds.flatMap(row => row.rows.map(row => row.snapshot_id)))]} names={names} resultRevisionId={current?.id ?? null} /> : null}
    <ConfirmDialog open={confirm !== null} title={confirm === 'publish' ? t`Announce these results?` : confirm === 'unpublish' ? t`Withdraw the announced results?` : t`Freeze this result revision?`}
      message={confirm === 'publish' ? t`Participants will be notified. The first announcement starts the file-retention deadline; later corrections do not extend it.`
        : confirm === 'unpublish' ? t`The results leave the public page and any announcement email not yet sent is cancelled. The frozen revision stays. Prizes already claimed or paid block this.`
        : t`Review selected rounds, prize assignments and tie reasons. This revision becomes immutable.`}
      tone={confirm === 'unpublish' || clearsAll ? 'danger' : 'default'} confirmLabel={confirm === 'unpublish' ? t`Withdraw results` : clearsAll ? t`Take away every award` : undefined}
      pending={mutate.isPending} error={mutate.error} onCancel={() => { setConfirm(null); mutate.reset(); }} onConfirm={() => confirm && submit(confirm)}>
      {confirm === 'finalize' && version ? <AwardChanges before={before} after={awards} names={names} prizeName={prizeName} /> : null}
    </ConfirmDialog>
  </section>;
}
