import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { ErrorText, Field, Modal } from "../../components/ui";
import { decisionLabel } from "./requestsHubLabels";
import { useUnsavedWork } from "../../lib/unsavedWork";

type Props = { decision: string; title: string; pending: boolean; error: string; onRetry?: () => void; onCancel: () => void; onConfirm: (reason: string) => void };

/** A refusal is the one inline decision that cannot be taken back, so it asks for the reason the person will read. */
export function DecisionDialog({ decision, title, pending, error, onRetry, onCancel, onConfirm }: Props) {
  const [reason, setReason] = useState("");
  useUnsavedWork(reason !== "");
  const [touched, setTouched] = useState(false);
  const missing = touched && !reason.trim();
  const submit = () => {
    setTouched(true);
    if (reason.trim()) onConfirm(reason.trim());
  };
  return <Modal open onClose={pending ? () => undefined : onCancel} title={t`${ph({ decisionLabel: decisionLabel(decision) })}: ${title}`}
    footer={<div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <button type="button" className="desk-button min-h-11 w-full sm:w-auto" disabled={pending} onClick={onCancel}>{t`Cancel`}</button>
      <button type="button" className="desk-button-danger min-h-11 w-full sm:w-auto" disabled={pending} onClick={submit}>
        {pending ? t`Saving…` : decisionLabel(decision)}
      </button>
    </div>}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
      <Field label={t`Reason`} hint={t`The person who asked sees this.`} error={missing ? t`Write a reason before you ${ph({ decisionLabel: decisionLabel(decision).toLocaleLowerCase() })}.` : undefined}>
        <textarea className="desk-input min-h-24" maxLength={500} value={reason} required autoFocus
          onBlur={() => setTouched(true)} onChange={event => setReason(event.target.value)} />
      </Field>
      {error ? <ErrorText message={error} onRetry={onRetry} /> : null}
    </form>
  </Modal>;
}
