import { t } from "@lingui/core/macro";
import { useState } from "react";

import { Field } from "../../../components/ui";
import { tomorrowInput, type PauseInput } from "./api";

/** The one pause form, for staff and for the member: a resume day and an optional reason. */
export function PauseForm({ busy, error, submitLabel, onSubmit }: {
  busy: boolean; error: string | null; submitLabel: string; onSubmit: (input: PauseInput) => void;
}) {
  const [resumeOn, setResumeOn] = useState("");
  const [reason, setReason] = useState("");
  return <form className="grid gap-3" aria-label={t`Pause membership`}
    onSubmit={(event) => { event.preventDefault(); onSubmit({ resume_on: resumeOn, ...(reason.trim() ? { reason: reason.trim() } : {}) }); }}>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Resumes on`} hint={t`Nothing is charged and borrowing is paused until this day.`}>
        <input className="desk-input" type="date" min={tomorrowInput()} required value={resumeOn} onChange={(event) => setResumeOn(event.target.value)} />
      </Field>
      <Field label={t`Reason`} optional><input className="desk-input" maxLength={200} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
    </div>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    <div><button type="submit" className="desk-button min-h-11" disabled={busy || !resumeOn}>{busy ? t`Saving…` : submitLabel}</button></div>
  </form>;
}
