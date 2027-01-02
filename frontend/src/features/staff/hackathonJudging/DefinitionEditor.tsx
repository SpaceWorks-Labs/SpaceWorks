import { ph, t } from "@lingui/core/macro";
import { MemberEmailOffNote } from '../MemberEmailOffNote';
import { NumberTextInput } from "../../../components/ui/NumberTextInput";
import { useState } from 'react';
import { ConfirmDialog, ErrorBlock, Field, Pagination } from '../../../components/ui';
import { EventTimeInput } from '../../events/EventTimeInput';
import { useAllRows, useDefinitions, useJudging } from './api';
import { RubricEditor } from './RubricEditor';
import type { Prize, Round, Scope, Track } from './types';
import { blankDraft, changedFields, draftFields, draftOf, editableDefinition, type DefinitionDraft, type DefinitionKind } from './definitionDraft';
import { RoundSettingsFields } from './RoundSettingsFields';
import { RoundStageField } from './RoundStageField';
import { BoxArt } from '../../../components/BoxSpinner';
import { useUnsavedWork } from '../../../lib/unsavedWork';
import { NumberInput } from "../../../components/ui/NumberInput";
import { useStepBackPage } from "../../../lib/useStepBackPage";

export function DefinitionEditor({ scope, pairwiseEnabled = false, timezone = 'UTC' }: { scope: Scope; pairwiseEnabled?: boolean; timezone?: string }) {
  const [kind, setKind] = useState<DefinitionKind>('tracks');
  const [id, setId] = useState(0); const [version, setVersion] = useState(0);
  const [original, setOriginal] = useState<Record<string, unknown>>({});
  const [draft, setDraft] = useState<DefinitionDraft>(blankDraft); const [message, setMessage] = useState('');
  const [page, setPage] = useState(1); const [leaving, setLeaving] = useState<(() => void) | null>(null);
  const set = (patch: Partial<DefinitionDraft>) => setDraft(current => ({ ...current, ...patch }));
  const { tracks, prizes } = useDefinitions(scope, page); const { query: rounds, mutate } = useJudging(scope, true, false, page);
  useStepBackPage(kind === 'tracks' ? tracks : kind === 'prizes' ? prizes : rounds, page, setPage);
  const allTracks = useAllRows<Track>(scope, 'tracks', kind === 'prizes');
  const sponsors = useAllRows<{ id: number; label: string; active: boolean }>(scope, 'sponsors', kind === 'prizes');
  const countRows = (kind === 'tracks' ? tracks.data?.count : kind === 'prizes' ? prizes.data?.count : rounds.data?.count) ?? 0;
  const rows = kind === 'tracks' ? tracks.data?.results : kind === 'prizes' ? prizes.data?.results : rounds.data?.results;
  const fields = draftFields(kind, draft);
  const dirty = Object.keys(changedFields(id ? original : draftFields(kind, blankDraft()), fields)).length > 0;
  useUnsavedWork(dirty);
  /** Another record or type replaces what is typed, so ask first when something would be lost. */
  const guarded = (go: () => void) => { if (dirty) setLeaving(() => go); else go(); };
  const loadRecord = (row: Track | Prize | Round | undefined) => {
    setId(row?.id ?? 0); setVersion(row?.version ?? 0); setMessage('');
    setOriginal(row ? editableDefinition(row) : {}); setDraft(row ? draftOf(row) : blankDraft());
  };
  const changeKind = (next: DefinitionKind) => { setKind(next); setPage(1); loadRecord(undefined); };
  const reload = async () => {
    if (kind === 'tracks') loadRecord((await tracks.refetch()).data?.results.find(row => row.id === id));
    else if (kind === 'prizes') loadRecord((await prizes.refetch()).data?.results.find(row => row.id === id));
    else loadRecord((await rounds.refetch()).data?.results.find(row => row.id === id));
  };
  const { mode } = draft;
  return <form className="grid gap-4" onSubmit={event => {
    event.preventDefault();
    const changes = id ? changedFields(original, fields) : fields;
    if (id && !Object.keys(changes).length) { setMessage(t`No changes to save.`); return; }
    mutate.mutate({ suffix: `${kind}/${id ? `${id}/` : ''}`, version, fields: changes, method: id ? 'PATCH' : 'POST' }, {
      onSuccess: result => { setId(result.id); setVersion(result.version); setOriginal(fields); setMessage(t`Definition saved.`); },
    });
  }}>
    <h3 className="title-section">{t`Tracks, prizes and judging rounds`}</h3>
    <Field label={t`Definition type`}><select className="desk-input min-h-11" value={kind} disabled={mutate.isPending}
      onChange={e => { const next = e.target.value as DefinitionKind; guarded(() => changeKind(next)); }}>
      <option value="tracks">{t`Track`}</option><option value="prizes">{t`Prize`}</option><option value="judging-rounds">{t`Judging round`}</option>
    </select></Field>
    <Pagination page={page} count={countRows} pageSize={24} totalPages={Math.ceil(countRows / 24)} onChange={setPage} disabled={mutate.isPending} />
    <Field label={t`Create or edit`}><select className="desk-input min-h-11" value={id} disabled={mutate.isPending}
      onChange={e => { const next = rows?.find(row => row.id === Number(e.target.value)); guarded(() => loadRecord(next)); }}>
      <option value={0}>{t`Create new`}</option>{rows?.map(row => <option key={row.id} value={row.id}>{'name' in row ? row.name : row.key}</option>)}
    </select></Field>
    <Field label={kind === 'judging-rounds' ? t`Round key` : t`Name`}><input className="desk-input min-h-11" required maxLength={kind === 'judging-rounds' ? 64 : 160}
      value={draft.name} onChange={e => set({ name: e.target.value })} /></Field>
    {kind !== 'judging-rounds' ? <Field label={t`Public description`}><textarea className="desk-input min-h-24" maxLength={4000} value={draft.description} onChange={e => set({ description: e.target.value })} /></Field> : null}
    {kind === 'tracks' ? <Field label={t`Track capacity (0 means unlimited)`}><NumberInput className="desk-input min-h-11" min={0} max={100000} value={draft.capacity} onChange={next => set({ capacity: next })} /></Field> : null}
    {kind === 'prizes' ? <>
      <Field label={t`Track`}><select className="desk-input min-h-11" value={draft.track} onChange={e => set({ track: e.target.value })}><option value="">{t`All event tracks`}</option>
        {allTracks.data?.map(row => <option key={row.id} value={row.id}>{row.name}</option>)}</select></Field>
      <Field label={t`Sponsor (optional)`}><select className="desk-input min-h-11" value={draft.sponsor} onChange={e => set({ sponsor: e.target.value })}><option value="">{t`No sponsor`}</option>
        {sponsors.data?.filter(row => row.active || String(row.id) === draft.sponsor).map(row => <option key={row.id} value={row.id}>{row.label}</option>)}</select></Field>
      <Field label={t`Award slots`}><NumberInput className="desk-input min-h-11" min={1} max={100} value={draft.count} onChange={next => set({ count: next })} /></Field>
      <label className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={draft.sponsorProposal} onChange={e => set({ sponsorProposal: e.target.checked })} />{t`Allow the assigned sponsor to propose a winner`}</label>
      <Field label={t`Prize amount per winner (optional)`} hint={t`Paid by hand and recorded as a payout; never paid automatically.`}><NumberTextInput money className="desk-input min-h-11" value={draft.amount} onChange={text => set({ amount: text })} /></Field>
    </> : null}
    {kind === 'judging-rounds' ? <>
      <Field label={t`Scoring method`}><select className="desk-input min-h-11" value={mode} onChange={e => set({ mode: e.target.value })}>
        <option value="weighted_1_5">{t`Weighted 1–5 rubric`}</option><option value="top3">{t`Top-three stack ranking`}</option>
        {pairwiseEnabled || mode === 'pairwise' ? <option value="pairwise" disabled={!pairwiseEnabled}>{t`Pairwise comparison`}</option> : null}</select></Field>
      {mode === 'pairwise' ? <p className="text-sm text-muted">{t`Judges see one project at a time and say whether it beat the one before. The ranking is calculated from every valid comparison; no rubric is used.`}</p> : null}
      <Field label={t`Required nonconflicted reviews per project`}><NumberInput className="desk-input min-h-11" min={3} max={20} value={draft.views} onChange={next => set({ views: next })} /></Field>
      <RoundSettingsFields value={draft.settings} onChange={settings => set({ settings })} judges={rounds.data?.judges ?? []} roundId={id} />
      <MemberEmailOffNote makerspaceId={scope.makerspaceId} family="events" />
      <RoundStageField eventId={scope.eventId} value={draft.stageId} onChange={stageId => set({ stageId })} locked={Boolean(id) && draft.roundState !== 'draft'} />
      <EventTimeInput key={`opens-${kind}-${id}`} label={t`Opens at (optional)`} value={draft.opensAt} timeZone={timezone} onChange={opensAt => set({ opensAt })} />
      <EventTimeInput key={`closes-${kind}-${id}`} label={t`Closes at (optional)`} value={draft.closesAt} timeZone={timezone} onChange={closesAt => set({ closesAt })} />
      <Field label={t`Minutes per project view`}><NumberInput className="desk-input min-h-11" min={1} max={120} value={draft.minutesPerView} onChange={next => set({ minutesPerView: next })} /></Field>
      <Field label={t`Judging window in minutes`}><NumberInput className="desk-input min-h-11" min={1} max={1440} value={draft.judgingMinutes} onChange={next => set({ judgingMinutes: next })} /></Field>
      {mode === 'weighted_1_5' ? <><Field label={t`Final ranking normalization`}><select className="desk-input min-h-11" value={draft.normalization} onChange={e => set({ normalization: e.target.value })}>
        <option value="none">{t`Weighted average`}</option><option value="zscore">{t`Judge z-score (includes low-sample warnings)`}</option></select></Field>
        <RubricEditor value={draft.criteria} onChange={criteria => set({ criteria })} disabled={mutate.isPending} /></> : null}
      {mode === 'pairwise' ? <><Field label={t`What “better” means (shown to judges)`}><textarea className="desk-input min-h-20" maxLength={500} value={draft.guidance} onChange={e => set({ guidance: e.target.value })} /></Field>
        <details><summary className="min-h-11 cursor-pointer py-3 font-semibold">{t`Advanced`}</summary>
          <Field label={t`Random picks: ${ph({ exploration: Math.round(Number(draft.exploration) * 100) })}%`} hint={t`Share of next projects picked at random among those still needing comparisons.`}>
            <input className="min-h-11 w-full" type="range" min={0} max={0.3} step={0.05} value={draft.exploration} onChange={e => set({ exploration: Number(e.target.value).toFixed(2) })} /></Field></details></> : null}
    </> : null}
    <ErrorBlock error={mutate.error || tracks.error || prizes.error || rounds.error || allTracks.error || sponsors.error} />
    {mutate.error ? <div className="grid gap-2"><p className="text-sm text-muted">{t`Your edits are still here. Review the saved version before reapplying a changed definition.`}</p>
      <button className="desk-button min-h-11" type="button" onClick={() => void reload()}>{t`Discard my edits and reload the saved definition`}</button></div> : null}
    <p role="status" className="text-sm text-muted">{message}</p>
    <button className="desk-button-primary min-h-11" disabled={mutate.isPending} type="submit">{mutate.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Save definition`}</button>
    <ConfirmDialog open={leaving !== null} title={t`Discard what you typed?`} message={t`Your unsaved changes to this definition will be lost.`} confirmLabel={t`Discard changes`} cancelLabel={t`Keep editing`}
      tone="danger" onCancel={() => setLeaving(null)} onConfirm={() => { leaving?.(); setLeaving(null); }} />
  </form>;
}
