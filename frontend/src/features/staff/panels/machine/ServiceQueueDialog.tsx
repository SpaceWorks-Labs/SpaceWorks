import { ph, t } from "@lingui/core/macro";
import { NumberTextInput } from "../../../../components/ui/NumberTextInput";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import type { MachineServiceRequest, PrinterPool } from "../../../../generated/api";
import { BoxArt } from "../../../../components/BoxSpinner";
import { ErrorBlock, Modal } from "../../../../components/ui";
import { staffRequest } from "../../../../lib/api";
import { useJobSubmissionKey } from "../../../machine-jobs/useJobSubmissionKey";
import type { Machine } from "../../machinesApi";
import { cancelBody, cancelValues } from "./cancelEstimate";
import { HandoverCollectDialog } from "./HandoverCollectDialog";
import { JobActionDialog } from "./JobActionDialog";
import { useJobInvalidation, type StaffJob } from "./machineJobsApi";
import { ReprintDialog } from "./ReprintDialog";
import type { ReprintFault } from "./reprintNote";
import { serviceActionLabel, type ServiceDraft } from "./serviceDrafts";
import { CancelNotice } from "./ServiceEtaLine";

type Props = {
  action: ServiceDraft["action"]; rows: MachineServiceRequest[] | undefined; makerspaceId: number; typeId: number;
  machines: Machine[]; pools: (machineId: string) => PrinterPool[]; unitLabel: string; hasPool: boolean; printer: boolean; onClose: () => void;
};

/**
 * The service queue's one dialog (screens-02b F5, F6, F9). Every step the Queue board or the pickup desk also has opens
 * their dialog; only cancel and reprint are asked here. Each dialog is keyed by job and step, so nothing typed, and no
 * refusal, can follow staff into the next job.
 */
export function ServiceQueueDialog({ action, rows, makerspaceId, typeId, machines, pools, unitLabel, hasPool, printer, onClose }: Props) {
  const invalidate = useJobInvalidation(makerspaceId, typeId);
  // Held here, above the dialogs, so closing and reopening a reprint that lost its answer still sends the same key.
  const reprint = useJobSubmissionKey();
  if (!action) return null;
  // The live row first: a charge settled inside the dialog must show as settled.
  const request = rows?.find(row => row.id === action.id) ?? action.request;
  const key = `${action.id}-${action.name}`;
  const done = (job: Pick<StaffJob, "id" | "assigned_machine">) => { onClose(); void invalidate([job], request?.assigned_machine?.id); };
  if (action.name === "reprint") return <ReprintJobDialog key={key} id={action.id} request={request} onClose={onClose}
    keyFor={fault => reprint.keyFor(String(makerspaceId), [action.id, fault])} onDone={job => { reprint.reset(); done(job); }} />;
  if (!request) return null;
  if (action.name === "cancel") return <CancelJobDialog key={key} request={request} unitLabel={unitLabel} onClose={onClose} onDone={done} />;
  if (action.name === "collect") return <HandoverCollectDialog key={key} job={request} makerspaceId={makerspaceId} onClose={onClose}
    onDone={() => done({ id: request.id, assigned_machine: request.assigned_machine as StaffJob["assigned_machine"] })} />;
  return <JobActionDialog key={key} job={request as unknown as StaffJob} action={action.name} makerspaceId={makerspaceId} typeId={typeId}
    machines={machines} pools={pools} unitLabel={unitLabel} hasPool={hasPool} printer={printer} onClose={onClose} />;
}

function ReprintJobDialog({ id, request, keyFor, onDone, onClose }: {
  id: number; request?: MachineServiceRequest; keyFor: (fault: ReprintFault) => string; onDone: (job: StaffJob) => void; onClose: () => void;
}) {
  const run = useMutation({
    mutationFn: (body: { fault?: ReprintFault }) => staffRequest<StaffJob>(`/admin/machine-service/requests/${id}/reprint`,
      { method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": keyFor(body.fault ?? "") } }),
    onSuccess: onDone,
  });
  return <ReprintDialog job={request} title={serviceActionLabel("reprint")} confirmLabel={serviceActionLabel("reprint")}
    pending={run.isPending} error={run.error} onCancel={onClose} onConfirm={body => run.mutate(body)} />;
}

function CancelJobDialog({ request, unitLabel, onDone, onClose }: {
  request: MachineServiceRequest; unitLabel: string; onDone: (job: StaffJob) => void; onClose: () => void;
}) {
  const [values, setValues] = useState(() => cancelValues(request));
  const run = useMutation({
    mutationFn: () => staffRequest<StaffJob>(`/admin/machine-service/requests/${request.id}/cancel`,
      { method: "POST", body: JSON.stringify(cancelBody(values)) }),
    onSuccess: onDone,
  });
  return <Modal open title={t`Cancel job: ${ph({ jobTitle: request.title })}`} onClose={onClose} busy={run.isPending}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); run.mutate(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <CancelNotice />
        {values.cancel_hold ? <label className="eyebrow grid gap-1">{t`Material used so far (${unitLabel}, 0 to ${ph({ cancelHold: values.cancel_hold })})`}
          <NumberTextInput decimals={3} className="desk-input" value={values.consumed_quantity}
            onChange={text => setValues(current => ({ ...current, consumed_quantity: text }))} /></label> : null}
        <label className="eyebrow grid gap-1">{t`Reason (optional)`}
          <input className="desk-input" value={values.reason} onChange={event => setValues(current => ({ ...current, reason: event.target.value }))} /></label>
      </div>
      <ErrorBlock error={run.error} />
      <div className="sticky bottom-0 flex flex-wrap justify-end gap-2 border-t border-line bg-panel pt-3">
        <button className="desk-button-ghost" type="button" disabled={run.isPending} onClick={onClose}>{t`Keep job`}</button>
        <button className="desk-button-danger" type="submit" disabled={run.isPending}>
          {run.isPending ? <><BoxArt size={16} mono />{t`Cancelling…`}</> : t`Cancel job`}</button>
      </div>
    </form>
  </Modal>;
}
