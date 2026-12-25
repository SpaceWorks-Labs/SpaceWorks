import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { memberRequest } from "../../../lib/api";
import { isRetryable } from "../../../lib/api/errors";
import { useParams } from "react-router-dom";
import { ActionControl, Card, ErrorText, StatusBadge } from "../../../components/ui";
import { CustomAnswersView } from "../../forms/CustomAnswersView";
import type { CustomAnswerSnapshotV2 } from "../../forms/customFormTypes";
import { PageHelp } from "../../help/PageHelp";
import { LogoLoader } from "../../../components/LogoLoader";
import { commandErrorText } from "../programmeCommandErrors";
import { useUnsavedWork } from "../../../lib/unsavedWork";

type Criterion = { key: string; label: string; guidance?: string };
type ReviewStage = { id: number; event_id: number; event_title?: string; name: string; position: number; blind: boolean;
  criteria: Criterion[]; guidance: string; assigned?: number; submitted?: number };
type Answer = CustomAnswerSnapshotV2["answers"][number];
type Assignment = { id: number; state: string; application: { id: number; alias: string; answers: Answer[] };
  scores: Record<string, number> | null; allowed_actions: string[] };

/**
 * The review-panel workspace: the stages whose panel I sit on, and only my own assignments.
 * Sitting on a panel gives no other access to the event. Web only until the native event-role
 * contract exists (#173).
 */
export function ApplicationReviewsPage() {
  const { slug } = useParams();
  const stages = useQuery({ queryKey: ["my-review-stages"], retry: false,
    queryFn: () => memberRequest<ReviewStage[]>("/admin/my-application-reviews/") });
  const [current, setCurrent] = useState<ReviewStage | null>(null);
  return <div className="mx-auto grid max-w-3xl gap-4 p-4">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h1 className="font-display text-2xl text-ink">{t`Application reviews`}</h1>
      <PageHelp article="member/event-participation" topic={t`reviewing applications`} className="" />
    </div>
    {stages.isLoading ? <LogoLoader label={t`Loading review stages…`} size={48} className="min-h-16 py-3" /> : null}
    {/* Decision 588: Retry only for an outage; a refusal keeps its explanation and gets the way back instead. */}
    {stages.error ? isRetryable(stages.error) ? <ErrorText message={commandErrorText(stages.error)} onRetry={() => { void stages.refetch(); }} />
      : <div className="grid gap-3"><ErrorText message={commandErrorText(stages.error)} />
        <a className="desk-button justify-self-start" href={slug ? `/m/${encodeURIComponent(slug)}/member` : "/member"}>{t`Back to your account`}</a></div> : null}
    {stages.data?.length === 0 ? <p className="text-muted">{t`You have no open review stages.`}</p> : null}
    {current ? <StageWorkspace stage={current} onBack={() => setCurrent(null)} /> : <ul className="grid gap-2">
      {stages.data?.map(stage => <li key={stage.id}><Card><div className="flex flex-wrap items-center justify-between gap-3">
        <div><p className="font-semibold text-ink">{stage.event_title} · {stage.name}</p>
          <p className="text-sm text-muted">{t`${ph({ assigned: stage.assigned ?? 0 })} to review, ${ph({ submitted: stage.submitted ?? 0 })} done`}{stage.blind ? <>{" · "}{t`blind`}</> : null}</p></div>
        <button type="button" className="desk-button" onClick={() => setCurrent(stage)}>{t`Open`}</button>
      </div></Card></li>)}</ul>}
  </div>;
}

const stateLabel = (state: string) => state === "assigned" ? t`To review` : state === "submitted" ? t`Reviewed` : state === "recused" ? t`Conflict declared` : state;

function StageWorkspace({ stage, onBack }: { stage: ReviewStage; onBack: () => void }) {
  const base = `/admin/events/${stage.event_id}/application-stages/${stage.id}/my-reviews/`;
  const client = useQueryClient(), key = ["my-stage-reviews", stage.id];
  const work = useQuery({ queryKey: key, retry: false,
    queryFn: () => memberRequest<{ assignments: Assignment[] }>(base) });
  const [scores, setScores] = useState<Record<number, Record<string, number>>>({}), [notes, setNotes] = useState<Record<number, string>>({});
  // What was sent stays in the form while the reviewer may still change it; only text after that is unsaved.
  const [sent, setSent] = useState<Record<number, string>>({});
  const written = (id: number) => JSON.stringify({ scores: scores[id] ?? {}, notes: notes[id] ?? "" });
  useUnsavedWork((work.data?.assignments ?? []).some(row => row.allowed_actions.includes("submit") && written(row.id) !== (sent[row.id] ?? '{"scores":{},"notes":""}')));
  const submit = useMutation({ mutationFn: ({ id, body }: { id: number; body: Record<string, unknown> }) =>
    memberRequest<Assignment>(`${base}${id}/`, { method: "POST", body: JSON.stringify(body) }),
  onSuccess: (_row, { id, body }) => { setSent(current => ({ ...current, [id]: JSON.stringify(body) }));
    return Promise.all([client.invalidateQueries({ queryKey: key }), client.invalidateQueries({ queryKey: ["my-review-stages"] })]); } });
  const set = (id: number, criterion: string, value: number) => setScores({ ...scores, [id]: { ...scores[id], [criterion]: value } });
  return <div className="grid gap-3">
    <button type="button" className="desk-button justify-self-start" onClick={onBack}>{t`All my stages`}</button>
    <h2 className="text-lg font-semibold text-ink">{stage.name}</h2>
    {stage.guidance ? <p className="text-sm text-muted">{stage.guidance}</p> : null}
    {stage.blind ? <p className="text-sm text-muted">{t`Blind review: names and identifying answers are hidden. Do not try to identify applicants.`}</p> : null}
    {work.isLoading ? <LogoLoader label={t`Loading your reviews…`} size={48} className="min-h-16 py-3" /> : null}
    {work.error || submit.error ? <ErrorText message={commandErrorText(work.error ?? submit.error)}
      onRetry={work.error && isRetryable(work.error) ? () => { void work.refetch(); } : undefined} /> : null}
    {work.data?.assignments.map(row => <Card key={row.id}><div className="grid gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><p className="font-semibold text-ink">{row.application.alias}</p>
        <StatusBadge status={row.state} label={stateLabel(row.state)} /></div>
      <CustomAnswersView snapshot={{ version: 2, form_id: "", form_revision: 0, answers: row.application.answers }} viewer="reviewer" />
      {row.allowed_actions.includes("submit") ? <form className="grid gap-2" onSubmit={event => { event.preventDefault();
        submit.mutate({ id: row.id, body: { scores: scores[row.id] ?? {}, notes: notes[row.id] ?? "" } }); }}>
        <p className="text-sm text-muted" id={`review-scale-${row.id}`}>{t`Score from 1 (lowest) to 5 (highest).`}</p>
        {stage.criteria.map(criterion => <fieldset key={criterion.key} className="flex flex-wrap items-center gap-2"
          aria-describedby={`review-scale-${row.id}${criterion.guidance ? ` review-${row.id}-${criterion.key}-guidance` : ""}`}>
          <legend className="text-sm text-ink">{criterion.label}</legend>
          {criterion.guidance ? <p className="basis-full text-sm text-muted" id={`review-${row.id}-${criterion.key}-guidance`}>{criterion.guidance}</p> : null}
          {[1, 2, 3, 4, 5].map(value => <label key={value} className="flex min-h-11 min-w-11 items-center justify-center gap-1 text-sm text-ink">
            <input type="radio" name={`${row.id}-${criterion.key}`} checked={scores[row.id]?.[criterion.key] === value}
              onChange={() => set(row.id, criterion.key, value)} />{value}</label>)}
        </fieldset>)}
        <label className="grid gap-1 text-sm text-ink">{t`Private notes`}<textarea className="desk-input min-h-16" maxLength={5000}
          value={notes[row.id] ?? ""} onChange={e => setNotes({ ...notes, [row.id]: e.target.value })} /></label>
        <div className="flex flex-wrap gap-2">
          <ActionControl submit action={{ label: t`Submit review`, pendingLabel: t`Submitting…`, pending: submit.isPending && submit.variables?.id === row.id,
            disabled: submit.isPending || Object.keys(scores[row.id] ?? {}).length !== stage.criteria.length,
            disabledReason: submit.isPending ? t`Wait for the other review to finish saving.` : t`Score every question first.` }} />
          <ActionControl action={{ label: t`I have a conflict`, disabled: submit.isPending,
            confirm: { title: t`Recuse yourself from this review?`, message: t`You will give up this assignment. This action cannot be undone.`,
              confirmLabel: t`Recuse myself` },
            onClick: () => submit.mutate({ id: row.id, body: { recusal_code: "declared" } }) }} />
        </div>
      </form> : null}
    </div></Card>)}
  </div>;
}
