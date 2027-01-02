import { ph, t } from "@lingui/core/macro";
import { useEventDateTime } from "../../events/EventTimeInput";
import type { ActivationPerson, ActivationRun } from "./types";

const stateLabel = (state: ActivationRun["state"]) => ({
  pending: t({ id: "events.stageRuns.pending", message: "Running" }),
  completed: t({ id: "events.stageRuns.completed", message: "Completed" }),
  partial: t({ id: "events.stageRuns.partial", message: "Completed with people skipped" }),
  cancelled: t({ id: "events.stageRuns.cancelled", message: "Cancelled" }),
})[state];

function reasonLabel(reason: string) {
  if (reason === "not_eligible") return t({ id: "events.stageRuns.notEligible", message: "Not eligible for this stage" });
  if (reason === "stage_deadline_requires_review") return t({ id: "events.stageRuns.deadline", message: "The deadline does not fit this person's schedule" });
  return t({ id: "events.stageRuns.failed", message: "The form could not be created" });
}

const personName = (person: ActivationPerson) => person.name
  || t({ id: "events.stageRuns.participant", message: `Participant ${ph({ participantId: person.participant_id })}` });

/** Everyone this run will not give the form to any more, whom the viewer may see. */
const unfinished = (run: ActivationRun) => run.state === "pending" ? []
  : [...run.skipped, ...(run.never_tried ?? [])].filter(person => person.name);

/** The latest activation runs, so a skipped participant is never reported as done. */
export function StageActivationRuns({ runs, onChoose }: { runs: ActivationRun[]; onChoose?: (people: ActivationPerson[]) => void }) {
  const dateTime = useEventDateTime();
  if (!runs.length) return null;
  return <section className="grid gap-3" aria-label={t({ id: "events.stageRuns.title", message: "Recent activations" })}>
    <h3 className="title-section">{t({ id: "events.stageRuns.title", message: "Recent activations" })}</h3>
    <ul className="grid gap-3">{runs.map(run => <li key={run.id} className="grid gap-2 rounded-2xl border border-line bg-panel p-4 text-sm">
      <p>{stateLabel(run.state)} · <time dateTime={run.created_at}>{dateTime(run.created_at)}</time> · {t({ id: "events.stageRuns.progress", message: `${ph({ processed: run.processed_count })} of ${ph({ total: run.participant_count })} checked` })}</p>
      {run.skipped.length ? <ul className="grid gap-1 text-muted">{run.skipped.map(row => <li key={row.participant_id}>
        {personName(row)}: {reasonLabel(row.reason)}
        {row.retrying ? ` (${t({ id: "events.stageRuns.retrying", message: "will try again" })})` : ""}
      </li>)}</ul> : null}
      {run.state === "cancelled" ? <p>{t({ id: "events.stageRuns.neverTried", message: `Never tried: ${ph({ count: run.participant_count - run.processed_count })}` })}
        {run.never_tried?.some(person => person.name) ? ` (${run.never_tried.filter(person => person.name).map(personName).join(", ")})` : ""}</p> : null}
      {onChoose && unfinished(run).length ? <button type="button" className="desk-button justify-self-start" onClick={() => onChoose(unfinished(run))}>
        {t({ id: "events.stageRuns.chooseAgain", message: "Choose these people again" })}</button> : null}
    </li>)}</ul>
  </section>;
}
