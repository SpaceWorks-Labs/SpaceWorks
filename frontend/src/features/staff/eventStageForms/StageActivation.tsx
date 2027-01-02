import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { FormPageLayout } from "../../../components/layouts";
import type { PickerOption } from "../AsyncSearchPicker";
import { ChooseEveryone, ParticipantsPicker } from "../eventPickers";
import { commandError, type EventScope } from "../../events/stagedForms/privateQueries";
import { EventTimeInput } from "../../events/EventTimeInput";
import { utcInstant } from "../../events/stagedForms/formPayload";
import { useUnsavedChanges } from "../../events/stagedForms/UnsavedChanges";
import { stageAdminPath, useActivationCommand, useStageDefinition } from "./api";
import { isRetryable } from "../../../lib/api/errors";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { StageActivationRuns } from "./StageActivationRuns";

const MOST = 1000;

export function StageActivation({ scope, stageFormId, onDirtyChange }: { scope: EventScope; stageFormId: number; onDirtyChange?: (dirty: boolean) => void }) {
  const query = useStageDefinition(scope, stageFormId);
  const [participants, setParticipants] = useState<PickerOption[]>([]);
  const [due, setDue] = useState("");
  const [reviewed, setReviewed] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const mutation = useActivationCommand(scope);
  const signature = JSON.stringify([participants.map(person => person.id), due, query.data?.version]);
  const previewReady = reviewed === signature;
  useUnsavedChanges(Boolean(participants.length || due) && !mutation.data?.id, onDirtyChange);
  const choose = (next: PickerOption[]) => { setParticipants(next); setConfirmed(false); };
  const eligibleIds = new Set(mutation.data?.eligible_participant_ids ?? []);
  const eligible = participants.filter(person => eligibleIds.has(person.id));
  const run = (preview: boolean) => {
    try {
      if (!query.data) return;
      if (!participants.length || participants.length > MOST) throw new Error(t`Choose between 1 and ${ph({ most: MOST })} participants.`);
      const body = { expected_version: query.data.version, participant_ids: participants.map(person => person.id), due_at: utcInstant(due), preview, confirmed: !preview && confirmed };
      if (Date.parse(body.due_at) <= Date.now()) throw new Error(t`Choose a future deadline.`);
      setError(""); mutation.mutate({ path: `${stageAdminPath(scope)}stage-forms/${stageFormId}/activate/`, body }, { onSuccess: result => { if (result.preview) setReviewed(signature); } });
    } catch (failure) { setError(failure instanceof Error ? failure.message : t`Check your activation settings.`); }
  };
  return <FormPageLayout header={{ title: t`Activate stage assignments`, subtitle: query.data?.title }}
    state={{ status: query.isPending ? "loading" : query.error ? "error" : "ready", error: isRetryable(query.error) ? (t`The stage definition could not be loaded.`) : (query.error instanceof Error ? query.error.message : t`This content is no longer available for your access.`), onRetry: isRetryable(query.error) ? () => void query.refetch() : undefined }}
    submit={{ label: t`Confirm activation`, pending: mutation.isPending, disabled: !previewReady || !confirmed || !query.data?.allowed_actions?.includes("stage_activate") || mutation.data?.state === "pending",
      disabledReason: t`Preview the current selection and confirm the deadline first.`, onClick: () => run(false) }} form={<div className="grid gap-4">
      <ParticipantsPicker eventId={scope.eventId} label={t`Participants`} helper={t`Up to ${ph({ most: MOST })} people. The preview checks whether each one can get this form.`} value={participants} onChange={choose} />
      <ChooseEveryone eventId={scope.eventId} limit={MOST} onChange={choose} />
      <EventTimeInput label={t`Reviewed deadline`} required value={due || null} onChange={next => { setDue(next ?? ""); setConfirmed(false); }} />
      <button type="button" className="desk-button" disabled={mutation.isPending || !query.data?.allowed_actions?.includes("stage_activate")} onClick={() => run(true)}>{t`Preview eligible participants`}</button>
      {previewReady && mutation.data?.eligible_participant_ids ? <LiveStatus>{eligible.length ? t`Can get this form: ${ph({ names: eligible.map(person => person.label).join(", ") })}.` : t`Nobody you chose can get this form.`}</LiveStatus> : null}
      <label className="flex min-h-11 items-start gap-3"><input type="checkbox" required checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />{t`I reviewed the participant selection and effective deadline.`}</label>
      {error || mutation.error ? <p role="alert">{error || commandError(mutation.error)}</p> : mutation.data?.id ? <LiveStatus>{t`Activation queued. Open completion to check assignments as they are created.`}</LiveStatus> : null}
      <StageActivationRuns runs={query.data?.activation_runs ?? []}
        onChoose={people => choose(people.map(person => ({ id: person.participant_id, label: person.name ?? "" })))} />
    </div>} />;
}
