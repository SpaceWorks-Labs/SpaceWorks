import { t } from "@lingui/core/macro";
import { useState } from "react";

import { isRetryable, placeFieldErrors } from "../../../lib/api/errors";
import { guestErrorText } from "../../guestPasses/api";
import { Field } from "../../../components/ui";
import { tomorrowInput, type PauseInput } from "./api";
import { useUnsavedForm } from "../../../lib/unsavedWork";

/** The one pause form, for staff and for the member: a resume day and an optional reason. */
export function PauseForm({ busy, error, onRetry, submitLabel, onSubmit, timeZone }: {
  busy: boolean; error: unknown; onRetry?: () => void; timeZone?: string; submitLabel: string; onSubmit: (input: PauseInput) => void;
}) {
  const [resumeOn, setResumeOn] = useState("");
  const [reason, setReason] = useState("");
  useUnsavedForm([resumeOn, reason]);
  const errors = placeFieldErrors(error, ["resume_on", "reason"], error ? guestErrorText(error) : "");
  return <form className="grid gap-3" aria-label={t`Pause membership`}
    onSubmit={(event) => { event.preventDefault(); onSubmit({ resume_on: resumeOn, ...(reason.trim() ? { reason: reason.trim() } : {}) }); }}>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label={t`Resumes on`} hint={t`Nothing is charged and borrowing is paused until this day.`} error={errors.on("resume_on")}>
        <input className="desk-input" type="date" min={timeZone ? tomorrowInput(undefined, timeZone) : undefined} required value={resumeOn} onChange={(event) => setResumeOn(event.target.value)} />
      </Field>
      <Field label={t`Reason`} optional error={errors.on("reason")}><input className="desk-input" maxLength={200} value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
    </div>
    {errors.general ? <p role="alert" className="text-sm text-danger">{errors.general}</p> : null}
    {onRetry && isRetryable(error) ? <button type="button" className="desk-button justify-self-start" disabled={busy} onClick={onRetry}>{t`Retry`}</button> : null}
    <div><button type="submit" className="desk-button min-h-11" disabled={busy || !resumeOn}>{busy ? t`Saving…` : submitLabel}</button></div>
  </form>;
}
