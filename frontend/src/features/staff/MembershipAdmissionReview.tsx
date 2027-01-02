import { formatLocale } from "../../lib/format";
import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import type { MembershipRequest } from "../../generated/api";
import { ActionControl, ListRow, RelativeTime, StatusPill } from "../../components/ui";
import { CustomAnswersView } from "../forms/CustomAnswersView";
import type { AdmissionRequest, AdmissionVouch } from "../members/membershipAdmissionApi";
import { admissionStateLabel } from "../members/membershipLabels";
import { PrivateAnswers } from "./eventRoster/PrivateAnswers";
import { PaymentReconcileActions, type PaymentSummary } from "./PaymentReconcileActions";
import { RequestChangesDialog } from "./membershipLifecycle/RequestChangesDialog";
import { HoldRequestDialog } from "./HoldRequestDialog";
import { unholdJoinRequest } from "../members/membershipAdmissionApi";
import { ApplicationFileLinks } from "../members/ApplicationFileLinks";
import { openFileLink, reviewApplicationFileLink } from "../members/applicationFiles";

/** Decision 975: an application is sent back at most this many times (the server enforces it). */
export const MAX_CHANGE_ROUNDS = 3;

export type ReviewMembershipRequest = Omit<MembershipRequest, "state"> & AdmissionRequest;

export function MembershipVouchers({ vouches }: { vouches?: AdmissionVouch[] }) {
  return vouches?.length ? <div className="mt-3"><h4 className="text-sm font-semibold text-ink">{t`Vouchers`}</h4><ul className="text-sm text-muted">{vouches.map((vouch) => <li key={`${vouch.voucher_id}:${vouch.created_at}`}>{t`${ph({ voucherName: vouch.voucher_name })} · recorded ${ph({ createdAt: new Date(vouch.created_at).toLocaleDateString(formatLocale()) })} · expires ${ph({ expiresAt: new Date(vouch.expires_at).toLocaleDateString(formatLocale()) })}`}</li>)}</ul></div> : null;
}

export function MembershipAdmissionReview({ row, makerspaceId, manageable, canViewFinance, canRecordPayment, canWaive, approvePending, declinePending, selectedRole, onApprove, onDecline, askChanges = false, holdRequests = false, onChanged }: {
  row: ReviewMembershipRequest; makerspaceId: number; manageable: boolean;
  canViewFinance: boolean; canRecordPayment: boolean; canWaive: boolean;
  approvePending: boolean; declinePending: boolean; selectedRole: number | null;
  onApprove: () => void; onDecline: () => void;
  /** Parity O-B2: `membership.ask_changes` is on, so a pending application can be sent back once. */
  askChanges?: boolean;
  /** Decision 975: `membership.hold_requests` is on, so a pending application can be put on hold. */
  holdRequests?: boolean; onChanged?: () => void;
}) {
  const [asking, setAsking] = useState(false);
  const [holding, setHolding] = useState(false);
  const resume = useMutation({ mutationFn: () => unholdJoinRequest(makerspaceId, row.id), onSuccess: () => onChanged?.() });
  const reviewable = ["requested", "invited", "awaiting_vouches"].includes(row.state);
  const held = row.state === "held";
  const formDue = row.state === "accepted_awaiting_form";
  const cancelable = reviewable || formDue || held || row.state === "awaiting_payment" || row.state === "changes_requested";
  const canAsk = askChanges && row.kind === "request" && Boolean(row.user) && ["requested", "awaiting_vouches"].includes(row.state) && (row.changes_rounds ?? 0) < MAX_CHANGE_ROUNDS;
  const canHold = holdRequests && row.kind === "request" && Boolean(row.user) && ["requested", "awaiting_vouches", "accepted_awaiting_form"].includes(row.state);
  const name = row.user?.username ?? row.invite_email ?? t`Membership request`;
  return <article className="grid gap-3">
    <ListRow title={name} identity={{ kind: "avatar", name, seed: String(row.id) }}
      meta={<>{row.kind === "invite" ? t`Invitation` : t`Membership application`}{row.expires_at ? <>{" · "}<Trans>Expires <RelativeTime date={row.expires_at} inline /></Trans></> : null}</>}
      right={<div className="flex flex-wrap items-center gap-3"><StatusPill label={admissionStateLabel(row.state, row.kind)} tone={reviewable ? "warn" : row.state === "active" ? "success" : "neutral"} />
      {manageable && cancelable ? <div className="flex flex-wrap gap-2">
        {reviewable && (row.state !== "invited" || row.user) ? <ActionControl primary action={{ label: t`Approve`, pending: approvePending, disabled: !selectedRole, disabledReason: t`Loading the member role. Try again in a moment.`, onClick: onApprove }} /> : null}
        {canAsk ? <button className="desk-button" type="button" onClick={() => setAsking(true)}>{t`Ask for changes`}</button> : null}
        {canHold ? <button className="desk-button" type="button" onClick={() => setHolding(true)}>{t`Put on hold`}</button> : null}
        {held ? <button className="desk-button-primary" type="button" disabled={resume.isPending} onClick={() => resume.mutate()}>{t`Resume`}</button> : null}
        <button className="desk-button" disabled={declinePending} onClick={onDecline}>{row.state === "invited" ? t`Cancel invitation` : row.state === "awaiting_payment" ? t`Cancel application` : t`Decline`}</button>
      </div> : null}</div>} />
    {row.application_answers?.answers.length ? <details><summary className="cursor-pointer text-sm font-semibold text-ink">{t`Application answers`}</summary><div className="mt-3"><CustomAnswersView snapshot={row.application_answers} viewer="reviewer" renderFiles={(answer) => <ApplicationFileLinks value={answer.value} open={async (file) => openFileLink(await reviewApplicationFileLink(row.id, file.asset_id))} />} /></div></details> : null}
    <PrivateAnswers kind="application" row={row} name={name} />
    {row.changes_note ? <p className="text-sm text-muted">{row.state === "changes_requested"
      ? t`Sent back for changes. Waiting for the applicant to edit and resubmit. Your note: “${ph({ changesNote: row.changes_note })}”`
      : t`Resubmitted after changes. Your note was: “${ph({ changesNote: row.changes_note })}”`}</p> : null}
    {formDue ? <p className="text-sm text-muted">{row.form_due_at ? t`Accepted. Waiting for the applicant to complete the form by ${ph({ formDueAt: new Date(row.form_due_at).toLocaleDateString(formatLocale()) })}.` : t`Accepted. Waiting for the applicant to complete the form.`}</p> : null}
    {held ? <p className="text-sm text-muted">{row.hold_note ? t`On hold. Your note: “${ph({ holdNote: row.hold_note })}”` : t`On hold.`}{row.hold_until ? ` ${t`Resumes ${ph({ holdUntil: new Date(row.hold_until).toLocaleDateString(formatLocale()) })}.`}` : ""}</p> : null}
    {resume.error ? <p role="alert" className="text-sm text-danger">{resume.error.message}</p> : null}
    <MembershipVouchers vouches={row.vouches} />
    {asking ? <RequestChangesDialog makerspaceId={makerspaceId} requestId={row.id} applicant={name} onClose={() => setAsking(false)} onDone={() => onChanged?.()} /> : null}
    {holding ? <HoldRequestDialog makerspaceId={makerspaceId} requestId={row.id} applicant={name} onClose={() => setHolding(false)} onDone={() => onChanged?.()} /> : null}
    {row.state === "awaiting_payment" ? <p className="text-sm text-muted">{t`Approved; activation waits for the admission charge to be settled.`}</p> : null}
    {canViewFinance && row.admission_payment ? <PaymentReconcileActions makerspaceId={makerspaceId} payment={row.admission_payment as PaymentSummary} canRecordPayment={canRecordPayment} canWaive={canWaive} invalidateKeys={[["members", makerspaceId], ["member"]]} /> : null}
  </article>;
}
