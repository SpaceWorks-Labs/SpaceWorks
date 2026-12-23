import { ph, t } from "@lingui/core/macro";
import { formatDateTime } from "../../../lib/format";
import type { ActivationRun } from "./types";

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

/** The latest activation runs, so a skipped participant is never reported as done. */
export function StageActivationRuns({ runs }: { runs: ActivationRun[] }) {
  if (!runs.length) return null;
  return <section className="grid gap-3" aria-label={t({ id: "events.stageRuns.title", message: "Recent activations" })}>
    <h3 className="title-section">{t({ id: "events.stageRuns.title", message: "Recent activations" })}</h3>
    <ul className="grid gap-3">{runs.map(run => <li key={run.id} className="grid gap-2 rounded-2xl border border-line bg-panel p-4 text-sm">
      <p>{stateLabel(run.state)} · <time dateTime={run.created_at}>{formatDateTime(run.created_at)}</time> · {t({ id: "events.stageRuns.progress", message: `${ph({ processed: run.processed_count })} of ${ph({ total: run.participant_count })} checked` })}</p>
      {run.skipped.length ? <ul className="grid gap-1 text-muted">{run.skipped.map(row => <li key={row.participant_id}>
        {t({ id: "events.stageRuns.participant", message: `Participant ${ph({ participantId: row.participant_id })}` })}: {reasonLabel(row.reason)}
        {row.retrying ? ` (${t({ id: "events.stageRuns.retrying", message: "will try again" })})` : ""}
      </li>)}</ul> : null}
    </li>)}</ul>
  </section>;
}
