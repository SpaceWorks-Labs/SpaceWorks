import { t } from "@lingui/core/macro";
import { useState } from "react";
import { Field, Modal } from "../../components/ui";
import { BoxArt } from "../../components/BoxSpinner";
import { useUnsavedWork } from "../../lib/unsavedWork";

export function MembershipReasonDialog({ title, pending, error, paymentsHref, onConfirm, onClose }: {
  title: string; pending: boolean; error: string | null;
  /** Set when a recorded payment has to be decided first. */
  paymentsHref?: string;
  onConfirm: (reason: string) => void; onClose: () => void;
}) {
  const [reason, setReason] = useState("");
  useUnsavedWork(reason !== "");
  return <Modal open title={title} onClose={() => { if (!pending) onClose(); }}>
    <form className="grid gap-3" onSubmit={(event) => { event.preventDefault(); if (reason.trim() && !pending) onConfirm(reason.trim()); }}>
      <p className="text-sm text-muted">{t`Record the reason for this decision. It will remain in the membership history.`}</p>
      <Field label={t`Decision reason`}><textarea className="desk-input" required value={reason} onChange={(event) => setReason(event.target.value)} /></Field>
      {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
      {paymentsHref ? <a className="text-sm underline" href={paymentsHref}>{t`Open payments to confirm or reject it`}</a> : null}
      <div className="flex flex-wrap gap-2"><button className="desk-button" type="button" disabled={pending} onClick={onClose}>{t`Cancel`}</button>
        <button className="desk-button-primary" type="submit" disabled={pending || !reason.trim()}>{pending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Confirm decision`}</button></div>
    </form>
  </Modal>;
}
