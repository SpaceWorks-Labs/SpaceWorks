import { formatEventDateTime } from "../formatEventDateTime";
import { ConfirmDialog } from "../../../components/ui";
import { ph, t } from "@lingui/core/macro";
import { useEffect, useMemo, useState } from "react";
import { FormPageLayout } from "../../../components/layouts";
import { FormV2Fields } from "../../forms/FormV2Fields";
import type { FormState } from "../../forms/types";
import type { UploadFormFiles } from "../../forms/FileInput";
import { FormSaveIntentsNotice, SaveIntentNotice, useRegistrationSavedDetails } from "../../accountSavedDetails/RegistrationSavedDetails";
import type { StageResponse, StageScope, CommandResult } from "./types";
import { stagePath, useStageCommand, useStageResponse } from "./api";
import { applyStageSuggestions, stagePayload } from "./formPayload";
import { useUnsavedChanges } from "./UnsavedChanges";
import { commandError } from "./privateQueries";
import { openStageFile, useFormUploads } from "./uploads";
import { useNow } from "./useNow";
import { LogoLoader } from "../../../components/LogoLoader";
import { isRetryable } from "../../../lib/api/errors";

export function StageForm({ scope, responseId, uploadFiles, onDirtyChange }: { scope: StageScope; responseId: number;
  uploadFiles?: UploadFormFiles; onDirtyChange?: (dirty: boolean) => void }) {
  const query = useStageResponse(scope, responseId);
  const [saved, setSaved] = useState<CommandResult | null>(null);
  if (!query.data) return <div>{query.error ? <p role="alert">{commandError(query.error)}</p> : <LogoLoader label={t`Loading form…`} size={48} className="min-h-16 py-3" />}
    {query.error ? (isRetryable(query.error) ? <button type="button" className="desk-button" onClick={() => void query.refetch()}>{t`Retry`}</button> : null) : null}</div>;
  return <><StageEditor key={`${scope.actorId}:${scope.makerspaceId}:${scope.eventId}:${query.data.id}`} scope={scope} response={query.data} uploadFiles={uploadFiles} onSaved={setSaved} onDirtyChange={onDirtyChange} />
    {saved?.form_save_intents ? <FormSaveIntentsNotice actorId={scope.actorId} intents={saved.form_save_intents} /> : saved?.save_operation_id ? <SaveIntentNotice actorId={scope.actorId} operationId={saved.save_operation_id} /> : null}</>;
}
function StageEditor({ scope, response, uploadFiles, onSaved, onDirtyChange }: { scope: StageScope; response: StageResponse;
  uploadFiles?: UploadFormFiles; onSaved: (result: CommandResult) => void; onDirtyChange?: (dirty: boolean) => void }) {
  const initial = useMemo<FormState>(() => ({ answers: Object.fromEntries(response.answers.answers.map(row => [row.id, row.value])),
    derivations: {}, save_choices: {}, saved_detail_versions: {} }), [response.answers]);
  const [value, setValue] = useState(initial);
  const [dirty, setDirty] = useState(false);
  useEffect(() => { if (!dirty) setValue(initial); }, [dirty, initial]);
  const [discarding, setDiscarding] = useState(false);
  const mutation = useStageCommand(scope);
  const filePath = `${stagePath(scope)}/stage-forms/${response.assignment.stage_form_id}/files/`;
  const uploads = useFormUploads(filePath, {
    expected_version: response.assignment.version, expected_response_version: response.version });
  useUnsavedChanges(dirty || uploads.busy, onDirtyChange);
  const now = useNow();
  const closed = response.state === "locked" || response.state === "withdrawn" || response.assignment.state === "cancelled"
    || Boolean(response.assignment.next_stage_locked_at) || now >= Date.parse(response.assignment.due_at) || now < Date.parse(response.assignment.opens_at);
  const prefill = useRegistrationSavedDetails(scope.actorId, {
    context: { subject_kind: "stage_response", subject_id: response.id, stage_form_id: response.assignment.stage_form_id,
      event_id: scope.eventId, makerspace_id: scope.makerspaceId }, form_id: response.schema.form_id,
    form_revision: response.schema.revision, event_date_revision: response.event_date_revision,
  }, !closed);
  const change = (next: FormState) => { setValue(next); setDirty(true); };
  const submit = (isSubmit: boolean) => mutation.mutate({ method: isSubmit ? "POST" : "PUT",
    path: `${stagePath(scope)}/stage-responses/${response.id}/${isSubmit ? "submit/" : ""}`, body: {
      expected_version: response.version, expected_assignment_version: response.assignment.version,
      ...stagePayload(response.schema, value, response.event_date_revision),
    } }, { onSuccess: result => { setDirty(false); onSaved(result); } });
  const blocked = closed || uploads.busy;
  const canSave = response.allowed_actions?.some(action => action === "save" || action === "stage_save") === true;
  const canSubmit = response.allowed_actions?.some(action => action === "submit" || action === "stage_submit") === true;
  return <FormPageLayout header={{ title: response.assignment.title, subtitle: t`Due ${ph({ dateTime: formatEventDateTime(response.assignment.due_at, response.assignment.timezone_name) })}` }}
    state={{ status: "ready" }} submit={{ label: response.selected_revision ? t`Resubmit form` : t`Submit form`, onClick: () => submit(true), pending: mutation.isPending,
      disabled: blocked || !canSubmit, disabledReason: uploads.busy ? t`Wait for files to finish checking.` : t`Submission is unavailable. Ask the organizer if you need an extension.` }}
    form={<div className="grid gap-5">
      {closed ? <p>{t`This form is read-only. Your previous submissions remain available.`}</p> : null}
      {response.selected_revision ? <p>{t`Submitted revision ${ph({ selectedRevision: response.selected_revision })}. A new submission preserves your earlier answers.`}</p> : null}
      {!closed ? <div className="grid gap-2"><p className="text-sm text-muted">{t`Saved details are suggestions. Review them before submitting. Saving sensitive details is optional.`}</p>
        {prefill.isPending ? <LogoLoader label={t`Loading saved suggestions…`} size={48} className="min-h-16 py-3" /> : null}
        <p role="status" className={prefill.error ? undefined : "sr-only"}>{prefill.error ? t`Saved suggestions are unavailable. You can fill in this form yourself.` : ""}</p>
        {prefill.data ? <button type="button" className="desk-button min-h-11" onClick={() => change(applyStageSuggestions(response.schema, value, prefill.data!))}>{t`Use saved details for empty answers`}</button> : null}</div> : null}
      <fieldset disabled={closed || !canSave || mutation.isPending} className="grid min-w-0 gap-4"><legend className="sr-only">{t`Stage answers`}</legend>
        <FormV2Fields schema={response.schema} value={value} onChange={change} context="stage" uploadFiles={uploadFiles ?? uploads.upload}
          openFile={reference => openStageFile(filePath, reference)} />
      </fieldset>
      <p role="status" className={dirty || mutation.isSuccess ? undefined : "sr-only"}>{dirty ? t`You have unsaved answers.` : mutation.isSuccess ? t`Your form was saved.` : ""}</p>
      <div className="flex flex-wrap gap-3"><button type="button" className="desk-button min-h-11" disabled={blocked || !canSave || mutation.isPending} onClick={() => submit(false)}>{t`Save draft`}</button>
        <button type="button" className="desk-button" disabled={!dirty || mutation.isPending || uploads.busy} onClick={() => setDiscarding(true)}>{t`Discard changes`}</button></div>
      <ConfirmDialog open={discarding} tone="danger" title={t`Discard changes?`} message={t`Discard unsaved answers?`} confirmLabel={t`Discard`}
        onCancel={() => setDiscarding(false)} onConfirm={() => { setDiscarding(false); setValue(initial); setDirty(false); }} />
      {mutation.error ? <p role="alert">{commandError(mutation.error)}</p> : null}
    </div>} />;
}
