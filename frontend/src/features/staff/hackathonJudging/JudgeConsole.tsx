import { ph, plural, t } from "@lingui/core/macro";
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { DetailLayout } from '../../../components/layouts';
import { ConfirmDialog, EmptyState, ErrorBlock, ErrorText, Field, Pagination, StatusPill } from '../../../components/ui';
import { isMissing, judgingKey, useAssignments, useSubmitAssignment } from './api';
import { draftPlace, useJudgeDraft } from './judgeDraft';
import { useUnsavedChanges } from '../../events/stagedForms/UnsavedChanges';
import { PairwiseDesk } from './PairwiseDesk';
import { finishesProject, ScoreNextBar } from './ScoreNextBar';
import { JudgeListFilters, type JudgeFilters, STATE_LABELS } from './JudgeListFilters';
import { PrivateProgrammeBoundary } from '../../events/hackathonGallery/PrivateProgrammeBoundary';
import { StructuredApiError } from '../../../lib/api';
import type { Assignment, Scope } from './types';
import { isRetryable } from "../../../lib/api/errors";
import { useStepBackPage } from "../../../lib/useStepBackPage";
import { formatLocale } from "../../../lib/format";

function JudgeConsoleContent({ scope, renderAssets, pairwiseEnabled = false, timezone = 'UTC' }: { scope: Scope; renderAssets: (assetIds: number[]) => ReactNode;
  pairwiseEnabled?: boolean; timezone?: string }) {
  const [page, setPage] = useState(1); const [filters, setFilters] = useState<JudgeFilters>({ state: '', q: '' });
  const client = useQueryClient();
  const { query, closed } = useAssignments(scope, page, filters);
  useStepBackPage(query, page, setPage);
  const [resets, setResets] = useState<Record<number, number>>({});
  const [scoring, setScoring] = useState<number | null>(null);
  const [dirty, setDirty] = useState<ReadonlySet<number>>(new Set()); const [lost, setLost] = useState<unknown>(null);
  const [leaving, setLeaving] = useState<{ go: () => void; next?: boolean } | null>(null); const [filterKey, setFilterKey] = useState(0);
  const discards = useRef(new Map<number, () => void>());
  const mark = useCallback((id: number, on: boolean, discard?: () => void) => {
    if (on && discard) discards.current.set(id, discard); else discards.current.delete(id);
    setDirty(current => {
      if (current.has(id) === on) return current;
      const next = new Set(current); if (on) next.add(id); else next.delete(id); return next; }); }, []);
  // The project "Score next" has open counts under its own (negative) key: the list may hold the same project.
  const markNext = useCallback((id: number, on: boolean, discard?: () => void) => mark(-id, on, discard), [mark]);
  const unsent = dirty.size > 0; const unsentInList = [...dirty].some(id => id > 0);
  useUnsavedChanges(unsent);
  /** Another page or filter takes the cards away with their unsent scores, so ask first. */
  const guarded = useCallback((go: () => void) => { if (unsentInList) setLeaving({ go }); else go(); }, [unsentInList]);
  /** Stopping, or another round, only takes the project of "Score next" away. */
  const guardedNext = useCallback((go: () => void) => { if ([...dirty].some(id => id < 0)) setLeaving({ go, next: true }); else go(); }, [dirty]);
  const filter = useCallback((next: JudgeFilters) => guarded(() => { setFilters(next); setPage(1); }), [guarded]);
  const filtered = !!(filters.state || filters.q.trim());
  /** The answer to the question was "leave them": the device forgets them too. */
  const leave = () => {
    for (const [id, discard] of [...discards.current]) if (leaving?.next ? id < 0 : id > 0) discard();
    leaving?.go(); setLeaving(null);
  };
  // A list that was read once stays when a later reload fails: an error page here would take the typed scores with it.
  const failed = query.isError && (closed || !query.data);
  if (lost) return <ErrorBlock error={lost} />;
  return <DetailLayout title={t`Your judging desk`} state={{ status: query.isLoading ? 'loading' : failed ? 'error' : 'ready',
    error: query.error?.message, onRetry: isRetryable(query.error) ? () => void query.refetch() : undefined }} main={<div className="grid gap-6">
      {query.isError ? <ErrorText message={t`Your projects could not be reloaded. What you typed is still here.`}
        onRetry={isRetryable(query.error) ? () => void query.refetch() : undefined} /> : null}
      {pairwiseEnabled ? <PairwiseDesk scope={scope} renderAssets={renderAssets} /> : null}
      <ScoreNextBar scope={scope} assignments={query.data?.results ?? []} onOpen={setScoring} beforeLeaving={guardedNext}
        renderEditor={(row, afterSubmit) => <JudgeCard key={`next:${row.id}`} scope={scope} assignment={row} renderAssets={renderAssets} timezone={timezone}
          onLost={setLost} onDirty={markNext} afterSubmit={afterSubmit} onReload={() => client.invalidateQueries({ queryKey: judgingKey(scope) })} />} />
      <JudgeListFilters key={filterKey} value={filters} counts={query.data?.state_counts} onChange={filter} />
      {!query.data?.count ? filtered ? <EmptyState title={t`No projects match`} description={t`Clear the search or choose another filter.`} />
        : <EmptyState title={t`No assigned projects`} description={t`Your projects will appear here when the organizer assigns this round.`} /> : null}
      {/* "Score next" opens the same draft, so the project is shown once. */}
      {query.data?.results.filter(row => row.id !== scoring).map(row => <JudgeCard key={`${scope.context}:${scope.actorId}:${row.id}:${resets[row.id] ?? 0}`}
        scope={scope} assignment={row} renderAssets={renderAssets} timezone={timezone} onLost={setLost} onDirty={mark}
        onReload={async () => { await query.refetch(); setResets(value => ({ ...value, [row.id]: (value[row.id] ?? 0) + 1 })); }} />)}
      <Pagination page={page} count={query.data?.count ?? 0} pageSize={24} totalPages={Math.ceil((query.data?.count ?? 0) / 24)} onChange={next => guarded(() => setPage(next))} />
      <ConfirmDialog open={leaving !== null} tone="danger" title={t`Leave these scores unsent?`} confirmLabel={t`Leave without saving`} cancelLabel={t`Keep scoring`}
        message={plural(ph({ unsentCount: [...dirty].filter(id => leaving?.next ? id < 0 : id > 0).length }), { one: '# project on this page has scores or notes you have not saved or submitted. They will be lost.', other: '# projects on this page have scores or notes you have not saved or submitted. They will be lost.' })}
        onCancel={() => { setLeaving(null); setFilterKey(key => key + 1); }} onConfirm={leave} />
    </div>} />;
}

export function JudgeConsole(props: Parameters<typeof JudgeConsoleContent>[0]) {
  return <PrivateProgrammeBoundary identity={`${props.scope.context}:${props.scope.actorId}:${props.scope.makerspaceId}:${props.scope.eventId}`}><JudgeConsoleContent {...props} /></PrivateProgrammeBoundary>;
}

type Dirty = (id: number, dirty: boolean, discard?: () => void) => void;
type Submitted = (action: 'score' | 'rank' | 'recuse' | 'skip', fields: Record<string, unknown>) => void;
/** One project with its own sending state; losing access to judging still closes the whole desk. */
function JudgeCard({ scope, assignment, onLost, afterSubmit, onReload, ...rest }: { scope: Scope; assignment: Assignment; onLost: (error: unknown) => void; afterSubmit?: Submitted;
  timezone: string; renderAssets: (assetIds: number[]) => ReactNode; onReload?: () => Promise<void>; onDirty?: Dirty }) {
  const submit = useSubmitAssignment(scope);
  return <JudgeAssignmentEditor {...rest} place={draftPlace(scope, assignment.round_id)} assignment={assignment} pending={submit.isPending} error={submit.error}
    saved={submit.data} finished={submit.isSuccess && finishesProject(submit.variables.action, submit.variables.fields)}
    onReload={async () => { submit.reset(); await onReload?.(); }}
    onSubmit={(action, fields, version) => submit.mutate({ assignment, action, fields, version }, {
      onSuccess: () => afterSubmit?.(action, fields),
      onError: error => { if (error instanceof StructuredApiError && [401, 403].includes(error.status)) onLost(error); } })} />;
}

export function JudgeAssignmentEditor({ assignment: row, place, saved, finished = false, onSubmit, pending, error, renderAssets, onReload, onDirty, timezone = 'UTC' }: {
  assignment: Assignment;
  /** The event's zone, for the closing time. */
  timezone?: string;
  /** Where this card's unsent input is kept on the device. */
  place?: string;
  /** `version` is the saved version the input was typed on. */
  onSubmit: (action: 'score' | 'rank' | 'recuse' | 'skip', fields: Record<string, unknown>, version: number) => void;
  /** The server's answer to the last send: it has the input now. */
  saved?: { version: number };
  /** That send was the last one for this project; a private draft is not. */
  finished?: boolean;
  pending: boolean; error: unknown; renderAssets: (assetIds: number[]) => ReactNode;
  onReload?: () => Promise<void>;
  /** Whether this card holds input the server has not got. */
  onDirty?: Dirty;
}) {
  const draft = useJudgeDraft(row, place);
  const { scores, notes, feedback, ranked, reason } = draft.input;
  // Someone else's team, a recorded conflict, a team that left: this one project cannot be judged any more.
  const gone = isMissing(error); const locked = pending || gone || (finished && draft.waiting);
  const outdated = draft.outdated && !pending && !gone;
  const send = (action: 'score' | 'rank' | 'recuse' | 'skip', fields: Record<string, unknown>) => onSubmit(action, fields, draft.version);
  const dirty = draft.typed && !gone && row.allowed_actions.length > 0;
  const { id } = row; const latest = useRef(draft); useEffect(() => { latest.current = draft; });
  useEffect(() => { onDirty?.(id, dirty, () => latest.current.discard()); return () => onDirty?.(id, false); }, [id, dirty, onDirty]);
  useEffect(() => { if (gone) latest.current.drop(); }, [gone]);
  useEffect(() => { if (saved) latest.current.sent(saved.version); }, [saved]);
  const rankCount = Math.min(3, row.batch_projects.length);
  const ranks = ranked.slice(0, rankCount).map(Number);
  const rankValid = ranks.length > 0 && ranks.every(value => value > 0) && new Set(ranks).size === ranks.length;
  const rubricValid = row.configuration.criteria.every(c => Number.isInteger(scores[c.key]) && scores[c.key] >= 1 && scores[c.key] <= 5);
  return <article className="grid gap-4 rounded-xl border border-line bg-panel p-4" aria-label={t`Judge ${ph({ title: row.title })}`}>
    <div className="flex flex-wrap items-center gap-3"><h2 className="title-section">{row.title}</h2><StatusPill label={row.state ? STATE_LABELS()[row.state as keyof ReturnType<typeof STATE_LABELS>] ?? row.state.replace(/_/g, ' ') : t`To score`} /></div>
    {row.closes_at && row.allowed_actions.length ? <p className="text-sm text-muted">{t`Scoring closes ${ph({ closesAt: new Intl.DateTimeFormat(formatLocale(), { dateStyle: 'medium', timeStyle: 'short', timeZone: timezone }).format(new Date(row.closes_at)) })} (${timezone}). What is not submitted by then does not count.`}</p> : null}
    <p className="whitespace-pre-wrap break-words text-sm">{row.description}</p>{renderAssets(row.asset_ids)}
    {row.mode === 'pairwise' ? <p className="text-sm text-muted">{t`You compare this project in the pairwise desk above. Declare a conflict here if you find one later.`}</p>
    : row.mode === 'weighted_1_5' ? <fieldset className="grid gap-4" disabled={locked || !row.allowed_actions.includes('score')}>
      <legend className="mb-3 font-semibold">{t`Weighted 1–5 rubric`}</legend>
      {row.configuration.criteria.map(c => <Field key={c.key} label={t`${ph({ label: c.label })} · weight ${ph({ weight: c.weight })}`} hint={t`Choose the description that best matches this project.`}>
        <select className="desk-input min-h-11" value={scores[c.key] ?? ''} onChange={e => draft.change({ scores: { ...scores, [c.key]: Number(e.target.value) } })}>
          <option value="">{t`Choose a score`}</option>{[1, 2, 3, 4, 5].map(score => <option key={score} value={score}>{score} — {c.anchors[String(score)]}</option>)}</select>
      </Field>)}
      <Field label={t`Private notes`} hint={t`Visible only to you in this judging assignment. Never shown to the team.`}><textarea className="desk-input min-h-24" maxLength={4000} value={notes} onChange={e => draft.change({ notes: e.target.value })} /></Field>
      <Field label={t`Feedback for the team`} hint={t`Shown to the team, without your name, only if the organisers share this round's feedback.`}><textarea className="desk-input min-h-24" maxLength={4000} value={feedback} onChange={e => draft.change({ feedback: e.target.value })} /></Field>
      <div className="flex flex-wrap gap-2"><button type="button" className="desk-button min-h-11" onClick={() => send('score', { scores, notes, team_feedback: feedback, submit: false })}>{t`Save private draft`}</button>
        <button type="button" className="desk-button-primary min-h-11" disabled={!rubricValid} onClick={() => send('score', { scores, notes, team_feedback: feedback, submit: true })}>{t`Submit judgment`}</button></div>
    </fieldset> : <fieldset className="grid gap-3" disabled={locked || !row.allowed_actions.includes('rank')}>
      <legend className="mb-3 font-semibold">{t`Rank your batch`}</legend><p className="text-sm text-muted">{t`Rank ${rankCount} distinct projects. Every submitted ballot has a six-point budget; a smaller batch is normalized.`}</p>
      {Array.from({ length: rankCount }, (_, index) => <Field key={index} label={t`Rank ${ph({ number: index + 1 })}`}><select className="desk-input min-h-11" value={ranked[index]}
        onChange={e => draft.change({ ranked: ranked.map((value, i) => i === index ? e.target.value : value) })}><option value="">{t`Choose a project`}</option>
        {row.batch_projects.map(project => <option key={project.snapshot_id} value={project.snapshot_id}>{project.title}</option>)}</select></Field>)}
      <button type="button" className="desk-button-primary min-h-11" disabled={!rankValid} onClick={() => send('rank', { ordered_top3: ranks })}>{t`Submit top-three ballot`}</button>
    </fieldset>}
    {row.allowed_actions.includes('recuse') || row.allowed_actions.includes('skip') ? <fieldset className="grid gap-3" disabled={locked}>
      <legend className="mb-3 font-semibold">{t`Unable to judge this project?`}</legend>
      <Field label={t`Private reason`}><textarea className="desk-input min-h-24" maxLength={2000} value={reason} onChange={e => draft.change({ reason: e.target.value })} /></Field>
      <div className="flex flex-wrap gap-2"><button className="desk-button min-h-11" type="button" disabled={!reason.trim()} onClick={() => send('recuse', { reason })}>{t`Declare conflict and recuse`}</button>
        <button className="desk-button min-h-11" type="button" disabled={!reason.trim()} onClick={() => send('skip', { reason })}>{t`Skip for reassignment`}</button></div>
    </fieldset> : null}
    {draft.restored ? <p className="text-sm text-muted">{t`What you typed here before was kept on this device. It is not sent yet.`}</p> : null}
    {draft.unkept ? <p className="text-sm text-warn-ink">{t`This device cannot keep what you type. Save a private draft before you leave.`}</p> : null}
    {gone ? <ErrorText message={t`This project is no longer yours to judge. What you typed was not sent.`} /> : <ErrorBlock error={error} />}
    {outdated && !error ? <p className="text-sm text-warn-ink">{t`A newer version of this project was saved since you started typing. Your text is still here, but it cannot be sent over the newer version.`}</p> : null}
    {error && !gone ? <p className="text-sm text-muted">{t`Your draft is still here. Reload the assignment to review a changed version before trying again.`}</p> : null}
    {(error && !gone && onReload) || outdated ? <button className="desk-button min-h-11" type="button" disabled={pending} onClick={() => { draft.discard(); void onReload?.(); }}>{t`Discard this draft and reload the assignment`}</button> : null}
  </article>;
}
