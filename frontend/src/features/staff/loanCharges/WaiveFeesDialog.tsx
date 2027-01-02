import { ph, plural, t } from "@lingui/core/macro";
import { useEffect, useId, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { Modal } from "../../../components/ui";
import {
  WAIVER_COMPONENTS, chargeErrorMessage, invalidateLoanCharges, waiveLoanFees,
  type LoanCharge, type LoanFeeWaiverResult, type WaiverComponent,
} from "./loanChargesApi";
import { BoxArt } from "../../../components/BoxSpinner";
import { LiveStatus } from "../../../components/ui/LiveStatus";
import { useUnsavedWork } from "../../../lib/unsavedWork";

export const WAIVE_SUMMARY = t`Pending charges become waived. Paid charges are not reversed: each opens a refund case for staff approval. The refundable deposit is never waived.`;

/** What the chosen fees touch today, so staff see the effect before they confirm. */
export function waiverPreview(charges: LoanCharge[], chosen: WaiverComponent[]) {
  const subjects = new Set(WAIVER_COMPONENTS.filter(([key]) => chosen.includes(key)).map(([, , subject]) => subject));
  const hit = charges.filter(charge => subjects.has(charge.subject_type));
  return {
    pending: hit.filter(charge => charge.status === "pending").length,
    paid: hit.filter(charge => charge.status === "paid_online" || charge.status === "paid_offline").length,
  };
}

export function WaiveFeesDialog({ makerspaceId, requestId, charges, onClose }: {
  makerspaceId: number; requestId: number; charges: LoanCharge[]; onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const countId = useId();
  const errorId = useId();
  const [chosen, setChosen] = useState<WaiverComponent[]>(WAIVER_COMPONENTS.map(([key]) => key));
  const [reason, setReason] = useState("");
  const [problem, setProblem] = useState<string | null>(null);
  const [result, setResult] = useState<LoanFeeWaiverResult | null>(null);
  useUnsavedWork(!result && reason !== "");
  // Decision 2178: the form and the result share one Modal, so its always-mounted region is in place before the
  // result text arrives (a keyed swap remounted the dialog with the message). Focus moves to Done as a fresh dialog did.
  const done = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (result) done.current?.focus(); }, [result]);
  const mutation = useMutation({
    // Every fee chosen is sent as "all loan fees", which also covers fees raised later.
    mutationFn: () => waiveLoanFees(makerspaceId, requestId,
      chosen.length === WAIVER_COMPONENTS.length ? [] : chosen, reason.trim()),
    onSuccess: (data) => { setResult(data); invalidateLoanCharges(queryClient, makerspaceId, requestId); },
    onError: () => invalidateLoanCharges(queryClient, makerspaceId, requestId),
  });
  const close = () => { if (!mutation.isPending) onClose(); };
  const toggle = (key: WaiverComponent, on: boolean) => {
    setChosen(current => on ? [...current, key] : current.filter(value => value !== key));
    setProblem(null);
  };
  const submit = () => {
    const found = !chosen.length ? t`Choose at least one fee to waive.`
      : !reason.trim() ? t`Give a reason. It is kept with the waiver for the audit trail.` : null;
    setProblem(found);
    if (!found) mutation.mutate();
  };
  const preview = waiverPreview(charges, chosen);
  const error = problem ?? (mutation.error ? chargeErrorMessage(mutation.error) : null);

  if (result) {
    return <Modal open onClose={onClose} title={t`Fees waived`}
      footer={<div className="flex justify-end"><button ref={done} className="desk-button-primary w-full sm:w-auto" type="button" onClick={onClose}>{t`Done`}</button></div>}>
      <LiveStatus as="div" className="grid gap-2 text-sm text-ink">
        <p>{plural(ph({ waivedCount: result.waived_payment_ids.length }), { one: "# pending charge waived.", other: "# pending charges waived." })}</p>
        <p>{result.refund_case_ids.length
          ? plural(ph({ refundCaseCount: result.refund_case_ids.length }), { one: "# refund case opened for staff approval in Refunds. No money has moved yet.",
            other: "# refund cases opened for staff approval in Refunds. No money has moved yet." })
          : t`0 refund cases opened.`}</p>
        <p className="text-muted">{t`Fees of these kinds raised later on this loan come to zero.`}</p>
      </LiveStatus>
    </Modal>;
  }

  return <Modal open onClose={close} title={t`Waive loan fees`}
    footer={<div className="desk-actions flex flex-col-reverse gap-2 sm:flex-row sm:justify-end">
      <button className="desk-button w-full sm:w-auto" type="button" disabled={mutation.isPending} onClick={close}>{t`Cancel`}</button>
      <button className="desk-button-primary w-full sm:w-auto" type="button" disabled={mutation.isPending} onClick={submit}>
        {mutation.isPending ? <><BoxArt size={16} mono />{t`Waiving…`}</> : t`Waive fees`}</button>
    </div>}>
    <div className="grid gap-4">
      <fieldset className="grid gap-1" disabled={mutation.isPending}>
        <legend className="mb-1 text-sm font-semibold text-ink">{t`Fees to waive`}</legend>
        {WAIVER_COMPONENTS.map(([key, label]) => <label key={key} className="flex min-h-11 items-center gap-2 text-sm text-ink">
          <input type="checkbox" checked={chosen.includes(key)} onChange={event => toggle(key, event.target.checked)} />{label}
        </label>)}
      </fieldset>
      <label className="grid gap-1">
        <span className="text-sm font-semibold text-ink">{t`Reason (required)`}</span>
        <textarea className="desk-input min-h-20" maxLength={500} value={reason} disabled={mutation.isPending}
          aria-required="true" aria-invalid={Boolean(problem) && Boolean(chosen.length)}
          aria-describedby={error ? `${countId} ${errorId}` : countId} onChange={event => { setReason(event.target.value); setProblem(null); }} />
        <span id={countId} className="text-xs text-muted">{reason.length} / 500</span>
      </label>
      <div className="grid gap-1 rounded-xl border border-line p-4 text-sm">
        <p className="font-semibold text-ink">{t`Before you confirm`}</p>
        <p className="text-muted">{WAIVE_SUMMARY}</p>
        <p className="text-ink" aria-live="polite">{t`On this loan now: ${plural(ph({ pendingCount: preview.pending }), { one: "# pending charge", other: "# pending charges" })} to waive, ${plural(ph({ paidCount: preview.paid }), { one: "# paid charge", other: "# paid charges" })} to send to a refund case.`}</p>
      </div>
      {error ? <p id={errorId} className="text-sm text-danger" role="alert">{error}</p> : null}
    </div>
  </Modal>;
}
