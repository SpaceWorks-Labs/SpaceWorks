import { formatList } from "../../../lib/format";
import { t, ph } from "@lingui/core/macro";
import { Field, StatusPill } from "../../../components/ui";
import { Countdown, deadlineText } from "../stageTime";
import { BLOCKED, checklist, stageAnswers, answerKey, videoHostLabel, type ParticipantStage } from "./stageRules";
import { assetKindLabel } from "./kindLabels";
import type { Project } from "./types";

const STATUS = () => ({ upcoming: t`Upcoming`, open: t`Open`, late: t`Open (late work is flagged)`, closed: t`Closed` });
const SHORTLIST = () => ({ pending: t`Shortlist pending`, shortlisted: t`Shortlisted`, not_shortlisted: t`Not shortlisted` });

/** #178 / S13: every stage with its window in the event's and the viewer's time, and the team's progress. */
export function StageTracker({ stages, activeId, timezone }: { stages: readonly ParticipantStage[]; activeId: number | null; timezone: string }) {
  return <section className="grid gap-3" aria-label={t`Submission stages`}><h3 className="font-semibold text-ink">{t`Submission stages`}</h3>
    <ol className="grid gap-3">{stages.map(stage => <li key={stage.id} aria-current={stage.id === activeId ? "step" : undefined}
      className={`grid gap-2 rounded-2xl border p-3 ${stage.id === activeId ? "border-accent" : "border-line"}`}>
      <div className="flex flex-wrap items-center gap-2"><span className="font-semibold text-ink">{`${stage.position}. ${stage.name}`}</span>
        <StatusPill label={STATUS()[stage.status]} tone={stage.status === "closed" ? "neutral" : stage.status === "upcoming" ? "info" : "success"} />
        {stage.submitted ? <StatusPill label={t`Submitted`} tone="success" /> : null}
        {stage.shortlist_status ? <StatusPill label={`${stage.shortlist_label || t`Shortlist`}: ${SHORTLIST()[stage.shortlist_status]}`}
          tone={stage.shortlist_status === "shortlisted" ? "success" : stage.shortlist_status === "pending" ? "info" : "neutral"} /> : null}</div>
      {stage.description ? <p className="text-sm text-muted">{stage.description}</p> : null}
      <p className="text-sm text-ink">{stage.extended ? t`Deadline: ${ph({ deadlineText: deadlineText(stage.effective_deadline, timezone) })} (extended for your team)` : t`Deadline: ${ph({ deadlineText: deadlineText(stage.effective_deadline, timezone) })}`}</p>
      {stage.id === activeId && stage.status !== "closed" ? <Countdown deadline={stage.effective_deadline} /> : null}
      {stage.blocked ? <p className="text-sm text-warn-ink">{BLOCKED()[stage.blocked]}</p> : null}
      {stage.feedback?.length ? <div className="grid gap-1"><p className="text-sm font-semibold text-ink">{t`Feedback from the judges`}</p>
        <ul className="grid gap-1">{stage.feedback.map((text, i) => <li key={i} className="whitespace-pre-wrap rounded-2xl bg-surface p-3 text-sm text-ink">{text}</li>)}</ul></div> : null}
    </li>)}</ol></section>;
}

export function StageChecklist({ stage, project }: { stage: ParticipantStage; project: Project }) {
  const items = checklist(stage, project);
  if (!items.length) return <p className="text-sm text-muted">{stage.rules.content_mode === "presentation" ? t`Nothing to upload for this stage; a deck is optional.` : ""}</p>;
  return <section className="grid gap-2" aria-label={t`Requirements for ${ph({ name: stage.name })}`}><h3 className="font-semibold text-ink">{t`Before you submit ${ph({ name: stage.name })}`}</h3>
    <ul className="grid gap-1">{items.map(item => <li key={item.label} className={`text-sm ${item.met ? "text-success-ink" : "text-ink"}`}>
      {item.met ? t`Done: ${ph({ label: item.label })}` : t`To do: ${ph({ label: item.label })}`}</li>)}</ul>
    {stage.rules.accepted_families.length ? <p className="text-sm text-muted">{t`Accepted file types: ${ph({ types: formatList(stage.rules.accepted_families.map(assetKindLabel)) })}.`}</p> : null}
    {stage.rules.video_hosts.length ? <p className="text-sm text-muted">{t`Video links must be on: ${ph({ hosts: formatList(stage.rules.video_hosts.map(videoHostLabel), "disjunction") })}.`}</p> : null}
  </section>;
}

/** The stage's custom questions, stored in form_answers["stage:<id>"]. Required ones are checked at submit. */
export function StageAnswerFields({ stage, project, onChange }: { stage: ParticipantStage; project: Project; onChange: (answers: Record<string, unknown>) => void }) {
  if (!stage.custom_fields.length) return null;
  const answers = stageAnswers(project, stage);
  const set = (key: string, value: string) => onChange({ ...project.form_answers, [answerKey(stage)]: { ...answers, [key]: value } });
  return <fieldset className="grid gap-3"><legend className="font-semibold text-ink">{t`${ph({ name: stage.name })} questions`}</legend>
    {stage.custom_fields.map(field => <Field key={field.key} label={field.required ? t`${ph({ label: field.label })} (required)` : field.label} hint={field.help || undefined}>
      {field.type === "long_text" ? <textarea className="desk-input min-h-24" maxLength={5000} value={answers[field.key] ?? ""} onChange={e => set(field.key, e.target.value)} />
        : field.type === "choice" ? <select className="desk-input min-h-11" value={answers[field.key] ?? ""} onChange={e => set(field.key, e.target.value)}>
          <option value="">{t`Choose…`}</option>{(field.choices ?? []).map(choice => <option key={choice} value={choice}>{choice}</option>)}</select>
        : <input className="desk-input min-h-11" type={field.type === "url" ? "url" : "text"} maxLength={field.type === "url" ? 2048 : 200}
          value={answers[field.key] ?? ""} onChange={e => set(field.key, e.target.value)} />}</Field>)}
  </fieldset>;
}
