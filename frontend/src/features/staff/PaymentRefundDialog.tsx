import { ph, t } from "@lingui/core/macro";
import { Trans } from "@lingui/react/macro";
import { useState } from "react";
import { FlowLayout } from "../../components/layouts";
import { useMutation, useQueryClient } from "@tanstack/react-query";

import { EmptyState, Field, ListRow, RelativeTime, StatusPill } from "../../components/ui";
import {
  formatMoney,
  invalidatePaymentViews,
  refundErrorMessage,
  refundPayment,
  remainingRefundable,
  recordOfflineRefund,
  type PaymentRow,
  type RefundReceipt,
} from "./paymentsApi";
import { RefundReceiptFields, useRefundReceipt } from "./RefundReceiptFields";
import { currencyExponent, paymentMethodLabel } from "../../lib/money";
import { amountProblem, normalizeDecimalAmount, typedAmount } from "../../lib/decimalAmount";
import { StructuredApiError } from "../../lib/api/errors";
import { sendOnce } from "./eventProgramme/useOperationId";
import { LostToDispute } from "./refunds/LostToDispute";
import { RefundPlaces, untakenPlaceNote, useRefundPlaces } from "./refunds/RefundPlaces";

/** The typed amount as the dot decimal the server takes; a decimal comma is fine (screens-01b F33). */
export const refundAmount = (raw: string, currency?: string) => normalizeDecimalAmount(raw, currencyExponent(currency ?? "usd"));

// Client-side mirror of `PaymentRefundRequestSerializer` (positive, at most the currency's decimals) plus the
// balance rule the service enforces under the row lock. The server is still the authority:
// two staff refunding at once both pass here and one of them gets `refund_exceeds_balance`.
export function validateRefundAmount(raw: string, remaining: number, currency?: string): string | null {
  const typed = refundAmount(raw, currency);
  if (typed === null) return amountProblem(currency ?? "usd");
  const amount = Number(typed);
  if (amount <= 0) return t`Refund amount must be greater than zero.`;
  if (amount > remaining) return t`Refund amount cannot exceed the remaining balance.`;
  return null;
}

type RefundInput = { amount: string; reason: string; receipt?: RefundReceipt; seat_ids?: number[] };

/** The provider said no: a clear answer although it is a 502, so the next press is a new refund with a new key. */
function providerRefusal(error: unknown): StructuredApiError {
  if (error instanceof StructuredApiError && error.status === 502 && error.code === "refund_provider_failed") return error;
  throw error;
}

/** Mount with `key={payment.id}` so the form state resets per payment. */
export function PaymentRefundDialog({
  makerspaceId,
  payment,
  onClose,
  releaseDeposit = false,
}: {
  makerspaceId: number;
  payment: PaymentRow;
  onClose: () => void;
  releaseDeposit?: boolean;
}) {
  const queryClient = useQueryClient();
  const remaining = remainingRefundable(payment);
  const offline = payment.status === "paid_offline";
  const [amount, setAmount] = useState(typedAmount(remaining.toFixed(currencyExponent(payment.currency))));
  const [reason, setReason] = useState("");
  const receiptState = useRefundReceipt();
  const places = useRefundPlaces();
  const [validationError, setValidationError] = useState<string | null>(null);
  const [dateError, setDateError] = useState<string | null>(null);
  const mutation = useMutation({
    // After a lost answer the key outlives this window: the same refund sent again is not paid twice.
    mutationFn: async (input: RefundInput) => {
      const place = `refund:${makerspaceId}:${payment.id}:${releaseDeposit}`;
      const receipt = offline ? receiptState.receipt() : undefined;
      const answer = await sendOnce(place, [input, offline && receiptState.typed()],
        (key, body) => (body.receipt
          ? recordOfflineRefund(makerspaceId, payment.id, { ...body, receipt: body.receipt }, releaseDeposit, key)
          : refundPayment(makerspaceId, payment.id, body, key)).catch(providerRefusal),
        async () => ({ ...input, receipt }));
      if (answer instanceof StructuredApiError) throw answer;
      return answer;
    },
    onError: (refused) => { places.ask(refused); invalidatePaymentViews(queryClient, makerspaceId); },
    onSuccess: () => {
      invalidatePaymentViews(queryClient, makerspaceId);
      onClose();
    },
  });
  const submit = () => {
    if (mutation.isPending) return;
    const problem = validateRefundAmount(amount, remaining, payment.currency);
    const dateProblem = offline ? receiptState.dateProblem() : null;
    setValidationError(problem);
    setDateError(dateProblem);
    if (problem || dateProblem) return;
    mutation.mutate({ amount: refundAmount(amount, payment.currency) ?? amount.trim(), reason: reason.trim(), ...places.body });
  };
  const error = validationError ?? (mutation.error ? refundErrorMessage(mutation.error) : null);

  return (
    <FlowLayout presentation="dialog" open onCancel={() => { if (!mutation.isPending) onClose(); }} state={{ status: "ready" }}
      title={releaseDeposit ? t`Release deposit ${ph({ paymentAmount: formatMoney(payment.amount, payment.currency) })}` : t`Refund payment ${ph({ paymentAmount: formatMoney(payment.amount, payment.currency) })}`}
      steps={[{ key: "receipt", label: t`Refund details`, state: "current" }]} current="receipt"
      footer={{ next: { label: releaseDeposit ? t`Record deposit release` : t`Refund ${ph({ refundAmount: formatMoney(refundAmount(amount, payment.currency) ?? "0", payment.currency) })}`,
        pending: mutation.isPending, pendingLabel: t`Recording refund…`, disabled: remaining <= 0,
        onClick: () => document.getElementById("payment-refund-form")?.dispatchEvent(new Event("submit", { bubbles: true, cancelable: true })) } }}
      work={<>
      <p className="text-sm text-muted">
        {t`${ph({ subjectLabel: payment.subject_label })} · refunded so far ${ph({ refundedAmount: formatMoney(payment.refunded_amount, payment.currency) })} · remaining ${ph({ remaining: formatMoney(remaining, payment.currency) })}`}
      </p>
      <LostToDispute row={payment} currency={payment.currency} />
      <form
        id="payment-refund-form"
        className="mt-3 grid gap-3"
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        {offline ? (
          <>
            <p className="text-sm text-muted">{releaseDeposit ? t`After closing the loan, record the deposit money handed back to the borrower. This creates a permanent receipt.` : t`Record money already returned. This creates a permanent receipt.`}</p>
            <RefundReceiptFields state={receiptState} dateError={dateError ?? undefined} onEdit={() => setDateError(null)} />
          </>
        ) : null}
        <Field label={t`Refund amount`} error={validationError ?? undefined}>
          <input
            className="desk-input"
            inputMode="decimal"
            value={amount}
            disabled={remaining <= 0}
            onChange={(event) => {
              setAmount(event.target.value);
              setValidationError(null);
            }}
          />
        </Field>
        <Field label={t`Reason (optional)`}>
          <input
            className="desk-input"
            maxLength={255}
            value={reason}
            onChange={(event) => setReason(event.target.value)}
          />
        </Field>
        <RefundPlaces state={places} currency={payment.currency} disabled={mutation.isPending} />
        {payment.subject_type === "event_order" ? <p className="text-sm text-muted">{untakenPlaceNote()}</p> : null}
      </form>
      {error && !validationError ? (
        <p className="mt-3 text-sm text-danger" role="alert">{error}</p>
      ) : null}
      <RefundList refunds={payment.refunds} />
      </>}
    />
  );
}

function RefundList({ refunds }: { refunds: PaymentRow["refunds"] }) {
  if (!refunds?.length) return <div className="mt-4"><EmptyState message={t`No refunds recorded yet. Add the refund details above to record one.`} /></div>;
  const statusLabels = { pending: t`Pending`, succeeded: t`Succeeded`, failed: t`Failed` };
  return <section className="mt-4 grid gap-3" aria-label={t`Refunds`}>
    <h2 className="title-panel">{t`Refunds`}</h2>
    {refunds.map(refund => <ListRow key={refund.id} title={formatMoney(refund.amount, refund.currency)}
      meta={<>
        {refund.corrected ? t`Replaced receipt · ` : refund.amends ? t`Corrected receipt · ` : ""}
        <RelativeTime date={refund.created_at} />
        {refund.reason ? ` · ${refund.reason}` : ""}
        {refund.method ? ` · ${paymentMethodLabel(refund.method)}` : ""}
        {refund.reference ? ` · ${refund.reference}` : ""}
        {refund.refunded_at ? <>{" · "}<Trans>Returned <RelativeTime date={refund.refunded_at} inline /></Trans></> : null}
      </>}
      right={<StatusPill label={statusLabels[refund.status]}
        tone={refund.status === "succeeded" ? "success" : refund.status === "failed" ? "danger" : "warn"} />} />)}
  </section>;
}
