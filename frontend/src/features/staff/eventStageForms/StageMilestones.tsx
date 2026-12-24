import { t } from "@lingui/core/macro";
import { useState } from "react";
import { FormPageLayout } from "../../../components/layouts";
import { Field } from "../../../components/ui/Field";
import { commandError, type EventScope } from "../../events/stagedForms/privateQueries";
import { useUnsavedChanges } from "../../events/stagedForms/UnsavedChanges";
import { stageAdminPath, useMilestoneCommand } from "./api";
import type { PickerOption } from "../AsyncSearchPicker";
import { ParticipantsPicker } from "../eventPickers";
import { LiveStatus } from "../../../components/ui/LiveStatus";
export function StageMilestones({ scope, eventVersion, allowedActions, onDirtyChange }: { scope: EventScope; eventVersion: number; allowedActions: string[]; onDirtyChange?: (dirty: boolean) => void }) {
  const [participants, setParticipants] = useState<PickerOption[]>([]);
  const [published, setPublished] = useState(true);
  const [code, setCode] = useState("shortlist_published");
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const mutation = useMilestoneCommand(scope);
  useUnsavedChanges(participants.length > 0 && !mutation.isSuccess, onDirtyChange);
  return <FormPageLayout header={{ title: t`Shortlist milestone` }} state={{ status: "ready" }}
    submit={{ label: published ? t`Publish checklist milestone` : t`Withdraw checklist milestone`, pending: mutation.isPending, disabled: !confirmed || !allowedActions.includes("stage_shortlist"),
      disabledReason: t`Review the selection and confirm this checklist change.`, onClick: () => {
        try { const ids = participants.map(person => person.id); if (!ids.length) throw new Error(t`Choose at least one participant.`); if (ids.length > 100) throw new Error(t`Choose at most 100 participants.`); setError("");
          mutation.mutate({ path: `${stageAdminPath(scope)}stage-milestones/shortlist/`, body: { expected_version: eventVersion, participant_ids: ids, published, reason_code: code } });
        } catch (failure) { setError(failure instanceof Error ? failure.message : t`Check the chosen participants.`); }
      } }} form={<div className="grid gap-4"><p>{t`This publishes or withdraws a checklist milestone. Registration, admission and seat allocation follow their own workflows.`}</p>
      <ParticipantsPicker eventId={scope.eventId} label={t`Participants`} helper={t`Up to 100 people.`} value={participants} onChange={next => { setParticipants(next); setConfirmed(false); }} />
      <Field label={t`Milestone action`}><select className="desk-input" value={String(published)} onChange={event => { setPublished(event.target.value === "true"); setConfirmed(false); }}><option value="true">{t`Publish shortlist`}</option><option value="false">{t`Withdraw shortlist`}</option></select></Field>
      <Field label={t`Reason code`}><input className="desk-input" required pattern="[a-z][a-z0-9_]{0,63}" maxLength={64} value={code} onChange={event => setCode(event.target.value)} /></Field>
      <label className="flex min-h-11 items-start gap-3"><input type="checkbox" required checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />{t`I confirm this checklist change for the selected participants.`}</label>
      {error || mutation.error ? <p role="alert">{error || commandError(mutation.error)}</p> : mutation.isSuccess ? <LiveStatus>{t`Milestone saved.`}</LiveStatus> : null}</div>} />;
}
