import { t } from "@lingui/core/macro";
import type { FormEvent } from "react";
import { createPortal } from "react-dom";

import { Modal } from "../../components/ui";
import { useEventForm } from "../forms/useEventForm";
import type { EditableAnswers } from "./registrationAnswers";

/** Correct the answers of one registration, by the member or by staff (api-contract-r2 F3). Only changes are sent. */
export function EditAnswersDialog({ title, data, onBehalf = false, error, errorText, pending, onSave, onClose }: {
  title: string; data: EditableAnswers; onBehalf?: boolean;
  error: unknown; errorText: string; pending: boolean;
  onSave: (request: Record<string, unknown>) => void; onClose: () => void;
}) {
  const form = useEventForm(data.form, { error, onBehalf, edit: data });
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (!form.check()) return;
    const changes = form.changes();
    if (changes) onSave(changes);
    else onClose();
  };
  return createPortal(<Modal open title={title} onClose={onClose} busy={pending} confirmDiscard={form.dirty ? t`The changed answers are not saved.` : undefined}>
    <form className="grid gap-4" noValidate onSubmit={submit}>
      {form.fields(pending)}
      {error ? <p className="text-sm text-danger" role="alert">{errorText}</p> : null}
      <div className="flex justify-end"><button className="desk-button-primary" type="submit" disabled={pending || form.memberOnly}>{pending ? t`Saving…` : t`Save answers`}</button></div>
    </form>
  </Modal>, document.body);
}
