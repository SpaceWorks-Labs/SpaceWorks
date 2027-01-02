import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";

import { Modal } from "../../../../components/ui";
import type { MachineServiceRequest } from "../../../../generated/api";
import { staffRequest } from "../../../../lib/api";
import { ChargeSettle } from "../../areaPayments/ChargeSettle";
import { JobActionFields } from "./JobActionFields";
import { initialJobValues, jobActionBody, type JobFormValues } from "./jobActionBody";
import { actionErrorHelp } from "./jobLabels";
import { errorCode, type StaffJob } from "./machineJobsApi";
import { BoxArt } from "../../../../components/BoxSpinner";

/**
 * Audit row MC3: the pickup desk's hand-over, with the same fields as the Machine Manager's board --
 * the member's pickup code (typed or scanned) and who collected it. Pay-before-pickup refusals say
 * the charge is due (never "may have been handed over already") and, when the desk may record the
 * cash, offer it right here.
 */
export function HandoverCollectDialog({ job, makerspaceId, onDone, onClose }: {
  job: MachineServiceRequest; makerspaceId: number; onDone: () => void; onClose: () => void;
}) {
  const [values, setValues] = useState<JobFormValues>(() => initialJobValues(job as unknown as StaffJob));
  const collect = useMutation({
    mutationFn: () => staffRequest(`/admin/machine-service/requests/${job.id}/collect`,
      { method: "POST", body: JSON.stringify(jobActionBody("collect", values, { hasPool: false, printer: false })) }),
    onSuccess: onDone,
  });
  const code = errorCode(collect.error);
  return <Modal open title={t`Hand over: ${ph({ jobTitle: job.title })}`} onClose={onClose} busy={collect.isPending}>
    <form className="grid gap-4" onSubmit={event => { event.preventDefault(); collect.mutate(); }}>
      <JobActionFields action="collect" values={values} set={patch => setValues(current => ({ ...current, ...patch }))}
        machines={[]} pools={[]} unitLabel="" hasPool={false} printer={false} showOverride={false} />
      {collect.error ? <p role="alert" className="text-sm text-danger">{code === "pickup_code"
        ? t`That pickup code does not match this job. Check it with the member and try again.`
        : (code && actionErrorHelp()[code]) ?? collect.error.message}</p> : null}
      {code === "payment_due" ? <ChargeSettle makerspaceId={makerspaceId} charge={job.payment}
        invalidateKeys={["machine-service-handover", "machine-service-requests", "machine-job-board"].map(list => [list, makerspaceId])} /> : null}
      <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
        <button type="button" className="desk-button-ghost" disabled={collect.isPending} onClick={onClose}>{t`Cancel`}</button>
        <button type="submit" className="desk-button-primary" disabled={collect.isPending}>
          {collect.isPending ? <><BoxArt size={16} mono />{t`Saving…`}</> : t`Mark collected`}</button>
      </div>
    </form>
  </Modal>;
}
