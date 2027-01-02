import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ErrorBlock, Field, Modal } from "../../components/ui";
import type { MachineAccessGrant } from "./api";
import { useUnsavedWork } from "../../lib/unsavedWork";

/** Decision 2137 (persona-fx-machines F4): a revocation records why, and says when another grant still admits
 * the member, so "can no longer use this machine" is never a promise the server does not keep. */
export function RevokeAccessDialog({ grant, stillThrough, pending, error, onConfirm, onCancel }: {
  grant: MachineAccessGrant | null; stillThrough: string[]; pending: boolean; error: unknown;
  onConfirm: (reason: string) => void; onCancel: () => void;
}) {
  const [reason, setReason] = useState("");
  useUnsavedWork(Boolean(grant) && reason !== "");
  const ready = reason.trim().length > 0 && !pending;
  const close = () => { if (!pending) { setReason(""); onCancel(); } };
  const accessRoutes = stillThrough.join(", ");
  const message = grant?.status === "expired"
    // UI-EDIT-A: an expired grant already ended; revoking it only records the withdrawal.
    ? t`This access has already ended. Revoking it records that it was withdrawn; the record stays in history.`
    : stillThrough.length
      ? t({ id: "machineAccess.revoke.stillThrough", message: `This grant ends now, but they still have access through: ${accessRoutes}. Revoke that too to stop them.` })
      : t({ id: "machineAccess.revoke.startingNow", message: "The member can no longer use this machine, starting now. A session they are running stops. The record stays in history." });
  return <Modal open={grant !== null} title={t`Revoke machine access?`} onClose={close} busy={pending}>
    <form className="grid gap-3" onSubmit={event => { event.preventDefault(); if (ready) onConfirm(reason.trim()); }}>
      <p className="text-sm">{message}</p>
      <Field label={t({ id: "machineAccess.revoke.reasonLabel", message: "Reason" })}
        hint={t({ id: "machineAccess.revoke.reasonHint", message: "Kept with the record, for the member's history." })}>
        <textarea className="desk-input" required maxLength={500} value={reason} onChange={event => setReason(event.target.value)} />
      </Field>
      <ErrorBlock error={error} />
      <div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:flex-wrap sm:justify-end">
        <button className="desk-button w-full sm:w-auto" type="button" disabled={pending} onClick={close}>{t`Cancel`}</button>
        <button className="desk-button-danger w-full sm:w-auto" type="submit" disabled={!ready}>{t`Revoke`}</button>
      </div>
    </form>
  </Modal>;
}
