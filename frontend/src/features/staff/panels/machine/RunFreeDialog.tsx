import { ph, t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog, Field } from "../../../../components/ui";

type Props = {
  jobTitle: string; pending: boolean; error: unknown;
  onCancel: () => void; onConfirm: (body: { free_reason: string }) => void;
};

/** Decision 2277: a refunded job runs only when staff say it is free, and why. */
export function RunFreeDialog({ jobTitle, pending, error, onCancel, onConfirm }: Props) {
  const [reason, setReason] = useState("");
  return <ConfirmDialog open title={t({ id: "machines.runFree.title", message: "Run this job free?" })}
    confirmLabel={t({ id: "machines.runFree.confirm", message: "Run free" })}
    message={t({ id: "machines.runFree.message", message: `The payment for ${ph({ jobTitle })} was refunded. Running it free charges nothing for it, and your reason is recorded.` })}
    confirmDisabled={!reason.trim()} pending={pending} error={error} onCancel={onCancel} onConfirm={() => onConfirm({ free_reason: reason.trim() })}>
    <Field className="mt-3" label={t({ id: "machines.runFree.reason", message: "Why is it free?" })}>
      <input className="desk-input w-full" value={reason} maxLength={500} disabled={pending} onChange={event => setReason(event.target.value)} />
    </Field>
  </ConfirmDialog>;
}
