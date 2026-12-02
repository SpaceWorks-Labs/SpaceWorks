import { t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { BoxArt } from "../../components/BoxSpinner";
import { Field, Modal } from "../../components/ui";
import { holdJoinRequest } from "../members/membershipAdmissionApi";

/** Decision 975: park a pending application with a note (shown to the applicant) and an optional resume date. */
export function HoldRequestDialog({ makerspaceId, requestId, applicant, onClose, onDone }: {
  makerspaceId: number; requestId: number; applicant: string; onClose: () => void; onDone: () => void;
}) {
  const [note, setNote] = useState("");
  const [until, setUntil] = useState("");
  const send = useMutation({
    mutationFn: () => holdJoinRequest(makerspaceId, requestId, { note: note.trim(), until: until ? new Date(`${until}T23:59:00`).toISOString() : null }),
    onSuccess: () => { onDone(); onClose(); },
  });
  const close = () => { if (!send.isPending) onClose(); };
  return <Modal open onClose={close} title={t`Put ${applicant} on hold`}
    footer={<div className="flex flex-wrap justify-end gap-2">
      <button className="desk-button" type="button" disabled={send.isPending} onClick={close}>{t`Cancel`}</button>
      <button className="desk-button-primary" type="button" disabled={send.isPending || !note.trim()} onClick={() => send.mutate()}>
        {send.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Put on hold`}</button>
    </div>}>
    <div className="grid gap-3">
      <p className="text-sm text-muted">{t`A held application does not expire. You can resume it at any time, or it resumes by itself on the date you choose.`}</p>
      <Field label={t`Why is it on hold?`} hint={t`Shown to the applicant exactly as written. Up to 1000 characters.`}>
        <textarea className="desk-input min-h-24" maxLength={1000} value={note} autoFocus onChange={(event) => { setNote(event.target.value); send.reset(); }} />
      </Field>
      <Field label={t`Resume on (optional)`}>
        <input className="desk-input" type="date" value={until} onChange={(event) => setUntil(event.target.value)} />
      </Field>
      {send.error ? <p role="alert" className="text-sm text-danger">{send.error.message}</p> : null}
    </div>
  </Modal>;
}
