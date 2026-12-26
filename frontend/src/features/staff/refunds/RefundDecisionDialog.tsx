import { ph, t } from "@lingui/core/macro";
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { FlowLayout } from "../../../components/layouts";
import { Field, KeyValueCard } from "../../../components/ui";
import { formatMoney } from "../paymentsApi";
import { refundAmount, validateRefundAmount } from "../PaymentRefundDialog";
import { RefundReceiptFields, useRefundReceipt } from "../RefundReceiptFields";
import {
  EVENT_TICKET_SUBJECTS, REASON_LABELS, approveRefundCase, caseErrorMessage, declineRefundCase, invalidateRefundViews, refundCaseCurrency, type RefundCase,
} from "./refundsApi";
import { PolicySnapshotLine } from "./RefundCaseRow";
import { MembershipRefundExtras } from "./MembershipRefundExtras";
import { RefundPlaces, untakenPlaceNote, useRefundPlaces } from "./RefundPlaces";

type Mode = "approve" | "decline";
/** Reasons whose ticket is already gone, so "the ticket stays valid" would not be true. */
const TICKET_ALREADY_CANCELLED: ReadonlySet<string> = new Set(["event_cancelled", "registration_cancelled", "pass_occurrence_cancelled"]);

/** Mount with `key={case.id}` so each case starts with a blank decision. */
export function RefundDecisionDialog({ makerspaceId, refundCase, onClose, cancelTicketsAvailable = false }: {
  makerspaceId: number; refundCase: RefundCase; onClose: () => void;
  /** The space's `events.refund_cancels_tickets` switch; the tick shows only on an event ticket charge. */
  cancelTicketsAvailable?: boolean;
}) {
  const queryClient = useQueryClient();
  const offline = refundCase.payment.status === "paid_offline";
  const balance = Number(refundCase.refundable_balance);
  const [mode, setMode] = useState<Mode | "">("");
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [keepMembership, setKeepMembership] = useState(false);
  const [cancelTickets, setCancelTickets] = useState(false);
  const ticketSubject = EVENT_TICKET_SUBJECTS.has(refundCase.payment.subject_type);
  const ticketCharge = cancelTicketsAvailable && ticketSubject;
  // A price-difference refund never ends the term (lane L24), so it has no keep-membership choice.
  const membership = refundCase.area === "membership" && refundCase.reason_code !== "price_drop";
  const receipt = useRefundReceipt();
  const places = useRefundPlaces();
  const [problem, setProblem] = useState<string | null>(null);
  const [dateError, setDateError] = useState<string | null>(null);
  const currency = refundCaseCurrency(refundCase);
  const money = (value: string) => formatMoney(value, currency);
  const paid = formatMoney(refundCase.payment.amount, refundCase.payment.currency);
  const mutation = useMutation({
    mutationFn: () => mode === "decline"
      ? declineRefundCase(makerspaceId, refundCase.id, note.trim())
      : approveRefundCase(makerspaceId, refundCase.id, {
        amount: refundAmount(amount, currency) ?? amount.trim(), note: note.trim(), ...(offline ? { receipt: receipt.receipt() } : {}),
        ...(membership ? { keep_membership: keepMembership } : {}),
        ...(ticketCharge && cancelTickets ? { cancel_tickets: true } : places.body),
      }),
    onSuccess: () => { invalidateRefundViews(queryClient, makerspaceId); onClose(); },
    onError: (refused) => { places.ask(refused); invalidateRefundViews(queryClient, makerspaceId); },
  });
  const submit = () => {
    if (!mode) return;
    const found = mode === "decline"
      ? (note.trim() ? null : t`Tell the member why. They will see this note.`)
      : validateRefundAmount(amount, balance, currency);
    const dateFound = mode === "approve" && offline ? receipt.dateProblem() : null;
    setProblem(found);
    setDateError(dateFound);
    if (!found && !dateFound) mutation.mutate();
  };
  const total = money(refundAmount(amount, currency) ?? "0");
  const label = !mode ? t`Save decision` : mode === "decline" ? t`Decline refund`
    : offline ? t`Record ${total} returned` : t`Refund ${total}`;
  const error = problem ?? (mutation.error ? caseErrorMessage(mutation.error) : null);

  return <FlowLayout presentation="dialog" open onCancel={() => { if (!mutation.isPending) onClose(); }}
    state={{ status: "ready" }} title={refundCase.payment.member_name ? t`Refund for ${ph({ memberName: refundCase.payment.member_name })}` : t`Refund for a member`}
    steps={[{ key: "decide", label: t`Decision`, state: "current" }]} current="decide"
    footer={{ next: { label, pending: mutation.isPending, pendingLabel: t`Saving decision…`, onClick: submit,
      disabled: !mode || (mode === "approve" && (!amount.trim() || balance <= 0)) } }}
    work={<div className="grid gap-4">
      <KeyValueCard title={refundCase.payment.subject_label} items={[
        { label: t`Paid`, value: offline ? t`${paid} · in person` : t`${paid} · online` },
        { label: t`Policy says`, value: money(refundCase.due_amount) },
        { label: t`Left to refund`, value: money(refundCase.refundable_balance) },
        { label: t`Why`, value: REASON_LABELS[refundCase.reason_code] },
      ]} />
      <PolicySnapshotLine snapshot={refundCase.policy_snapshot} />
      {Number(refundCase.lost_to_dispute) > 0 ? <p className="text-sm text-ink">{t`The bank already took ${ph({ lost: money(refundCase.lost_to_dispute ?? "0") })} back in a dispute. That money cannot be refunded again.`}</p> : null}
      {refundCase.needs_finance_approval ? <p className="text-sm text-muted">{t`A price difference: only the Space Manager or a finance admin (view finance and record payments) can approve or decline it.`}</p> : null}
      {refundCase.member_reason ? <blockquote className="border-l-2 border-line pl-3 text-sm text-ink">
        “{refundCase.member_reason}”</blockquote> : null}
      <fieldset className="flex flex-wrap gap-4" disabled={mutation.isPending}>
        <legend className="font-semibold">{t`Decision`}</legend>
        <label className="flex min-h-11 items-center gap-2">
          <input type="radio" name="refund-decision" checked={mode === "approve"}
            onChange={() => { setMode("approve"); setProblem(null); mutation.reset(); }} />{t`Approve`}
        </label>
        <label className="flex min-h-11 items-center gap-2">
          <input type="radio" name="refund-decision" checked={mode === "decline"}
            onChange={() => { setMode("decline"); setProblem(null); mutation.reset(); }} />{t`Decline`}
        </label>
      </fieldset>
      {mode === "approve" ? <>
        <Field label={t`Amount to refund`}>
          <input className="desk-input" inputMode="decimal" value={amount}
            onChange={(event) => { setAmount(event.target.value); setProblem(null); }} />
        </Field>
        {membership ? <MembershipRefundExtras makerspaceId={makerspaceId} caseId={refundCase.id}
          keepMembership={keepMembership} onKeepMembership={setKeepMembership} /> : null}
        {ticketCharge ? <div className="grid gap-1">
          <label className="flex min-h-11 items-center gap-2 text-sm">
            <input className="h-4 w-4" type="checkbox" checked={cancelTickets} onChange={(event) => { setCancelTickets(event.target.checked); setProblem(null); }} />
            {t`Also cancel the tickets this payment bought`}</label>
          <p className="text-sm text-muted">{cancelTickets
            ? t`The places are freed and the waitlist moves up. If cancelling fails, the refund still stands and you can cancel the tickets from the event.`
            : t`Unticked, the money goes back and the tickets stay valid.`}</p>
        </div> : ticketSubject && !TICKET_ALREADY_CANCELLED.has(refundCase.reason_code) ? <p className="text-sm text-muted">
          {/* Decision 2145: with events.refund_cancels_tickets off, approving never touches the ticket. Say so. */}
          {t`The ticket stays valid after this refund. To free the place, cancel the ticket from the event.`}
        </p> : null}
        {refundCase.payment.subject_type === "event_order" && !cancelTickets ? <p className="text-sm text-muted">
          {untakenPlaceNote()}
        </p> : null}
        {cancelTickets ? null : <RefundPlaces state={places} currency={currency} disabled={mutation.isPending} />}
        {offline ? <>
          <p className="text-sm text-muted">{t`This charge was paid in person, so the money goes back the same way. Record how it was returned; the receipt is permanent.`}</p>
          <RefundReceiptFields state={receipt} dateError={dateError ?? undefined} onEdit={() => { setProblem(null); setDateError(null); }} />
        </> : <p className="text-sm text-muted">{t`The refund goes back through the provider that took the payment.`}</p>}
      </> : null}
      <Field label={mode === "decline" ? t`Note to the member` : t`Note to the member (optional)`}>
        <textarea className="desk-input min-h-20" maxLength={500} value={note}
          onChange={(event) => { setNote(event.target.value); setProblem(null); }} />
      </Field>
      {error ? <p className="text-sm text-danger" role="alert">{error}</p> : null}
    </div>}
  />;
}
