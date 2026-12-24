import { formatDate, formatDateTime, formatZonedDateTime } from "../../lib/format";
import { formatMoney, paymentStatusLabel } from "../staff/paymentsApi";
import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ConfirmDialog, ErrorBlock } from "../../components/ui";
import { StructuredApiError } from "../../lib/api/errors";
import { memberRequest } from "../../lib/api";
import { CustomAnswersView } from "../forms/CustomAnswersView";
import { cancelAdmission, vouchForAdmission, type AdmissionRequest } from "./membershipAdmissionApi";
import { admissionStateLabel } from "./membershipLabels";
import { ApplicationChanges } from "./ApplicationChanges";
import { AdmissionFormStep } from "./AdmissionFormStep";
import { ApplicationFileLinks } from "./ApplicationFileLinks";
import { openFileLink, ownApplicationFileLink } from "./applicationFiles";
import { LiveStatus } from "../../components/ui/LiveStatus";

export function MemberAdmission({ makerspaceId, request }: { makerspaceId: number; request: AdmissionRequest }) {
  const client = useQueryClient();
  const [confirming, setConfirming] = useState(false);
  const cancel = useMutation({ mutationFn: () => cancelAdmission(makerspaceId, request.id), onSuccess: () => client.invalidateQueries({ queryKey: ["member"] }) });
  const download = useMutation({ mutationFn: () => memberRequest<unknown>(`/member/makerspaces/${makerspaceId}/admission/export`), onSuccess: (data) => {
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url; link.download = "membership-applications.json"; link.click();
    URL.revokeObjectURL(url);
  } });
  const pending = ["requested", "awaiting_vouches", "awaiting_payment", "changes_requested", "accepted_awaiting_form", "held"].includes(request.state);
  const formDue = request.state === "accepted_awaiting_form"; // decision 975: request-first, the form is owed
  const held = request.state === "held";
  const changes = request.state === "changes_requested"; // parity O-B2
  const stateWords = admissionStateLabel(request.state);
  const title = request.state === "awaiting_payment" ? t`Membership awaiting payment` : request.state === "awaiting_vouches" ? t`Membership awaiting vouches` : request.state === "requested" ? t`Membership request sent` : formDue ? t`Complete your membership form` : held ? t`Your application is on hold` : changes ? t`Your application needs changes` : t`Membership application: ${stateWords}`;
  return <section className="desk-panel p-5">
    <h2 className="title-panel">{title}</h2>
    {formDue ? <AdmissionFormStep makerspaceId={makerspaceId} /> : null}
    {held ? <p className="mt-2 text-sm text-muted">{request.hold_note ? t`The team put your application on hold. Their note: “${ph({ holdNote: request.hold_note })}”` : t`The team put your application on hold.`}{request.hold_until ? ` ${t`It resumes ${ph({ holdUntil: formatDateTime(request.hold_until) })}.`}` : ""}</p> : null}
    {request.refund_from ? <p className="mt-2 text-sm text-ink">{t`Your membership could not be started. ${ph({ spaceName: request.refund_from })} is to refund your payment. If it does not arrive, ask them. You can apply again on a plan that is open.`}</p>
      : request.space_closed ? <p className="mt-2 text-sm text-ink">{t`This space is closed to new memberships. Do not pay. Cancel this application, or ask the space to reopen.`}</p>
      : request.pay_by ? <p className="mt-2 text-sm text-ink">{t`This plan closed to new members. Pay by ${ph({ payBy: formatZonedDateTime(request.pay_by, request.time_zone) })} to join.`}</p>
      : request.payment_lapsed ? <p className="mt-2 text-sm text-ink">{t`This plan closed to new members and the time to pay has passed. Do not pay. Cancel this application and choose another plan, or ask the space to reopen it.`}</p>
      : changes ? <ApplicationChanges key={`${request.id}:${request.edit_schema !== undefined}`} makerspaceId={makerspaceId} request={request} /> : formDue || held ? null : <p className="mt-2 text-sm text-muted">{request.state === "awaiting_payment" ? t`Your membership activates when the admission charge is settled. Use the Payments tab, or pay at the space.` : request.state === "awaiting_vouches" ? t`Share application number ${ph({ requestId: request.id })} with an eligible member, who can vouch from their member area.` : request.state === "requested" ? t`Staff will review your request.` : request.state === "revoked" ? t`The team did not accept this application. Ask the space if you want to know why.` : t`This is the latest recorded state of your application.`}</p>}
    {request.admission_payment ? <p className="mt-2 text-sm text-ink">{t`Admission charge: ${ph({ admissionPaymentAmount: formatMoney(request.admission_payment.amount, request.admission_payment.currency) })} · ${ph({ paymentStatusLabel: paymentStatusLabel(request.admission_payment.status) })}`}</p> : null}
    {pending && !held && request.expires_at ? <p className="mt-2 text-sm text-muted">{t`Application expires ${ph({ expiresAt: formatDateTime(request.expires_at) })}.`}</p> : null}
    {request.vouches?.length ? <ul className="mt-3 break-words text-sm text-muted">{request.vouches.map((vouch) => <li key={vouch.voucher_id}>{t`Vouched by ${ph({ voucherName: vouch.voucher_name })} · expires ${ph({ expiresAt: formatDate(vouch.expires_at) })}`}</li>)}</ul> : null}
    {request.application_answers?.answers.length ? <details className="mt-3"><summary className="cursor-pointer text-sm font-semibold text-ink">{t`Your application answers`}</summary><div className="mt-3"><CustomAnswersView snapshot={request.application_answers} viewer="owner" renderFiles={(answer) => <ApplicationFileLinks value={answer.value} open={async (file) => openFileLink(await ownApplicationFileLink(makerspaceId, file.asset_id))} />} /></div></details> : null}
    <div className="mt-4 flex flex-wrap gap-3 [&>button]:flex-1 sm:[&>button]:flex-none">
      {pending ? <button type="button" className="desk-button-danger" disabled={cancel.isPending || cancel.isSuccess} onClick={() => setConfirming(true)}>{t`Cancel application`}</button> : null}
      <button type="button" className="desk-button-brand" disabled={download.isPending} onClick={() => download.mutate()}>{t`Download application data`}</button>
    </div>
    <ConfirmDialog open={confirming} title={t`Cancel this application?`}
      message={t`The team will stop reviewing this application. To join later, you will need to apply again.`}
      tone="danger" confirmLabel={t`Cancel application`} cancelLabel={t`Keep my application`}
      onCancel={() => setConfirming(false)} onConfirm={() => { setConfirming(false); cancel.mutate(); }} />
    <ErrorBlock className="mt-3" error={cancel.error} onRetry={() => setConfirming(true)} />
    <ErrorBlock className="mt-3" error={download.error} onRetry={() => download.mutate()} />
  </section>;
}

export function MemberVouch({ makerspaceId }: { makerspaceId: number }) {
  const [requestId, setRequestId] = useState("");
  const client = useQueryClient();
  const vouch = useMutation({ mutationFn: () => vouchForAdmission(makerspaceId, Number(requestId)), onSuccess: () => client.invalidateQueries({ queryKey: ["member"] }) });
  return <section className="desk-panel p-5">
    <h2 className="title-panel">{t`Vouch for an applicant`}</h2>
    <p className="mt-1 text-sm text-muted">{t`Ask the applicant for their application number. Your vouch is recorded permanently with your identity. Eligibility, tenure and pending-applicant limits apply.`}</p>
    <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(event) => { event.preventDefault(); if (requestId && !vouch.isPending) vouch.mutate(); }}>
      <label className="grid min-w-0 flex-1 basis-48 gap-1 text-sm text-ink sm:max-w-xs">{t`Application number`}<input className="desk-input w-full" type="number" inputMode="numeric" required min="1" step="1" disabled={vouch.isPending} value={requestId} onChange={(event) => { setRequestId(event.target.value); vouch.reset(); }} /></label>
      <button className="desk-button-brand w-full sm:w-auto" type="submit" disabled={vouch.isPending || !requestId}>{t`Record my vouch`}</button>
    </form>
    {vouch.isSuccess ? <LiveStatus className="mt-3 text-sm text-success-ink">{t`Your vouch is recorded.`}</LiveStatus> : null}
    <ErrorBlock className="mt-3" error={vouch.error}
      onRetry={vouch.error instanceof StructuredApiError && vouch.error.status === 429 ? undefined : () => vouch.mutate()} />
  </section>;
}
