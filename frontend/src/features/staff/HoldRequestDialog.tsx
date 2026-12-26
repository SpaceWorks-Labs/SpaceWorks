import { t } from "@lingui/core/macro";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { BoxArt } from "../../components/BoxSpinner";
import { DateBox } from "../../components/ui/DateBox";
import { unreadableDate } from "../../lib/format";
import { ErrorBlock, ErrorText, Field, Modal } from "../../components/ui";
import { isRetryable, placeFieldErrors } from "../../lib/api/errors";
import { useStaffSpaceZone } from "./EventSeriesForm";
import { holdJoinRequest } from "../members/membershipAdmissionApi";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** 23:59 on that date in the space's own zone, whatever zone the browser is in. */
export function endOfDayIn(date: string, timeZone: string) {
  const guess = new Date(`${date}T23:59:00Z`);
  const shown = new Date(`${guess.toLocaleString("sv-SE", { timeZone }).replace(" ", "T")}Z`);
  return new Date(2 * guess.getTime() - shown.getTime()).toISOString();
}

/** Decision 975: park a pending application with a note (shown to the applicant) and an optional resume date. */
export function HoldRequestDialog({ makerspaceId, requestId, applicant, onClose, onDone }: {
  makerspaceId: number; requestId: number; applicant: string; onClose: () => void; onDone: () => void;
}) {
  const [note, setNote] = useState("");
  const [until, setUntil] = useState("");
  useUnsavedWork([note, until].some(Boolean));
  const formId = useId();
  const zone = useStaffSpaceZone(makerspaceId);
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: zone });
  const past = Boolean(until) && !unreadableDate(until) && until < today;
  const send = useMutation({
    mutationFn: () => holdJoinRequest(makerspaceId, requestId, { note: note.trim(), until: until ? endOfDayIn(until, zone) : null }),
    onSuccess: () => { onDone(); onClose(); },
  });
  const close = () => { if (!send.isPending) onClose(); };
  const canSubmit = !send.isPending && Boolean(note.trim()) && !past && !unreadableDate(until);
  const submit = () => { if (canSubmit) send.mutate(); };
  const errors = placeFieldErrors(send.error, ["note", "until"]);
  return <Modal open onClose={close} title={t`Put ${applicant} on hold`}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button className="desk-button" type="button" disabled={send.isPending} onClick={close}>{t`Cancel`}</button>
      <button className="desk-button-primary" type="submit" form={formId} disabled={!canSubmit}>
        {send.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Put on hold`}</button>
    </div>}>
    <form id={formId} className="grid gap-3" onSubmit={event => { event.preventDefault(); submit(); }}>
      <p className="text-sm text-muted">{t`A held application does not expire. You can resume it at any time, or it resumes by itself on the date you choose.`}</p>
      <Field label={t`Why is it on hold?`} hint={t`Shown to the applicant exactly as written. Up to 1000 characters.`} error={errors.on("note")}>
        <textarea className="desk-input min-h-24" maxLength={1000} value={note} autoFocus onChange={(event) => { setNote(event.target.value); send.reset(); }} />
      </Field>
      <Field label={t`Resume on (optional)`} error={past ? t`Choose today or a later date.` : errors.on("until")}>
        <DateBox className="desk-input" type="date" min={today} value={until} onChange={(event) => setUntil(event.target.value)} />
      </Field>
      {errors.general ? isRetryable(send.error) ? <ErrorBlock error={send.error} onRetry={submit} /> : <ErrorText message={errors.general} /> : null}
    </form>
  </Modal>;
}
