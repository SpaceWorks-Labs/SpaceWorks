import { ph, t } from "@lingui/core/macro";
import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { ConfirmDialog, ErrorBlock, Field } from '../../../components/ui';
import { staffRequest } from '../../../lib/api';
import { judgingKey, useJudging } from './api';
import { projectName, type ProjectNames } from './projectNames';
import type { Scope } from './types';
import { LogoLoader } from '../../../components/LogoLoader';
import { isRetryable } from "../../../lib/api/errors";
import { useUnsavedDraft, useUnsavedWork } from "../../../lib/unsavedWork";

type GalleryState = { id: number | null; version: number; result_revision_id: number | null;
  entries: { id: number; version: number; snapshot_id: number; title: string; hidden: boolean }[] };
export function GalleryPublishPanel({ scope, snapshots, names, resultRevisionId }: { scope: Scope; snapshots: number[]; names: ProjectNames; resultRevisionId: number | null }) {
  const { mutate } = useJudging(scope);
  const query = useQuery({ queryKey: [...judgingKey(scope), 'gallery'], retry: false,
    queryFn: () => staffRequest<GalleryState>(`/admin/events/${scope.eventId}/gallery/`) });
  const [selected, setSelected] = useState<number[]>([]); const [reason, setReason] = useState('');
  const [amendSnapshot, setAmendSnapshot] = useState(''); const [confirm, setConfirm] = useState(false);
  // One reason may serve several changes, so it stays after a change, but it was sent.
  const [touched, setTouched] = useState(false); const sent = { onSuccess: () => setTouched(false) };
  const publication = query.data;
  useUnsavedDraft(touched, [reason, amendSnapshot]); useUnsavedWork(Boolean(publication && !publication.id && selected.length));
  const publish = () => mutate.mutate({ suffix: 'gallery/publish/', version: 0,
    fields: { snapshot_ids: selected, result_revision_id: resultRevisionId } }, { onSuccess: () => setConfirm(false) });
  if (query.isError) return <ErrorBlock error={query.error} onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} />;
  if (!publication) return <LogoLoader label={t`Loading the gallery…`} size={48} className="min-h-16 py-3" />;
  const listed = new Set(publication.entries.map(entry => entry.snapshot_id));
  return <section className="grid gap-4" aria-label={t`Gallery publication`}>
    <h3 className="title-section">{t`Project gallery`}</h3><p className="text-sm text-muted">{t`The initial selection is published once. Only team-approved metadata and individually approved files or links can appear.`}</p>
    {!publication.id ? <><fieldset className="grid gap-2" disabled={mutate.isPending}><legend className="mb-2 text-sm font-semibold">{t`Frozen projects to publish`}</legend>
      {snapshots.map(id => <label key={id} className="flex min-h-11 items-center gap-3"><input type="checkbox" checked={selected.includes(id)}
        onChange={e => setSelected(e.target.checked ? [...selected, id] : selected.filter(value => value !== id))} /><span className="break-words">{projectName(names, id)}</span></label>)}</fieldset>
      <button type="button" className="desk-button-primary min-h-11" disabled={mutate.isPending || !selected.length} onClick={() => { mutate.reset(); setConfirm(true); }}>{t`Publish gallery selection`}</button></> : <>
      <Field label={t`Publication change reason`}><textarea className="desk-input min-h-24" maxLength={2000} value={reason} onChange={e => { setTouched(true); setReason(e.target.value); }} /></Field>
      {publication.entries.map(entry => <div key={entry.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line p-3">
        <p className="text-sm">{entry.title} · {entry.hidden ? t`Hidden` : t`Selected`}</p>
        <button type="button" className="desk-button min-h-11" disabled={mutate.isPending || !reason.trim()} onClick={() => mutate.mutate({
          suffix: `gallery/entries/${entry.id}/hide/`, version: entry.version, fields: { hidden: !entry.hidden, reason } }, sent)}>{entry.hidden ? t`Unhide consented entry` : t`Hide entry`}</button>
      </div>)}
      <Field label={t`Project to add or renew`} hint={t`Choosing a project already shown publishes its newer files and text.`}><select className="desk-input min-h-11" value={amendSnapshot} onChange={e => { setTouched(true); setAmendSnapshot(e.target.value); }}>
        <option value="">{t`Choose a project`}</option>{snapshots.map(id => <option key={id} value={id}>{listed.has(id) ? t`${ph({ project: projectName(names, id) })} (already shown)` : projectName(names, id)}</option>)}</select></Field>
      <button type="button" className="desk-button min-h-11" disabled={mutate.isPending || !reason.trim() || !amendSnapshot} onClick={() => mutate.mutate({
        suffix: 'gallery/amend/', version: publication.version, fields: { snapshot_id: Number(amendSnapshot), reason } }, sent)}>{t`Publish renewed selection as an amendment`}</button>
      <button type="button" className="desk-button min-h-11" disabled={mutate.isPending || !reason.trim() || !resultRevisionId} onClick={() => mutate.mutate({
        suffix: 'gallery/correct-result/', version: publication.version, fields: { result_revision_id: resultRevisionId, reason } }, sent)}>{t`Record corrected result reference`}</button>
    </>}
    <ErrorBlock error={confirm ? null : mutate.error} />
    <ConfirmDialog open={confirm} title={t`Publish this gallery selection?`} message={t`The selected public projects will be visible immediately. New uploads require a separate, audited amendment. Teams can withdraw consent at any time.`}
      pending={mutate.isPending} error={mutate.error} onCancel={() => { setConfirm(false); mutate.reset(); }} onConfirm={publish}>
      <ul className="grid gap-1 text-sm">{selected.map(id => <li key={id}>{projectName(names, id)}</li>)}</ul></ConfirmDialog>
  </section>;
}
