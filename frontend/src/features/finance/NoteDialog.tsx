import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Field, Modal } from "../../components/ui";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** Ask for a short note before a decision (reject a claim, record what happened). */
export function NoteDialog({ title, label, required = false, confirmLabel, onConfirm, onClose, pending = false, error }: {
  title: string; label: string; required?: boolean; confirmLabel: string;
  onConfirm: (note: string) => void; onClose: () => void;
  /** UI-EDIT-B (decision 1121): while the decision is in flight the dialog cannot be dismissed or sent twice, and a
   *  refusal shows here with the typed note kept, so the caller closes it only on success. */
  pending?: boolean; error?: string;
}) {
  const [note, setNote] = useState("");
  useUnsavedWork(note !== "");
  const canConfirm = !pending && (!required || Boolean(note.trim()));
  return <Modal open busy={pending} onClose={onClose} title={title}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (canConfirm) onConfirm(note.trim()); }}>
      <Field label={label}><textarea className="desk-input" rows={3} maxLength={300} required={required}
        value={note} onChange={event => setNote(event.target.value)} /></Field>
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      <div className="flex justify-end gap-2">
        <button type="button" className="desk-button-ghost" disabled={pending} onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button" disabled={!canConfirm}>{confirmLabel}</button>
      </div>
    </form>
  </Modal>;
}
