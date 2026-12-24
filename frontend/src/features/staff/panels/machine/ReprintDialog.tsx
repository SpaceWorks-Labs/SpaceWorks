import { t } from "@lingui/core/macro";
import { useState } from "react";

import { ConfirmDialog, Field } from "../../../../components/ui";
import { reprintNote, type ReprintFault, type ReprintSubject } from "./reprintNote";

type Props = {
  job: ReprintSubject | undefined; title: string; confirmLabel: string; pending: boolean; error: unknown;
  onCancel: () => void; onConfirm: (body: { fault?: ReprintFault }) => void;
};

/** Says what the reprint will cost and, for a failure with no recorded cause, asks for it (decision 2232). */
export function ReprintDialog({ job, title, confirmLabel, pending, error, onCancel, onConfirm }: Props) {
  const [fault, setFault] = useState<ReprintFault>("");
  const askCause = job?.status === "failed" && !job.fail_fault;
  return <ConfirmDialog open title={title} confirmLabel={confirmLabel} message={reprintNote(job, fault)}
    pending={pending} error={error} onCancel={onCancel} onConfirm={() => onConfirm(fault ? { fault } : {})}>
    {askCause ? <Field className="mt-3" label={t({ id: "machines.reprint.cause", message: "What caused the failure?" })}>
      <select className="desk-input w-full" value={fault} disabled={pending} onChange={event => setFault(event.target.value as ReprintFault)}>
        <option value="">{t({ id: "machines.reprint.cause.unknown", message: "Not known" })}</option>
        <option value="space">{t({ id: "machines.reprint.cause.space", message: "The space (machine, material or staff)" })}</option>
        <option value="member">{t({ id: "machines.reprint.cause.member", message: "The member (their file or settings)" })}</option>
      </select>
    </Field> : null}
  </ConfirmDialog>;
}
